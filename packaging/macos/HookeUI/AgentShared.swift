import Foundation
import Security

// What the Mac app and the `hooke` command share (ADR 0026; services/orchestrator/door/AGENTS.md): the state file the
// app writes as it starts, the pages an agent may open in Hooke, and the "Open in Hooke" links. Compiled into both.

/// Where this copy of Hooke is, written by the app to its support folder (one per channel) and read by `hooke`.
struct AgentState: Codable, Equatable {
    // proc_pidpath and Foundation can spell the same app /private/tmp/... and /tmp/....
    static func ownsProcess(executable: String, bundle: URL) -> Bool {
        let expected = bundle.appendingPathComponent("Contents/MacOS/HookeUI")
        return URL(fileURLWithPath: executable).resolvingSymlinksInPath().path ==
            expected.resolvingSymlinksInPath().path
    }

    var format = 1
    var channel: String
    var bundleId: String
    var urlScheme: String
    var version: String
    var build: String
    /// asking (the first launch's download waits for a click), downloading, starting, ready, failed, stopped, updating
    /// (quit to install an update; Sparkle opens it again).
    var phase: String
    var says: String
    var port: Int?
    var pid: Int32
    var at: Double

    static let file = "agent-state.json"
    static let phases: Set<String> = ["asking", "downloading", "starting", "ready", "failed", "stopped", "updating"]

    func write(to folder: URL) throws {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .prettyPrinted]
        try encoder.encode(self).write(to: folder.appendingPathComponent(AgentState.file), options: .atomic)
    }

    static func read(from folder: URL) -> AgentState? {
        guard let data = try? Data(contentsOf: folder.appendingPathComponent(file)),
              let state = try? JSONDecoder().decode(AgentState.self, from: data), state.format == 1,
              phases.contains(state.phase) else { return nil }
        return state
    }
}

/// The early setup note is untrusted. It can only *ask* for the same consent as a
/// live connection. No token, secret or approval is ever written here.
struct RepositoryConsent {
    static let file = "pending-repo-connect.txt"
    static let declined = "Connection declined. Run hooke init again when ready."
    let scope: String
    let name: String
    let label: String
    let target: String
    let checkCode: String

    init?(_ scope: String) {
        let f = scope.components(separatedBy: "|")
        guard f.count == 7, f[0] == "repo-v1", ["claude-code","codex","cursor","other"].contains(f[1]),
              f[2].range(of: #"\A[a-f0-9]{64}\z"#, options: .regularExpression) != nil,
              f[3].range(of: #"\A[a-f0-9]{64}\z"#, options: .regularExpression) != nil,
              f[4].range(of: #"\A[A-Za-z0-9_.-]{1,100}(/[A-Za-z0-9_.-]{1,100})?\z"#, options: .regularExpression) != nil,
              f[5].range(of: #"\A(new|[0-9.-]{1,64})\z"#, options: .regularExpression) != nil,
              let data = Data(base64Encoded: f[6]), let text = String(data: data, encoding: .utf8),
              (1...40).contains(text.count), text.rangeOfCharacter(from: .controlCharacters) == nil else { return nil }
        self.scope = scope
        name = f[4]
        target = f[5]
        label = text
        checkCode = String(f[2].prefix(8)).uppercased()
    }

    var explanation: String {
        let project = target == "new" ? "a new local Project" : "local Project \(target)"
        return "Link \(name) to \(project). \(label) can read and contribute files and results. Hooke leaves your Git repo unchanged.\n\n"
            + "When requested, Hooke can download and run target coverage, cell-eval2 and InstanSeg on this Mac. Downloads can take several minutes and gigabytes. No paid calls.\n\n"
            + "Your agent may send what it reads to its provider. Disconnect in Settings → Connected agents."
    }
}

enum AgentLinks {
    /// The pages an agent may open in the Hooke window: the same list as the door's (door/api.py PAGE).
    static func isPage(_ page: String) -> Bool {
        page.range(of: #"^#(measurements|models|toolbox|assets|sessions)(/[A-Za-z0-9_.-]+)?(\?[A-Za-z0-9=&._%-]*)?$"#,
                   options: .regularExpression) != nil
    }

    /// "Open in Hooke": this channel's scheme, opening only the page it names.
    static func link(scheme: String, page: String) -> String? {
        guard isPage(page) else { return nil }
        var parts = URLComponents()
        parts.scheme = scheme
        parts.host = "open"
        parts.queryItems = [URLQueryItem(name: "page", value: page)]
        return parts.string
    }

    /// The page a link names, or nil for anything that isn't this channel's open link to an allowed page.
    static func page(from url: URL, scheme: String) -> String? {
        guard url.scheme == scheme, url.host == "open",
              let page = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "page" })?.value,
              isPage(page) else { return nil }
        return page
    }
}

// MARK: - The researcher's answer, signed by this launch's window (door/native.py)

/// A P-256 key pair made in memory each time the app launches, never written anywhere. The server gets only the public
/// half (HOOKE_CONFIRM_KEY, in the environment it is started with), and only this app can sign an answer.
final class AgentConfirmKey {
    private let privateKey: SecKey

    init?() {
        let attributes: [String: Any] = [kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
                                         kSecAttrKeySizeInBits as String: 256,
                                         kSecPrivateKeyAttrs as String: [kSecAttrIsPermanent as String: false]]
        guard let key = SecKeyCreateRandomKey(attributes as CFDictionary, nil) else { return nil }
        privateKey = key
    }

    /// The raw X9.63 public point, base64: what the server reads.
    var publicBase64: String? {
        guard let publicKey = SecKeyCopyPublicKey(privateKey),
              let raw = SecKeyCopyExternalRepresentation(publicKey, nil) as Data? else { return nil }
        return raw.base64EncodedString()
    }

    func sign(_ message: Data) -> String? {
        (SecKeyCreateSignature(privateKey, .ecdsaSignatureMessageX962SHA256, message as CFData, nil) as Data?)?.base64EncodedString()
    }

    static func projectGrant(id: String, session: String, connection: String, role: String, cancel: Bool = false) -> Data {
        Data(("hooke-project-grant\n\(id)\n\(session)\n\(connection)\n\(role)" + (cancel ? "\ncancel" : "")).utf8)
    }

    /// What is signed: the exact request, its code and the answer (the same bytes as door/native.py `message`).
    static func message(pending: String, code: String, answer: String) -> Data {
        Data("hooke-agent-connect\n\(pending)\n\(code)\n\(answer)".utf8)
    }
}

/// The agent door is a fixed local authority. A redirect must never carry a request,
/// body or connection credential to another route, process or host.
final class AgentDoorTransport: NSObject, URLSessionTaskDelegate {
    static func session() -> URLSession {
        URLSession(configuration: .ephemeral, delegate: AgentDoorTransport(), delegateQueue: nil)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}
