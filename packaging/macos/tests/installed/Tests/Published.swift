import AppKit
import XCTest

// Only in an ephemeral, empty hosted Mac. Exercise the actual downloaded and signed application.
@MainActor final class Published: XCTestCase {
    let installed = URL(fileURLWithPath: "/Applications/HookeUI Beta.app")

    func get(_ port: Int, _ path: String) async -> [String: Any] {
        let url = URL(string: "http://127.0.0.1:\(port)/\(path)")!
        let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 4)
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return result
    }

    func testInstalled() async throws {
        continueAfterFailure = false
        let plan = try String(contentsOfFile: "/private/tmp/hooke-installed-test", encoding: .utf8)
        let info = try Data(contentsOf: installed.appendingPathComponent("Contents/Resources/app/packaged.json"))
        let payload = try XCTUnwrap(try JSONSerialization.jsonObject(with: info) as? [String: Any])
        let identity = try XCTUnwrap(payload["identity"] as? [String: Any])
        let revision = try XCTUnwrap(identity["revision"] as? String)
        let app = XCUIApplication(url: installed)
        XCTAssertEqual(app.state, .notRunning)
        app.launch()
        func button(_ title: String) -> XCUIElement {
            app.windows.buttons.matching(NSPredicate(format: "label == %@ OR title == %@", title, title)).firstMatch
        }
        if plan == "first" || plan == "previous" {
            let download = button("Download and Open")
            XCTAssertTrue(download.waitForExistence(timeout: 30))
            download.click()
        }
        let deadline = Date().addingTimeInterval(360)
        var served = false
        while Date() < deadline {
            let health = await get(8870, "api/health")
            if (health["clients"] as? Int ?? 0) > 0 {
                let build = try XCTUnwrap(health["build"] as? [String: Any])
                XCTAssertEqual(build["matches"] as? Bool, true)
                for side in ["backend", "frontend"] {
                    XCTAssertEqual((build[side] as? [String: Any])?["revision"] as? String, revision)
                }
                let page = await get(8870, "build.json")
                XCTAssertEqual(page["revision"] as? String, revision)
                let camera = await get(8865, "api/health")
                XCTAssertEqual(camera["sourceKind"] as? String, "none")
                if plan != "previous" {
                    let launch = try XCTUnwrap(health["launchId"] as? String)
                    XCTAssertEqual(launch, camera["launchId"] as? String)
                }
                served = true
                break
            }
            try await Task.sleep(nanoseconds: 500_000_000)
        }
        XCTAssertTrue(served, "The signed app must open a connected Studio")
        if plan == "update" {
            let expected = try String(contentsOfFile: "/private/tmp/previous-project", encoding: .utf8)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            XCTAssertFalse(expected.isEmpty)
            let projects = await get(8870, "api/sessions")["sessions"] as? [[String: Any]]
            XCTAssertTrue(projects?.contains(where: { $0["id"] as? String == expected }) == true)
        }
        if !button("Open Project…").waitForExistence(timeout: 12) {
            // Returning users can arrive in their saved workspace.
            let add = button("New project")
            XCTAssertTrue(add.waitForExistence(timeout: 15))
            add.click()
        }
        XCTAssertTrue(button("Open Project…").waitForExistence(timeout: 30))
        let legacy = plan == "previous" && button("Start blank").exists
        if !legacy {
            XCTAssertTrue(button("Start a live feed").exists)
            XCTAssertTrue(button("Talk to Hooke").exists)
            XCTAssertTrue(button("New Project").exists)
            XCTAssertFalse(button("Start blank").exists)
        }
        let snapshot = XCTAttachment(screenshot: app.screenshot())
        snapshot.name = "Installed Projects"
        snapshot.lifetime = .keepAlways
        add(snapshot)
        let previous = await get(8870, "api/sessions")["current"] as? String
        button(legacy ? "Start blank" : "New Project").click()
        var opened = false
        for _ in 0..<60 {
            if let session = await get(8870, "api/sessions")["current"] as? String, session != previous {
                if plan == "previous" { print("RecordedPreviousProject \(session)") }
                opened = true
                break
            }
            try await Task.sleep(nanoseconds: 500_000_000)
        }
        XCTAssertTrue(opened, "Create a Project in the installed Mac app")
        // The server allocates the session before WebKit has switched to the new workspace.
        XCTAssertTrue(button("Open Project…").waitForNonExistence(timeout: 30))
        if plan != "previous" {
            // Overview also contains a group called Specimen stage. Clicking that group leaves
            // Overview open. Only the workspace tab reveals the Stage controls.
            let tab = app.windows.descendants(matching: .tab)
                .matching(NSPredicate(format: "label == 'Specimen stage' OR title == 'Specimen stage'")).firstMatch
            XCTAssertTrue(tab.waitForExistence(timeout: 30))
            XCTAssertTrue(tab.isHittable)
            tab.click()
            let frame = app.windows.descendants(matching: .any)
                .matching(NSPredicate(format: "label == 'Whole frame' OR title == 'Whole frame'")).firstMatch
            XCTAssertTrue(frame.waitForExistence(timeout: 30))
            XCTAssertTrue(frame.isHittable)
            let original = String(describing: try XCTUnwrap(frame.value))
            frame.click()
            XCTAssertNotEqual(String(describing: try XCTUnwrap(frame.value)), original)
            frame.click()
            XCTAssertEqual(String(describing: try XCTUnwrap(frame.value)), original)
        }
        let ready = XCTAttachment(screenshot: app.screenshot())
        ready.name = "Opened Project"
        ready.lifetime = .keepAlways
        add(ready)
        print("Verified installed \(plan) revision \(revision)")
        app.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 45))
    }
}
