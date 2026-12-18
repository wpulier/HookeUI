// hooke: the command a researcher's own coding agent runs to use the Hooke app it ships in (ADR 0026;
// services/orchestrator/door/AGENTS.md). It lives in the app bundle (Contents/Helpers/hooke) and talks only to that
// app, so Stable and Beta never mix. It holds no scientific logic and no list of capabilities: everything it can do it
// asks the app's door for. Compiled with ../HookeUI/AgentShared.swift.

import CommonCrypto
import Darwin
import Foundation
import Security

let interfaceVersion = 1  // the door's interface this command speaks (door/api.py INTERFACE)
let cliVersion = 3        // repository commands on the existing door interface

// MARK: - Arguments: options anywhere, then the command and its words

var words: [String] = []
var options: [String: String] = [:]
var flags: Set<String> = []
let valued: Set<String> = ["agent", "channel", "connection", "key", "label", "project", "output", "for", "params"]
let switches: Set<String> = ["json", "wait", "follow", "no-skill", "help", "cloud", "example"]
do {
    // An option it doesn't know is refused, never ignored: a mistyped --key would otherwise start a fresh request.
    func refuse(_ says: String) -> Never { FileHandle.standardError.write("hooke: \(says)\n  Next: hooke help\n".data(using: .utf8)!); exit(2) }
    var rest = Array(CommandLine.arguments.dropFirst())
    while !rest.isEmpty {
        let arg = rest.removeFirst()
        guard arg.hasPrefix("--") else { words.append(arg); continue }
        var name = String(arg.dropFirst(2))
        var inline: String?
        if let equals = name.firstIndex(of: "=") { inline = String(name[name.index(after: equals)...]); name = String(name[..<equals]) }
        if valued.contains(name) {
            if let inline { options[name] = inline; continue }
            guard !rest.isEmpty else { refuse("--\(name) needs a value") }
            options[name] = rest.removeFirst()
        } else if switches.contains(name) && inline == nil {
            flags.insert(name)
        } else {
            refuse("there is no option --\(name)")
        }
    }
}
let jsonOutput = flags.contains("json")

// MARK: - Output

func say(_ line: String) { FileHandle.standardOutput.write((line + "\n").data(using: .utf8)!) }
func fail(_ says: String, next: String = "", code: Int32 = 1) -> Never {
    if jsonOutput {
        let body: [String: Any] = ["ok": false, "says": says, "next": next]
        if let data = try? JSONSerialization.data(withJSONObject: body, options: [.sortedKeys]) { say(String(decoding: data, as: UTF8.self)) }
    } else {
        FileHandle.standardError.write(("hooke: \(says)" + (next.isEmpty ? "" : "\n  Next: \(next)") + "\n").data(using: .utf8)!)
    }
    exit(code)
}
func printJSON(_ value: Any) {
    guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys]) else { return }
    say(String(decoding: data, as: UTF8.self))
}

// A credential selector, not a server identity or access grant. No normalization: two spellings
// must not unexpectedly select the same credential. The absent selector keeps the legacy account.
let connectionName = options["connection"] ?? ProcessInfo.processInfo.environment["HOOKE_CONNECTION"]
if let name = connectionName,
   name.range(of: #"\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\z"#, options: .regularExpression) == nil {
    fail("Invalid connection name.", next: "use 1–64 letters, digits, dots, underscores or hyphens, starting with a letter or digit")
}

func connectionAccount(_ agent: String) -> String {
    connectionName.map { agent + ":" + $0 } ?? agent
}

func connectionOption() -> String { connectionName.map { " --connection " + $0 } ?? "" }

// MARK: - Which app

/// The app this command belongs to, from its own Info.plist: .../X.app/Contents/Helpers/hooke.
struct HookeApp {
    let bundle: URL?
    let channel: String
    let supportFolder: String
    let urlScheme: String

    static func mine() -> HookeApp {
        // Its own executable's real path (not argv[0], which names whatever was typed or found on PATH).
        let me = (Bundle.main.executableURL ?? URL(fileURLWithPath: CommandLine.arguments[0])).resolvingSymlinksInPath()
        let contents = me.deletingLastPathComponent().deletingLastPathComponent()
        if contents.lastPathComponent == "Contents",
           let data = try? Data(contentsOf: contents.appendingPathComponent("Info.plist")),
           let info = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any] {
            return HookeApp(bundle: contents.deletingLastPathComponent(),
                            channel: info["HookeUIChannel"] as? String ?? "stable",
                            supportFolder: info["HookeUISupportFolder"] as? String ?? "HookeUI",
                            urlScheme: info["HookeUIURLScheme"] as? String ?? "hookeui")
        }
        // A copy built outside an app (development): HOOKE_DOOR_URL names a source checkout's door; nothing launches.
        return HookeApp(bundle: nil, channel: ProcessInfo.processInfo.environment["HOOKE_CHANNEL"] ?? "development",
                        supportFolder: "", urlScheme: "hookeui")
    }

    var support: URL { FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/\(supportFolder)") }
    var keychainService: String { "org.hookeui.agent.\(channel)" }
    var skillSource: URL? {
        if bundle == nil, let override = ProcessInfo.processInfo.environment["HOOKE_SKILL_SOURCE"] { return URL(fileURLWithPath: override) }
        return bundle?.appendingPathComponent("Contents/Resources/app/.agents/skills/hooke")
    }
}

let app = HookeApp.mine()
if let channel = options["channel"], channel != app.channel {
    fail("This hooke belongs to Hooke's \(app.channel) channel, not \(channel).",
         next: "run the hooke inside the \(channel) app: …/Contents/Helpers/hooke")
}

/// The executable a pid is running, so a state file left by a copy that's gone (its pid reused) says nothing.
func executable(of pid: Int32) -> String? {
    var buffer = [CChar](repeating: 0, count: 4096)
    guard proc_pidpath(pid, &buffer, UInt32(buffer.count)) > 0 else { return nil }
    return String(cString: buffer)
}

func state() -> AgentState? {
    guard let bundle = app.bundle, let s = AgentState.read(from: app.support) else { return nil }
    if s.phase == "stopped" || s.phase == "updating" { return s }
    guard let running = executable(of: s.pid), AgentState.ownsProcess(executable: running, bundle: bundle) else { return nil }
    return s
}

/// A source checkout's door, only for a copy built outside an app (found from its own executable's real path), and only
/// on this Mac's loopback. A copy inside an app reads its door only from its own app's state file.
func developmentDoor() -> URL? {
    guard app.bundle == nil, let raw = ProcessInfo.processInfo.environment["HOOKE_DOOR_URL"], let url = URL(string: raw),
          url.scheme == "http", ["127.0.0.1", "localhost", "::1"].contains(url.host ?? "") else { return nil }
    return url
}

func doorURL() -> URL? {
    if app.bundle == nil { return developmentDoor() }
    guard let s = state(), s.phase == "ready", let port = s.port else { return nil }
    return URL(string: "http://127.0.0.1:\(port)")
}

/// Opens this copy of Hooke by its own path (not by bundle id, which LaunchServices may map to another copy).
func launch() {
    guard let bundle = app.bundle else { return }
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/usr/bin/open")
    process.arguments = [bundle.path]
    do { try process.run(); process.waitUntilExit() } catch {
        fail("Hooke couldn't be opened: \(error.localizedDescription)", next: "open \(bundle.path) yourself, then run this again")
    }
    if process.terminationStatus != 0 {
        fail("macOS couldn't open \(bundle.path).", next: "open it once from Finder (macOS may ask to confirm), then run this again")
    }
}

/// Waits until Hooke's workspace is ready, opening it when it isn't running, saying each step once. An update in
/// progress is waited for, never opened over.
func waitUntilReady(timeout: TimeInterval = 1800) -> URL {
    if let url = doorURL() { return url }
    guard app.bundle != nil else {
        fail("No Hooke app here, and no HOOKE_DOOR_URL for a source checkout.", next: "install Hooke from hookeui.org/download")
    }
    let started = Date()
    var last = ""
    var launchedAt: Date? = nil
    var tries = 0
    while Date().timeIntervalSince(started) < timeout {
        if let url = doorURL() { if !last.isEmpty { say("Hooke is ready.") }; return url }
        let s = state()
        let updating = s?.phase == "updating" && Date().timeIntervalSince1970 - (s?.at ?? 0) < 600
        let down = s == nil || s?.phase == "stopped" || s?.phase == "updating"
        // Opened again when it still hasn't started 10 s on (found on a fresh Mac: an open sent while the quitting copy
        // was closing did nothing). A copy that starts writes its state at once, so its time is after the open.
        let didntStart = launchedAt.map { Date().timeIntervalSince($0) > 10 && (s?.at ?? 0) < $0.timeIntervalSince1970 } ?? true
        if !updating && down && didntStart && tries < 4 {
            if tries == 0 { say("Opening \(app.bundle!.deletingPathExtension().lastPathComponent)…") }
            launch()
            launchedAt = Date()
            tries += 1
        }
        if let s, s.says == RepositoryConsent.declined, s.at >= started.timeIntervalSince1970 {
            fail(RepositoryConsent.declined)
        }
        if let s, s.says != last, s.says != RepositoryConsent.declined {
            last = s.says
            say(s.phase == "asking" ? "Waiting for you: \(s.says)" : s.says)
            if s.phase == "failed" { fail("Hooke couldn't open: \(s.says)", next: "use Try again in the Hooke window, then run this again") }
        }
        Thread.sleep(forTimeInterval: 1)
    }
    fail("Hooke didn't finish opening in time.", next: "check the Hooke window, then run this again")
}

// MARK: - The door

struct Reply { let status: Int; let body: [String: Any] }

func request(_ method: String, _ path: String, query: [URLQueryItem] = [], body: [String: Any]? = nil, token: String? = nil,
             base: URL) -> Reply {
    var parts = URLComponents(url: base.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
    if !query.isEmpty { parts.queryItems = query }
    var req = URLRequest(url: parts.url!)
    req.httpMethod = method
    req.timeoutInterval = 30
    req.setValue("1", forHTTPHeaderField: "Hooke-Contract")
    if let token { req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
    if let body {
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
    }
    let done = DispatchSemaphore(value: 0)
    var result = Reply(status: 0, body: [:])
    let transport = AgentDoorTransport.session()
    defer { transport.invalidateAndCancel() }
    transport.dataTask(with: req) { data, response, error in
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        let json = (data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
        result = Reply(status: status, body: error != nil && json.isEmpty ? ["says": error!.localizedDescription] : json)
        done.signal()
    }.resume()
    done.wait()
    return result
}

/// A door call that rides out a restart or an update: when Hooke doesn't answer, it waits for it to be ready again (its
/// port may change) and asks once more. Retrying is safe: every effect carries a request key.
func door(_ method: String, _ path: String, query: [URLQueryItem] = [], body: [String: Any]? = nil, token: String?) -> Reply {
    var warned = false
    for _ in 0..<4 {
        let base = waitUntilReady()
        let reply = request(method, path, query: query, body: body, token: token, base: base)
        if reply.status != 0 { return reply }
        if !warned && !jsonOutput { say("Hooke isn't answering (it may be restarting or updating); waiting…"); warned = true }
        Thread.sleep(forTimeInterval: 2)
    }
    return Reply(status: 0, body: ["says": "Hooke didn't answer.", "next": "Check that Hooke is running. " + permissionNext])
}

func refused(_ reply: Reply) -> Never {
    let says = reply.body["says"] as? String ?? (reply.status == 0 ? "Hooke didn't answer." : "Hooke refused (HTTP \(reply.status)).")
    fail(says, next: reply.body["next"] as? String ?? "")
}

// MARK: - Which agent, and its token in the Keychain

let labels = ["claude-code": "Claude Code", "codex": "Codex", "cursor": "Cursor", "other": "An agent"]
let skillFolders = ["claude-code": ".claude/skills", "codex": ".agents/skills", "cursor": ".cursor/skills", "other": ".agents/skills"]

/// Every command names its agent, so one agent never acts with another's connection (its work would be recorded as
/// the other's).
func agent() -> String {
    guard let agent = options["agent"] ?? ProcessInfo.processInfo.environment["HOOKE_AGENT"], labels[agent] != nil else {
        fail("Say which agent you are.", next: "pass --agent claude-code (or codex, cursor, other)")
    }
    return agent
}

func keychain(_ query: [String: Any]) -> [String: Any] {
    [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: app.keychainService].merging(query) { $1 }
}

/// A session that can't reach the login Keychain (it is locked there, as over SSH): said as that, never as "not
/// connected" (found on a fresh Mac: connect over SSH lost its one-time claim).
let keychainLocked = "This session cannot access the Mac Keychain. A sandbox or locked login can cause this."
let permissionNext = "If sandboxed, request normal approval for this exact bundled hooke command to access the Mac Keychain and loopback. Keep the sandbox enabled. Otherwise use a signed-in Mac session."
let keychainLockedNext = permissionNext

func saveToken(_ token: String, agent: String, label: String) {
    let account = connectionAccount(agent)
    SecItemDelete(keychain([kSecAttrAccount as String: account]) as CFDictionary)
    let status = SecItemAdd(keychain([kSecAttrAccount as String: account, kSecValueData as String: Data(token.utf8),
                                      kSecAttrLabel as String: "Hooke agent connection (\(account))"]) as CFDictionary, nil)
    if status != errSecSuccess {
        fail("Hooke connected \(label), but the connection couldn't be kept in your Keychain (\(status)).",
             next: "disconnect \(label) in Hooke's Settings → Connected agents, then run hooke connect in Terminal on this Mac")
    }
}

/// Checked before asking Hooke: the token a confirm gives is handed over once, so it must have somewhere to go.
func checkKeychainWritable() {
    let probe = keychain([kSecAttrAccount as String: "hooke-probe-\(UUID().uuidString)", kSecValueData as String: Data("probe".utf8)])
    let status = SecItemAdd(probe as CFDictionary, nil)
    SecItemDelete(probe.filter { $0.key != kSecValueData as String } as CFDictionary)
    if status == errSecInteractionNotAllowed { fail(keychainLocked, next: keychainLockedNext) }
    if status != errSecSuccess { fail("Your Keychain can't keep Hooke's connection here (\(status)).", next: keychainLockedNext) }
}

/// An agent Hooke started itself (ADR 0029; services/orchestrator/agents) is given its own connection in a mode-0600 file
/// named by HOOKE_CONNECTION_FILE. That file is used instead of the Keychain, for this process only; nothing is written
/// to the Keychain, and such an agent never connects again. Hooke deletes the file and revokes the connection when the
/// agent ends.
let connectionFile = ProcessInfo.processInfo.environment["HOOKE_CONNECTION_FILE"].flatMap { $0.isEmpty ? nil : $0 }

func launchToken(_ path: String) -> String {
    guard let data = FileManager.default.contents(atPath: path),
          let token = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
          !token.isEmpty else {
        fail("The connection Hooke gave this agent can't be read: Hooke may have stopped it.",
             next: "ask the researcher to start the agent again from Hooke")
    }
    return token
}

func tokenLookup(agent: String) -> (token: String?, locked: Bool) {
    if let path = connectionFile { return (launchToken(path), false) }
    var found: CFTypeRef?
    let one = keychain([kSecAttrAccount as String: connectionAccount(agent), kSecReturnData as String: true, kSecMatchLimit as String: kSecMatchLimitOne])
    let status = SecItemCopyMatching(one as CFDictionary, &found)
    guard status == errSecSuccess, let data = found as? Data else {
        return (nil, status != errSecItemNotFound)
    }
    return (String(decoding: data, as: UTF8.self), false)
}

func token(agent: String) -> String? { tokenLookup(agent: agent).token }

func connected() -> String {
    let me = agent()
    let found = tokenLookup(agent: me)
    if found.locked { fail(keychainLocked, next: keychainLockedNext) }
    guard let token = found.token else {
        let who = labels[me]! + (connectionName.map { " (\($0))" } ?? "")
        fail("\(who) isn't connected to Hooke.", next: "use your existing connection with normal command approval if sandboxed. Otherwise run hooke connect --agent \(me)\(connectionOption())")
    }
    return token
}

// MARK: - The skill

let skillMarker = ".installed-by-hooke"

func skillTarget(_ agent: String) -> URL {
    FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(skillFolders[agent] ?? ".agents/skills")
        .appendingPathComponent("hooke")
}

func skillVersion(at folder: URL) -> Int? {
    guard let text = try? String(contentsOf: folder.appendingPathComponent("SKILL.md"), encoding: .utf8),
          let line = text.split(separator: "\n").first(where: { $0.trimmingCharacters(in: .whitespaces).hasPrefix("version:") }) else { return nil }
    return Int(line.split(separator: ":").last?.trimmingCharacters(in: CharacterSet(charactersIn: " \"'")) ?? "")
}

/// Installs or refreshes the Hooke skill. It never touches a connection, and it never replaces a folder named hooke
/// that Hooke didn't install.
func installSkill(agent: String) -> String {
    guard let source = app.skillSource, FileManager.default.fileExists(atPath: source.appendingPathComponent("SKILL.md").path) else {
        fail("This Hooke has no skill to install.", next: "update Hooke")
    }
    let fm = FileManager.default
    let target = skillTarget(agent)
    if fm.fileExists(atPath: target.path) && !fm.fileExists(atPath: target.appendingPathComponent(skillMarker).path) {
        fail("There's already a skill folder at \(target.path) that Hooke didn't install, so it was left as it is.",
             next: "move it aside, then run hooke skill update --agent \(agent)")
    }
    try? fm.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
    let staged = target.deletingLastPathComponent().appendingPathComponent(".hooke-\(UUID().uuidString)")
    do {
        try fm.copyItem(at: source, to: staged)
        try Data("Installed by \(app.bundle?.path ?? "a development hooke") (\(app.channel)). hooke skill update refreshes it.\n".utf8)
            .write(to: staged.appendingPathComponent(skillMarker))
        if fm.fileExists(atPath: target.path) { _ = try fm.replaceItemAt(target, withItemAt: staged) }
        else { try fm.moveItem(at: staged, to: target) }
    } catch {
        try? fm.removeItem(at: staged)
        fail("The Hooke skill couldn't be installed at \(target.path): \(error.localizedDescription)")
    }
    return target.path
}

// MARK: - Commands

func connect(continuing: Bool = false, repo: [String: Any]? = nil) {
    if connectionFile != nil {
        fail("This agent was started by Hooke and already has its own connection.", next: "run hooke status")
    }
    let me = agent()
    let label = options["label"] ?? (labels[me]! + (connectionName.map { " (\($0))" } ?? ""))
    var bytes = [UInt8](repeating: 0, count: 32)
    guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { fail("No randomness for the secret.") }
    let secret = bytes.map { String(format: "%02x", $0) }.joined()
    checkKeychainWritable()
    let digest = Data(secret.utf8).sha256Hex
    var initialScope: String?
    var request: [String: Any] = ["label":label, "kind":me, "secretSha256":digest]
    if let repo, app.bundle != nil {
        request["repository"] = repo
        if let checkout = repo["checkout"] as? String, let name = repo["name"] as? String,
           ["stopped", "asking"].contains(state()?.phase ?? "stopped") {
            let text = ["repo-v1", me, digest, checkout, name, "new", Data(label.utf8).base64EncodedString()].joined(separator: "|")
            if let consent = RepositoryConsent(text) {
                try? FileManager.default.createDirectory(at: app.support, withIntermediateDirectories: true)
                try? Data(text.utf8).write(to: app.support.appendingPathComponent(RepositoryConsent.file), options: .atomic)
                initialScope = text
                if !jsonOutput { say("In Hooke, confirm \(name) · \(consent.checkCode) to connect and set up local tools.") }
            }
        }
    }
    let asked = door("POST", "api/agent/v1/connect", body: request, token: nil)
    guard asked.status == 202, let pending = asked.body["pending"] as? [String: Any], let pid = pending["id"] as? String,
          let code = pending["code"] as? String else { refused(asked) }
    let started = Date()
    // Give a matching first-launch decision time to arrive before prompting for a second code.
    var notified = false
    let delay = initialScope != nil && initialScope == (pending["repoScope"] as? String) ? 5.0 : 0.0
    while Date().timeIntervalSince(started) < 600 {
        let claim = door("POST", "api/agent/v1/connect/\(pid)/claim", body: ["secret": secret], token: nil)
        if claim.status == 200, let token = claim.body["token"] as? String, let connection = claim.body["connection"] as? [String: Any] {
            saveToken(token, agent: me, label: label)
            let skill = flags.contains("no-skill") ? nil : installSkill(agent: me)
            if continuing { return }
            if jsonOutput { printJSON(["ok": true, "connection": connection, "skill": skill as Any]); return }
            say("Connected: \(label) can use Hooke (\(connection["id"] ?? "")).")
            if let skill { say("The Hooke skill is installed at \(skill); new sessions of \(label) will know how to use Hooke.") }
            say("Next: hooke example --agent \(me)\(connectionOption())")
            return
        }
        if claim.status != 202 { refused(claim) }
        if !notified && Date().timeIntervalSince(started) >= delay {
            notified = true
            if !jsonOutput { say("If Hooke asks, confirm \(label) with code \(code).") }
            else { FileHandle.standardError.write(Data("Confirm \(label) in Hooke. Code \(code).\n".utf8)) }
        }
        Thread.sleep(forTimeInterval: 1)
    }
    fail("Nobody confirmed the connection in Hooke in ten minutes.", next: "run hooke connect --agent \(me)\(connectionOption()) again")
}

func status() {
    if !flags.contains("wait") && app.bundle != nil && doorURL() == nil {
        // Not open (or still opening): say where it is without opening it.
        if let s = state(), s.phase != "stopped" {
            if jsonOutput { printJSON(["ok": true, "phase": s.phase, "says": s.says, "version": s.version, "channel": s.channel]); return }
            say("Hooke \(s.version) (\(s.channel)): \(s.says)")
            return
        }
        if jsonOutput { printJSON(["ok": true, "phase": "stopped", "says": "Hooke isn't running."]); return }
        say("Hooke isn't running. hooke status --wait opens it.")
        return
    }
    let me = options["agent"] ?? ProcessInfo.processInfo.environment["HOOKE_AGENT"]
    let found = me.flatMap { labels[$0] != nil ? tokenLookup(agent: $0) : nil }
    guard let me, let token = found?.token else {
        _ = waitUntilReady()
        if found?.locked == true {
            if jsonOutput { printJSON(["ok": true, "phase": "ready", "connected": NSNull(), "says": keychainLocked, "next": permissionNext]); return }
            say("Hooke is open. \(keychainLocked) Next: \(keychainLockedNext).")
            return
        }
        let next = "hooke connect --agent \(me ?? "<claude-code|codex|cursor|other>")\(connectionOption())"
        if jsonOutput { printJSON(["ok": true, "phase": "ready", "connected": false,
                                   "connectionName": connectionName.map { $0 as Any } ?? NSNull(), "next": next]); return }
        say("Hooke is open. To connect: \(next).")
        return
    }
    let reply = door("GET", "api/agent/v1/status", token: token)
    guard reply.status == 200 else { refused(reply) }
    var body = reply.body
    body["connectionName"] = connectionName.map { $0 as Any } ?? NSNull()
    let iface = body["interface"] as? [String: Any] ?? [:]
    let installed = skillVersion(at: skillTarget(me))
    let skillOld = (iface["minSkill"] as? Int).map { (installed ?? 0) < $0 } ?? false
    body["skill"] = ["installed": installed as Any, "outdated": skillOld]
    if jsonOutput { printJSON(body); return }
    let appInfo = body["app"] as? [String: Any] ?? [:]
    let connection = body["connection"] as? [String: Any] ?? [:]
    say("Hooke \(appInfo["version"] as? String ?? "(source)") (\(appInfo["channel"] ?? app.channel)) is open; connected as \(connection["label"] ?? me).")
    if let minimum = iface["minCli"] as? Int, minimum > cliVersion { say("This hooke is older than Hooke asks for: update Hooke.") }
    if let version = iface["version"] as? Int, version != interfaceVersion { say("Hooke's door is version \(version); this hooke speaks \(interfaceVersion).") }
    if skillOld { say("The Hooke skill is out of date: hooke skill update --agent \(me).") }
}

func tools() {
    let token = connected()
    let query = words.joined(separator: " ")
    let reply = door("GET", "api/agent/v1/tools",
                     query: [URLQueryItem(name: "perPage", value: "100")] + (query.isEmpty ? [] : [URLQueryItem(name: "q", value: query)]),
                     token: token)
    guard reply.status == 200 else { refused(reply) }
    if !query.isEmpty, (reply.body["tools"] as? [[String: Any]])?.isEmpty == true {
        if jsonOutput { var empty = reply.body; empty["next"] = "Run hooke doctor in your linked checkout for repository tools."; printJSON(empty) }
        else { say("No matches in the live catalog. Run hooke doctor in your linked checkout for repository tools.") }
        return
    }
    if jsonOutput { printJSON(reply.body); return }
    for tool in reply.body["tools"] as? [[String: Any]] ?? [] {
        let next = tool["next"] as? String
        say("\(tool["id"] ?? "")  \(tool["name"] ?? ""): \(tool["task"] ?? "")  [\(tool["state"] ?? "")\(next.map { ": " + $0 } ?? "")]")
    }
}

/// Follows work to its end, through restarts: every poll finds Hooke again, and a restart's `interrupted` is said.
func follow(_ operation: [String: Any], token: String, importing: Bool = false) -> [String: Any] {
    guard let id = operation["id"] as? String else { return operation }
    var last = ""
    var current = operation
    var delay = importing ? 0.05 : 0.25
    while true {
        let progress = (current["progress"] as? [String: Any])?["says"] as? String ?? ""
        let stateNow = current["state"] as? String ?? ""
        let line = progress.isEmpty ? stateNow : progress
        if line != last && !jsonOutput && !importing && line != "admitted" && line != "Retained result ready" {
            say("… \(line)"); last = line
        }
        if ["succeeded", "failed", "cancelled", "interrupted"].contains(stateNow) { return current }
        Thread.sleep(forTimeInterval: delay)
        delay = min(0.5, delay * 2)
        let reply = door("GET", "api/agent/v1/operations/\(id)", token: token)
        guard reply.status == 200, let next = reply.body["operation"] as? [String: Any] else { refused(reply) }
        current = next
    }
}

func report(_ operation: [String: Any]) -> Never {
    let outcome = operation["outcome"] as? [String: Any] ?? [:]
    let link = (outcome["page"] as? String).flatMap { AgentLinks.link(scheme: app.urlScheme, page: $0) }
    if jsonOutput {
        var out = operation
        if let link { out["openInHooke"] = link }
        printJSON(["ok": operation["state"] as? String == "succeeded", "operation": out])
    } else {
        say("\(operation["state"] ?? ""): \(outcome["says"] as? String ?? "")")
        if let markdown = outcome["markdown"] as? String { say(markdown) }
        if let path = outcome["previewDownload"] as? String {
            say("Outline preview — hooke download '\(path)' --output preview.png --agent \(agent())\(connectionOption())")
        }
        if let next = outcome["next"] as? String { say("Next: \(next)") }
        if let shown = outcome["shownInHooke"] as? Bool { say(shown ? "Hooke shows it." : "It's saved, but no Hooke window showed it yet.") }
        if let link { say("Open in Hooke: \(link)") }
        if operation["tool"] as? String == "open", let project = outcome["project"] as? String {
            say("Your Project: \(project). Run capabilities there with: hooke run <capability> --project \(project)")
        }
        say("Operation \(operation["id"] ?? "") · request key \(operation["requestKey"] ?? "") (the same key finds this again; it never runs it twice)")
    }
    exit(operation["state"] as? String == "succeeded" ? 0 : 1)
}

func call(_ tool: String, arguments: [String: Any]) -> Never {
    let token = connected()
    let key = options["key"] ?? "\(tool)-\(UUID().uuidString.lowercased())"
    report(submit(tool, arguments: arguments, token: token, key: key))
}

func submit(_ tool: String, arguments: [String: Any], token: String, key: String) -> [String: Any] {
    var body: [String: Any] = ["tool": tool, "args": arguments, "requestKey": key]
    if let project = options["project"] { body["project"] = project }
    let reply = door("POST", "api/agent/v1/operations", body: body, token: token)
    guard reply.status == 200 || reply.status == 202, let operation = reply.body["operation"] as? [String: Any] else { refused(reply) }
    if reply.body["made"] as? Bool == false && !jsonOutput { say("That request key was already used for this request: following it, not running it again.") }
    return follow(operation, token: token)
}


// Only the locator and code context reach Hooke. Never send raw remote URLs.
func git(_ args: String...) -> String? {
    let p = Process(), pipe = Pipe()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/git")
    p.arguments = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"] + args
    p.environment = ["PATH": "/usr/bin:/bin", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"]
    p.standardOutput = pipe
    p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return nil }
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return p.terminationStatus == 0 ? String(decoding: data, as: UTF8.self).trimmingCharacters(in: .newlines) : nil
}

func checkout() -> [String: Any] {
    guard let root = git("rev-parse", "--show-toplevel"),
          let common = git("rev-parse", "--path-format=absolute", "--git-common-dir"),
          let status = git("status", "--porcelain", "--ignore-submodules=all") else {
        fail("Open a Git checkout first.", next: "run this from your research repository on this Mac")
    }
    var name = String(URL(fileURLWithPath: common).deletingLastPathComponent().lastPathComponent
        .replacingOccurrences(of: "[^A-Za-z0-9_.-]", with: "-", options: .regularExpression).prefix(100))
    if let origin = git("config", "--local", "--get", "remote.origin.url"),
       origin.range(of: #"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?$"#, options: [.regularExpression, .caseInsensitive]) != nil {
        name = origin.replacingOccurrences(of: ":", with: "/").split(separator: "/").suffix(2).joined(separator: "/")
        if name.hasSuffix(".git") { name.removeLast(4) }
    }
    func locator(_ path: String) -> String { Data(URL(fileURLWithPath: path).resolvingSymlinksInPath().path.utf8).sha256Hex }
    return ["name": name, "checkout": locator(common), "worktree": locator(root),
            "branch": git("symbolic-ref", "--quiet", "--short", "HEAD") ?? "detached",
            "revision": git("rev-parse", "--verify", "HEAD") ?? "unborn", "dirty": !status.isEmpty]
}

/// Only the three reviewed report files may be selected via a directory shortcut.
func researchInputs(_ arguments: [String], scoreReview: Bool) -> [(String, String)] {
    var ports: Set<String> = []
    var inputs: [(String, String)] = []
    func add(_ port: String, _ value: String) {
        guard ports.insert(port).inserted, !value.isEmpty, value != "@" else {
            fail("Use a distinct port=filename or port=@operation for each input.")
        }
        inputs.append((port, value))
    }
    for input in arguments {
        let pair = input.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
        guard pair.count == 2, !pair[0].isEmpty, !pair[1].isEmpty else {
            fail("Use port=filename or port=@operation for each input.")
        }
        let port = String(pair[0]), value = String(pair[1])
        if scoreReview && ["baseline", "candidate"].contains(port) && !value.hasPrefix("@") {
            let folder = URL(fileURLWithPath: value, isDirectory: true).standardizedFileURL
            for (suffix, file) in [("aggregate", "agg_results.csv"), ("targets", "results.csv"), ("meta", "run_meta.json")] {
                let path = folder.appendingPathComponent(file)
                guard let info = try? path.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
                      info.isRegularFile == true, info.isSymbolicLink == false else {
                    fail("Expected a regular \(file) in the \(port) results directory.")
                }
                add(port + "_" + suffix, path.path)
            }
        } else { add(port, value) }
    }
    if scoreReview && ports != ["baseline", "candidate"] &&
        ports != ["baseline_aggregate", "baseline_targets", "baseline_meta", "candidate_aggregate", "candidate_targets", "candidate_meta"] {
        fail("Choose two score operations or two report directories.", next: "hooke compare cell-eval2 baseline=run-a candidate=run-b")
    }
    return inputs
}

/// A saved score review can be read across authorized connections without another six imports.
/// The server verifies the hashes of what was actually retained. No image, matrix or paid call is cached here.
func reviewDigests(_ inputs: [(String, String)]) -> [String: String] {
    var result: [String: String] = [:]
    for (port, value) in inputs {
        guard let file = FileHandle(forReadingAtPath: value) else { fail("Cannot read \(port).") }
        defer { try? file.close() }
        let limit = 16 << 20
        guard let data = try? file.read(upToCount: limit + 1), !data.isEmpty, data.count <= limit else {
            fail("Choose a nonempty report up to 16 MiB for \(port).")
        }
        result[port] = data.sha256Hex
    }
    return result
}

// One authorized helper invocation. Keep the original link and science checks and
// independent request keys, including when a caller retries a named analysis.
func repoCommand(_ command: String) {
    let starting = command == "start"
    var name = command
    if starting {
        guard !flags.contains("cloud"), options["project"] == nil else {
            fail("Start uses the default local setup. For a specific Project or cloud, use hooke init separately.")
        }
        if words.isEmpty {
            words = ["instanseg-brightfield"]
            flags.insert("example")
            name = "analyze"
        } else {
            name = words.removeFirst()
            guard ["compare", "analyze"].contains(name), !words.isEmpty else {
                fail("Use hooke start alone for the included image or follow start with analyze or compare and its inputs.")
            }
        }
    }
    if flags.contains("cloud") && name != "init" { fail("--cloud only applies to a new Project at init.") }
    let demo = flags.contains("example")
    let reviewDemo = demo && name == "compare" && words.first == "cell-eval2"
    if demo && ((!reviewDemo && name != "analyze") || words.count != 1 || options["params"] != nil) {
        fail("Use hooke analyze TOOL --example or hooke compare cell-eval2 --example without other inputs.")
    }
    let repo = checkout()
    if name == "init" || starting {
        let existing = tokenLookup(agent: agent())
        if existing.locked { fail(keychainLocked, next: keychainLockedNext) }
        if existing.token == nil {
            connect(continuing: true, repo: !flags.contains("cloud") && options["project"] == nil ? repo : nil)
        }
        var args: [String: Any] = ["repo": repo, "cloud": flags.contains("cloud")]
        if let project = options.removeValue(forKey: "project") { args["session"] = project }
        if !starting { call("repository.link", arguments: args) }
        let link = submit("repository.link", arguments: args, token: connected(),
                          key: "repository.link-" + UUID().uuidString.lowercased())
        guard link["state"] as? String == "succeeded" else { report(link) }
        guard let result = link["outcome"] as? [String: Any], let project = result["project"] as? String else {
            fail("The link did not identify its Project. Nothing was analyzed.")
        }
        // Pin resolution to the approved Project, even if the repo is relinked during setup.
        options["project"] = project
        if !jsonOutput {
            say("Connected \(repo["name"] ?? "") · Project \(project)")
            if demo && words.first == "instanseg-brightfield" {
                say("Running InstanSeg locally on the included CC0 microscopy image. First setup can take several minutes.")
            }
        }
    }
    let scoreReview = name == "compare" && words.first == "cell-eval2"
    var raw = Array(words.dropFirst())
    if reviewDemo {
        // Import the same six immutable inputs as a real review. Never search the user's checkout for examples.
        guard let root = app.bundle?.appendingPathComponent("Contents/Resources/app/assets/examples/eval") else {
            fail("The score example needs the bundled Mac command.")
        }
        raw = ["baseline=" + root.appendingPathComponent("baseline").path,
               "candidate=" + root.appendingPathComponent("challenger").path]
    }
    let scorePair = scoreReview && raw.contains { $0.hasPrefix("real=") }
    let imagePair = name == "compare" && words.first == "segmentation" && raw.contains { $0.hasPrefix("image=") }
    let selected = researchInputs(raw, scoreReview: scoreReview && !scorePair)
    if scorePair || imagePair {
        let ports = Set(selected.map { $0.0 })
        let expected: Set<String> = scorePair ? ["real", "baseline", "candidate"] : ["image"]
        guard ports == expected && selected.allSatisfy({ !$0.1.hasPrefix("@") }) else {
            fail("Use a file for each input: " + expected.sorted().joined(separator: ", "))
        }
    }
    let token = connected()
    let action = ["history", "report"].contains(name) ? "history" : (["doctor", "tools"].contains(name) ? "doctor" : "resolve")
    var body: [String: Any] = ["repo": repo, "action": action]
    if let file = options["for"] { body["extension"] = URL(fileURLWithPath: file).pathExtension.lowercased() }
    if let id = words.first, action == "history" { body["operation"] = id }
    if scoreReview && selected.count == 6 && options["key"] == nil && options["params"] == nil {
        body["reportSha256"] = reviewDigests(selected)
    }
    let response = door("POST", "api/agent/v1/repository", body: body, token: token)
    guard response.status == 200, let sid = response.body["project"] as? String else { refused(response) }
    if let selected = options["project"], selected != sid { fail("That Project does not match this repository.") }
    if let saved = response.body["savedReview"] as? [String: Any],
       let outcome = saved["outcome"] as? [String: Any], let id = saved["id"] as? String {
        if jsonOutput { printJSON(["ok":true, "reused":true, "operation":saved]) }
        else {
            say("Reused \(id) by \(saved["byLabel"] ?? "a Project contributor"). All six reports match.")
            say(outcome["markdown"] as? String ?? "")
        }
        return
    }
    if action != "resolve" {
        if !jsonOutput, let markdown = response.body["markdown"] as? String { say(markdown) }
        else if !jsonOutput, let rows = response.body["tools"] as? [[String: Any]] {
            let policy = response.body["localOnly"] as? Bool == true ? "local-only" : "cloud requires approval"
            say("\(repo["name"] ?? "") · Project \(sid) · \(response.body["access"] ?? "") · \(policy)")
            for row in rows {
                let ready = row["ready"] as? Bool == true
                let setup = ready ? "ready" : (row["why"] as? String ?? "needs setup")
                let ports = (row["inputs"] as? [String] ?? []).map { $0 + "=…" }.joined(separator: " ")
                let parameters = row["parameters"] as? [String: Any] ?? [:]
                let keys = (parameters["properties"] as? [String: Any] ?? parameters).keys.sorted()
                let settings = keys.isEmpty ? "" : " · --params JSON (\(keys.joined(separator: ", ")))"
                say("  \(setup) · hooke \(row["command"] ?? "") \(row["id"] ?? "") \(ports)\(settings)")
            }
            say(response.body["says"] as? String ?? "")
        } else { printJSON(response.body) }
        return
    }
    options["project"] = sid
    guard let capability = words.first else { fail("Choose a capability.", next: "hooke doctor") }
    if name == "prepare" { call("science.prepare", arguments: ["repo": repo, "capability": capability]) }
    var inputs = [String: Any]()
    let key = options["key"] ?? "repo-" + UUID().uuidString
    options["key"] = key
    guard let params = try? JSONSerialization.jsonObject(with: Data((options["params"] ?? "{}").utf8)) as? [String: Any] else {
        fail("--params requires a JSON object")
    }
    if imagePair && params.isEmpty {
        fail("Provide candidate settings to compare with the default.", next: "hooke compare segmentation image=FILE --params '{\"pixel_size\":0.8}'")
    }
    if scorePair && !params.isEmpty { fail("Use two analyze commands to score with custom parameters.") }
    for (port, value) in selected {
        if value.hasPrefix("@") { inputs[port] = String(value.dropFirst()); continue }
        let file = URL(fileURLWithPath: value).standardizedFileURL.path
        let childKey = "file-" + Data((key + "\u{0}" + port).utf8).sha256Hex
        let imported = door("POST", "api/agent/v1/operations",
            body: ["tool": "project.import", "args": ["file": file], "project": sid, "requestKey": childKey], token: token)
        guard let op = imported.body["operation"] as? [String: Any] else { refused(imported) }
        let done = follow(op, token: token, importing: true)
        guard done["state"] as? String == "succeeded", let result = done["outcome"] as? [String: Any],
              let ref = result["artifact"] else { report(done) }
        inputs[port] = ref
    }
    // One client invocation, two independent local runs. Both consume the same retained
    // reference, even if a training script replaces the original while the first run is in flight.
    if scorePair || imagePair {
        var pair = [String: String]()
        var previews = [String: String]()
        for side in ["baseline", "candidate"] {
            let files: [String: Any] = scorePair ? ["real": inputs["real"]!, "prediction": inputs[side]!] : inputs
            let settings: [String: Any] = imagePair && side == "candidate" ? params : [:]
            let args: [String: Any] = ["repo": repo, "inputs": files, "params": settings,
                "capability": scorePair ? "vcc-fold-score" : "instanseg-brightfield", "prepareIfNeeded": true]
            let childKey = "analyze-" + Data((key + "\u{0}" + side).utf8).sha256Hex
            if !jsonOutput { say("Running \(side)…") }
            let run = submit("science.analyze", arguments: args, token: token, key: childKey)
            guard run["state"] as? String == "succeeded", let id = run["id"] as? String else { report(run) }
            pair[side] = id
            if !jsonOutput { say("\(side) · \(id)") }
            previews[side] = (run["outcome"] as? [String: Any])?["previewDownload"] as? String
        }
        let review: [String: Any] = ["repo": repo, "capability": capability, "inputs": pair, "params": [String: Any]()]
        var done = submit("science.compare", arguments: review, token: token, key: key)
        if !previews.isEmpty {
            if jsonOutput { done["previewDownloads"] = previews }
            else {
                for side in previews.keys.sorted() {
                    say("\(side) outline — hooke download '\(previews[side]!)' --output \(side).png --agent \(agent())\(connectionOption())")
                }
            }
        }
        report(done)
    }
    var request: [String: Any] = ["repo": repo, "capability": capability, "inputs": inputs, "params": params]
    if demo && !reviewDemo { request["example"] = true }
    if name == "analyze" { request["prepareIfNeeded"] = true }
    call("science." + name, arguments: request)
}

func operationCommand() -> Never {
    let token = connected()
    guard let id = words.first else { fail("Say which operation.", next: "hooke operations lists them") }
    let reply = door("GET", "api/agent/v1/operations/\(id)", token: token)
    guard reply.status == 200, let operation = reply.body["operation"] as? [String: Any] else { refused(reply) }
    report(flags.contains("follow") ? follow(operation, token: token) : operation)
}

func operations() {
    let token = connected()
    let reply = door("GET", "api/agent/v1/operations", token: token)
    guard reply.status == 200 else { refused(reply) }
    if jsonOutput { printJSON(reply.body); return }
    for op in reply.body["operations"] as? [[String: Any]] ?? [] {
        say("\(op["id"] ?? "")  \(op["tool"] ?? "")  \(op["state"] ?? "")  key \(op["requestKey"] ?? "")")
    }
    if let unreadable = reply.body["unreadable"] as? [String], !unreadable.isEmpty { say("Unreadable records: \(unreadable.joined(separator: ", "))") }
}

func cancel() {
    let token = connected()
    guard let id = words.first else { fail("Say which operation.", next: "hooke operations lists them") }
    let reply = door("POST", "api/agent/v1/operations/\(id)/cancel", token: token)
    guard reply.status == 200, let operation = reply.body["operation"] as? [String: Any] else { refused(reply) }
    if jsonOutput { printJSON(reply.body); return }
    say(operation["state"] as? String == "cancelRequested" ? "Asked it to stop; it has stopped once hooke operation \(id) says cancelled."
        : "It already ended: \(operation["state"] ?? "").")
}

func openPage() {
    let token = connected()
    guard let target = words.first else { _ = waitUntilReady(); launch(); say("Brought Hooke forward."); return }
    if !target.hasPrefix("#") {
        // A file of the researcher's: into Hooke's library, opened in a Project of the agent's own.
        let path = URL(fileURLWithPath: (target as NSString).expandingTildeInPath).standardizedFileURL.path
        call("open", arguments: ["file": path])
    }
    let page = target
    let reply = door("POST", "api/agent/v1/open", body: ["page": page], token: token)
    guard reply.status == 200 else { refused(reply) }
    if jsonOutput { printJSON(reply.body); return }
    say(reply.body["says"] as? String ?? "")
}

// Generic transports for newly discovered resource routes: no scientific logic or credentials in stdout.
func resourcePath(_ raw: String) -> (String, [URLQueryItem]) {
    guard let parts = URLComponents(string: raw), parts.scheme == nil, parts.host == nil, parts.fragment == nil,
          parts.path.range(of: #"^[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*$"#, options: .regularExpression) != nil else {
        fail("Use a relative resource path inside Hooke's agent door.", next: "for example: studies?session=2026-10-28")
    }
    return ("api/agent/v1/" + parts.path, parts.queryItems ?? [])
}

func resourceRequest() {
    guard words.count >= 2, ["GET", "POST"].contains(words[0]) else { fail("Use hooke api GET|POST <resource-path> [json].") }
    let (path, query) = resourcePath(words[1])
    var body: [String: Any]? = nil
    if words.count > 2 {
        guard words[0] == "POST", let parsed = try? JSONSerialization.jsonObject(with: Data(words[2].utf8)) as? [String: Any]
        else { fail("POST takes one JSON object; GET takes no body.") }
        body = parsed
    }
    let response = door(words[0], path, query: query, body: body, token: connected())
    guard (200..<300).contains(response.status) else { refused(response) }
    printJSON(response.body)
}

func downloadResource() {
    let fm = FileManager.default
    guard let raw = words.first, let output = options["output"] else { fail("Use hooke download <resource-path> --output <new-file>.") }
    let (path, query) = resourcePath(raw)
    let target = URL(fileURLWithPath: (output as NSString).expandingTildeInPath).standardizedFileURL
    if fm.fileExists(atPath: target.path) { fail("The output already exists; choose a new file.") }
    let token = connected()
    var parts = URLComponents(url: waitUntilReady().appendingPathComponent(path), resolvingAgainstBaseURL: false)!
    parts.queryItems = query
    var req = URLRequest(url: parts.url!); req.timeoutInterval = 3600
    req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
    req.setValue("1", forHTTPHeaderField: "Hooke-Contract")
    let done = DispatchSemaphore(value: 0)
    var failure: String? = nil
    var bytes: Int64 = 0
    let transport = AgentDoorTransport.session()
    defer { transport.invalidateAndCancel() }
    transport.downloadTask(with: req) { temporary, response, error in
        defer { done.signal() }
        guard error == nil, let temporary, let http = response as? HTTPURLResponse, http.statusCode == 200 else {
            failure = error?.localizedDescription ?? "Hooke refused the download (HTTP \((response as? HTTPURLResponse)?.statusCode ?? 0))."; return
        }
        do {
            let attributes = try fm.attributesOfItem(atPath: temporary.path)
            bytes = (attributes[.size] as? NSNumber)?.int64Value ?? 0
            if http.expectedContentLength >= 0 && bytes != http.expectedContentLength { failure = "The download was incomplete."; return }
            try fm.moveItem(at: temporary, to: target)
        } catch { failure = error.localizedDescription }
    }.resume()
    done.wait()
    if let failure { fail(failure, next: "retry to a new file; no existing output was replaced") }
    printJSON(["ok": true, "file": target.path, "bytes": bytes])
}

let usage = """
hooke: use the Hooke app this command ships in, from your coding agent. Every command takes --agent <kind>
(claude-code, codex, cursor, other), or the HOOKE_AGENT environment variable.
Use --connection <name> (or HOOKE_CONNECTION) on every command for a named connection.
Omit it to keep using your existing unnamed connection; --label only changes the displayed name at connect.

  hooke api GET|POST <path> [json]        Call a discovered agent-door resource.
  hooke download <path> --output FILE    Stream an authorized output into a new file.
  hooke start                            Link this checkout and segment the included CC0 image locally.
  hooke start analyze|compare ...        Link and run the named local task instead, using its normal inputs.
  hooke init [--project ID] [--cloud]    Link this checkout. New Projects are local-only unless --cloud is requested.
  hooke doctor | tools --for FILE        Inspect supported analyses and preparation requirements.
  hooke prepare TOOL                     Ask the owner to prepare this tool.
  hooke analyze TOOL port=FILE ...       Run locally. Hooke asks on the Mac before required setup.
                                          --params takes JSON, for example '{"pixel_size":0.5}'.
  hooke analyze TOOL --example           Run with the included demonstration inputs.
  hooke compare cell-eval2 --example     Review bundled synthetic reports, without installing a model.
  hooke compare TOOL port=@OP ...        Compare earlier operations or explicitly named score files.
  hooke compare cell-eval2 real=FILE baseline=FILE candidate=FILE
                                         Score two predictions locally on one held-out fold.
  hooke compare segmentation image=FILE --params '{"pixel_size":0.8}'
                                         Compare local InstanSeg defaults with the requested settings.
  hooke compare cell-eval2 baseline=DIR candidate=DIR
                                         Review two saved cell-eval2 reports.
  hooke cloud TOOL image=FILE            Ask for one approved provider call.
  hooke history | report [OP]            Get evidence in Markdown or --json.
  hooke status [--wait]                  Is Hooke open, and are you connected? --wait opens it and waits.
  hooke connect                          Connect; the researcher confirms once in Hooke's dialog.
  hooke skill update                     Refresh the Hooke skill; changes no connection.
  hooke tools [words]                    What Hooke can do here, and what each needs.
  hooke example [--key K]                Run the guided example; prints the result and an Open in Hooke link.
  hooke open <file>                      Add a file to Hooke and open it in a Project of your own.
  hooke run <capability> ['{json}'] --project P [--key K]
                                         Run any capability hooke tools lists, in your Project P (from open).
  hooke operations | operation <id> [--follow] | cancel <id>
  hooke open <page> | open               Show a page (an operation's) in Hooke, or bring Hooke forward.

  --json for machine-readable output.
"""

guard let command = words.first, !flags.contains("help") else { say(usage); exit(0) }
words.removeFirst()
switch command {
case "status": status()
case "connect": connect()
case "skill":
    guard words.first == "update" else { fail("Did you mean hooke skill update --agent <kind>?") }
    let path = installSkill(agent: agent())
    if jsonOutput { printJSON(["ok": true, "skill": path]) } else { say("The Hooke skill is up to date at \(path).") }
case "tools": if options["for"] != nil { repoCommand(command) } else { tools() }
case "start", "init", "doctor", "prepare", "analyze", "compare", "history", "report", "cloud": repoCommand(command)
case "example": call("example", arguments: [:])
case "call", "run":
    guard let tool = words.first else { fail("Say which tool.", next: "hooke tools lists them") }
    var arguments: [String: Any] = [:]
    if words.count > 1 {
        guard let parsed = try? JSONSerialization.jsonObject(with: Data(words[1].utf8)) as? [String: Any] else {
            fail("The arguments are one JSON object.", next: "for example: hooke call \(tool) '{}' --agent claude-code")
        }
        arguments = parsed
    }
    call(tool, arguments: arguments)
case "api": resourceRequest()
case "download": downloadResource()
case "operations": operations()
case "operation": operationCommand()
case "cancel": cancel()
case "open": openPage()
case "help": say(usage)
case "version": say("hooke \(cliVersion) (door interface \(interfaceVersion), \(app.channel) channel)")
default: fail("Unknown command \(command).", next: "hooke help")
}

// MARK: - SHA-256

extension Data {
    var sha256Hex: String {
        var digest = [UInt8](repeating: 0, count: Int(CC_SHA256_DIGEST_LENGTH))
        withUnsafeBytes { _ = CC_SHA256($0.baseAddress, CC_LONG(count), &digest) }
        return digest.map { String(format: "%02x", $0) }.joined()
    }
}
