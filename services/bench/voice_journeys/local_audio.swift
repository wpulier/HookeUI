// Local, explicit Mac hardware check. No network, files, camera or volume changes.
// Retain only tone levels, never the input samples. See docs/bench/voice-journeys.md.
import AVFoundation
import CoreAudio
import Foundation

func require(_ ok: Bool, _ reason: String) {
    if !ok { print(reason); exit(1) }
}

func property(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector) -> UInt32 {
    var address = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
                                             mElement: kAudioObjectPropertyElementMain)
    var data: UInt32 = 0
    var size = UInt32(MemoryLayout.size(ofValue: data))
    let status = AudioObjectGetPropertyData(object, &address, 0, nil, &size, &data)
    require(status == noErr, "Cannot check the default audio devices.")
    return data
}

func builtInPair() -> [UInt32] {
    let devices = [kAudioHardwarePropertyDefaultInputDevice, kAudioHardwarePropertyDefaultOutputDevice]
        .map { property(AudioObjectID(kAudioObjectSystemObject), $0) }
    require(devices.allSatisfy {
        property($0, kAudioDevicePropertyTransportType) == kAudioDeviceTransportTypeBuiltIn
    }, "Select the built-in microphone and speakers for this check.")
    return devices
}

let pair = builtInPair()
require(AVCaptureDevice.authorizationStatus(for: .audio) == .authorized,
        "Microphone permission is required for this local check.")
let engine = AVAudioEngine()
let input = engine.inputNode
let format = input.outputFormat(forBus: 0)
let rate = format.sampleRate
require(rate >= 16000 && format.channelCount > 0, "Microphone unavailable.")
let tones = [735.0, 1365.0]

// Each callback contributes two narrow-band magnitudes to one measurement window.
final class Meter: @unchecked Sendable {
    private let lock = NSLock()
    private var levels = [[Double]]()
    func receive(_ audio: AVAudioPCMBuffer) {
        let count = Int(audio.frameLength)
        guard count > 0, let samples = audio.floatChannelData?[0] else { return }
        let amplitudes = tones.map { hz in
            let k = 2 * cos(2 * .pi * hz / audio.format.sampleRate)
            var a = 0.0, b = 0.0
            for i in 0..<count {
                (a, b) = (Double(samples[i]) + k*a - b, a)
            }
            return sqrt(max(0, a*a + b*b - k*a*b)) / Double(count)
        }
        lock.lock()
        levels.append(amplitudes)
        lock.unlock()
    }
    func median() -> [Double] {
        lock.lock()
        let batch = levels
        levels.removeAll(keepingCapacity: true)
        lock.unlock()
        require(batch.count >= 3, "Too few microphone buffers for a reliable measurement.")
        return tones.indices.map { i in batch.map { $0[i] }.sorted()[batch.count / 2] }
    }
}

let meter = Meter()
let player = AVAudioPlayerNode()
let mono = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 1)!
engine.attach(player)
engine.connect(player, to: engine.mainMixerNode, format: mono)
input.installTap(onBus: 0, bufferSize: 1024, format: format) { audio, _ in meter.receive(audio) }
try engine.start()
player.play()
Thread.sleep(forTimeInterval: 0.65)
let quiet = meter.median()
var readings = [[Double]]()
for hz in tones {
    require(builtInPair() == pair, "Audio route changed.")
    let count = AVAudioFrameCount(rate * 0.5)
    let buffer = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: count)!
    buffer.frameLength = count
    for i in 0..<Int(count) {
        let fade = min(1, Double(min(i, Int(count) - i)) / (rate * 0.025))
        buffer.floatChannelData![0][i] = Float(0.045 * fade * sin(2 * .pi * hz * Double(i) / rate))
    }
    player.scheduleBuffer(buffer)
    Thread.sleep(forTimeInterval: 0.58)
    readings.append(meter.median())
}
player.stop()
input.removeTap(onBus: 0)
engine.stop()
require(builtInPair() == pair, "Audio route changed.")
for i in tones.indices {
    let contrast = 20 * log10(max(1e-10, readings[i][i]) / max(1e-8, quiet[i], readings[1-i][i]))
    print(String(format: "%.0f Hz, %.1f dB above control", tones[i], contrast))
    require(contrast >= 12, "Tone not reliably detected. Check the room and speaker volume.")
}
print("Both tones detected by the built-in microphone.")
