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
        if plan != "previous" {
            let talk = button("Talk to Hooke")
            if !talk.waitForExistence(timeout: 8) || !talk.isHittable {
                // Returning users can arrive in their saved workspace.
                let add = button("New project")
                XCTAssertTrue(add.waitForExistence(timeout: 10))
                add.click()
            }
            XCTAssertTrue(button("Start a live feed").waitForExistence(timeout: 20))
            XCTAssertTrue(button("New Project").exists)
            XCTAssertTrue(button("Open Project…").exists)
            XCTAssertFalse(button("Start blank").exists)
            let snapshot = XCTAttachment(screenshot: app.screenshot())
            snapshot.name = "Installed Projects"
            snapshot.lifetime = .keepAlways
            add(snapshot)
            let previous = await get(8870, "api/sessions")["current"] as? String
            button("New Project").click()
            var opened = false
            for _ in 0..<40 {
                if let session = await get(8870, "api/sessions")["current"] as? String, session != previous {
                    opened = true
                    break
                }
                try await Task.sleep(nanoseconds: 500_000_000)
            }
            XCTAssertTrue(opened, "Create a Project in the installed Mac app")
        }
        print("Verified installed \(plan) revision \(revision)")
        app.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 45))
    }
}
