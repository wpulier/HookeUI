// What the Mac app and the `hooke` command share (HookeUI/AgentShared.swift; ADR 0026): only allowed pages open, a link
// opens only its own channel's app, and the state file reads back what was written. Run by `make native-test`.
import Foundation

var failures = 0
func check(_ ok: Bool, _ what: String) {
    if ok { print("ok: \(what)") } else { print("FAIL: \(what)"); failures += 1 }
}

let digest = String(repeating: "a", count: 64)
let scoped = "repo-v1|codex|\(digest)|\(digest)|lab/field|new|Q29kZXg="
check(RepositoryConsent(scoped)?.label == "Codex", "the first launch can show the signed scope")
for bad in ["extra|" + scoped, scoped + "|more", scoped.replacingOccurrences(of: "lab/field", with: "lab\nfield"),
            scoped.replacingOccurrences(of: digest, with: "short")] {
    check(RepositoryConsent(bad) == nil, "reject malformed connection intent")
}
// Foundation resolves aliases on disk. A fictional URL without a file cannot stand in for a process.
let qaName = "Signed Hooke-\(UUID().uuidString).app"
let qaBundle = URL(fileURLWithPath: "/tmp/\(qaName)")
let qaExecutable = qaBundle.appendingPathComponent("Contents/MacOS/HookeUI")
try FileManager.default.createDirectory(at: qaExecutable.deletingLastPathComponent(), withIntermediateDirectories: true)
try Data().write(to: qaExecutable)
check(AgentState.ownsProcess(executable: "/private/tmp/\(qaName)/Contents/MacOS/HookeUI", bundle: qaBundle),
      "the same running application is found through both temporary path spellings")
check(!AgentState.ownsProcess(executable: "/tmp/Other.app/Contents/MacOS/HookeUI", bundle: qaBundle),
      "a different copy cannot claim this state file")
check(!AgentState.ownsProcess(executable: qaBundle.appendingPathComponent("Contents/Helpers/hooke").path, bundle: qaBundle),
      "a helper process cannot claim to be the running app")
try FileManager.default.removeItem(at: qaBundle)

let page = "#measurements/e1?session=2026-10-28.2&revision=0"
check(AgentLinks.isPage(page), "a result's measurements page may open")
for bad in ["javascript:alert(1)", "#settings", "#measurements/e1<script>", "https://evil.example/#measurements/e1", ""] {
    check(!AgentLinks.isPage(bad), "\(bad.isEmpty ? "an empty page" : bad) may not open")
}
let link = AgentLinks.link(scheme: "hookeui", page: page)!
check(link.hasPrefix("hookeui://open?page="), "a link is hookeui://open?page=…")
check(AgentLinks.page(from: URL(string: link)!, scheme: "hookeui") == page, "the link gives back its page")
check(AgentLinks.page(from: URL(string: link)!, scheme: "hookeui-beta") == nil, "Beta never opens Stable's link")
check(AgentLinks.page(from: URL(string: "hookeui://run?page=%23measurements/e1")!, scheme: "hookeui") == nil, "a link only opens")
check(AgentLinks.page(from: URL(string: "hookeui://open?page=%23settings")!, scheme: "hookeui") == nil, "a link to another page is ignored")
check(AgentLinks.link(scheme: "hookeui", page: "#settings") == nil, "no link is made to a page that may not open")

let folder = FileManager.default.temporaryDirectory.appendingPathComponent("agent-state-\(UUID().uuidString)")
let state = AgentState(channel: "beta", bundleId: "org.hookeui.HookeUI.beta", urlScheme: "hookeui-beta", version: "0.6.0",
                       build: "5000", phase: "ready", says: "Hooke is open.", port: 8870, pid: 42, at: 1)
try! state.write(to: folder)
check(AgentState.read(from: folder) == state, "the state file reads back what was written")
try! Data("{\"format\":1,\"phase\":\"dancing\"}".utf8).write(to: folder.appendingPathComponent(AgentState.file))
check(AgentState.read(from: folder) == nil, "an unknown or incomplete state reads as none")
try? FileManager.default.removeItem(at: folder)

if failures > 0 { print("\(failures) agent-link checks failed"); exit(1) }
print("all agent-link checks passed")
