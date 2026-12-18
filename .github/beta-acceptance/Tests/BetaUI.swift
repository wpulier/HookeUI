import XCTest
import AppKit

// Only run on a disposable CI Mac with the public Beta installed by the matching workflow.
@MainActor
final class BetaUI: XCTestCase {
    let installed = URL(fileURLWithPath: "/Applications/HookeUI Beta.app")
    let current = "680f3a172387a3dcc73fa84c2577edcacc984c5d"
    let prior = "8e65f630df8716e0bf75362e7c360df4c20fe5eb"
    let base = "http://127.0.0.1:8870"
    var savedName: String?
    var log: String {
        // XCUITest can have its own home. Read just the launcher milestones exported by the VM.
        let url = URL(fileURLWithPath: "/Users/Shared/hooke-0111-isolated-ci")
        return (try? Data(contentsOf: url)).map { String(decoding:$0,as:UTF8.self) } ?? ""
    }
    func revision() -> String? {
        guard let data = try? Data(contentsOf: installed.appendingPathComponent("Contents/Resources/app/packaged.json")),
              let info = try? JSONSerialization.jsonObject(with: data) as? [String:Any] else { return nil }
        return (info["identity"] as? [String:Any])?["revision"] as? String
    }
    func get(_ path: String) async -> [String:Any] {
        let req = URLRequest(url: URL(string: base + path)!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 4)
        do {
            let (data, response) = try await URLSession.shared.data(for: req)
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { return [:] }
            return try JSONSerialization.jsonObject(with: data) as? [String:Any] ?? [:]
        } catch { return [:] }
    }
    func sleepBriefly() async throws { try await Task.sleep(nanoseconds: 2_000_000_000) }
    func waitForStudio(_ expected: String, seconds: Int) async throws {
        let deadline = Date().addingTimeInterval(Double(seconds))
        var attempts = 0
        while Date() < deadline {
            if revision() == expected, await get("/build.json")["revision"] as? String == expected,
               await get("/api/health")["service"] as? String == "microscope-mind-orchestrator",
               let startup = log.components(separatedBy: "starting HookeUI Beta ").last,
               startup.hasPrefix(expected == current ? "0.11.1-" : "0.11.0-"),
               startup.contains("studio ready at"), startup.contains("studio page: visible") {
                print("Visible Studio and matching build", expected)
                return
            }
            attempts += 1
            if attempts % 10 == 0 {
                let build = await get("/build.json")
                let service = await get("/api/health")
                print("Checkpoint disk",revision() == expected,"build",build["revision"] as? String == expected,"service",service["service"] as? String ?? "absent","log size",log.utf8.count,"visible",log.contains("studio page: visible"))
            }
            if log.components(separatedBy:"starting HookeUI Beta ").last?.contains("] failed: ") == true {
                XCTFail("Setup failed in installed app")
                return
            }
            try await sleepBriefly()
        }
        XCTFail("The installed workspace did not become visible and healthy")
    }
    func checkSaved(_ id: String) async {
        let rows = await get("/api/sessions")["sessions"] as? [[String:Any]] ?? []
        XCTAssertTrue(rows.contains { ($0["id"] as? String) == id && ($0["name"] as? String) == savedName })
    }
    func firstButton(_ app: XCUIApplication, _ titles: [String]) -> XCUIElement {
        app.buttons.matching(NSPredicate(format:"title IN %@ OR label IN %@", titles, titles)).firstMatch
    }
    func press(_ app: XCUIApplication, _ titles: [String], timeout: Double) {
        let button = firstButton(app, titles)
        if button.waitForExistence(timeout:timeout) {
            let title = button.title
            print("Press", title, "enabled", button.isEnabled, "hittable",button.isHittable)
            if title.hasPrefix("Install ") || title == "Restart Now" {
                app.typeKey(.return, modifierFlags:[])
            } else {
                button.click()
            }
        } else {
            print("Available buttons",app.buttons.allElementsBoundByIndex.prefix(18).map { $0.title })
            XCTFail("Expected \(titles)")
        }
    }

    func testPublicBeta() async throws {
        continueAfterFailure = true
        let fm = FileManager.default
        let home = fm.homeDirectoryForCurrentUser
        guard fm.fileExists(atPath: "/Users/Shared/hooke-0111-isolated-ci"),
              !fm.fileExists(atPath: home.appendingPathComponent("Library/Application Support/HookeUI Beta").path),
              !fm.fileExists(atPath: home.appendingPathComponent("MicroscopeMind-Beta").path)
        else { XCTFail("Fresh CI machine required"); return }
        let source = try XCTUnwrap(revision())
        XCTAssertTrue([current,prior].contains(source))
        let app = XCUIApplication(url: installed)
        app.launch()
        press(app, ["Download and Open"], timeout:60)
        try await waitForStudio(source, seconds:360)
        app.activate()
        for _ in 0..<12 {
            if log.contains("studio page: visible focus=true") { break }
            try await sleepBriefly()
        }
        let active = await get("/api/sessions")
        let initial = try XCTUnwrap(active["current"] as? String)
        let blank = firstButton(app,["Start blank"])
        for _ in 0..<3 {
            guard await get("/api/sessions")["current"] as? String == initial else { break }
            let later = app.windows.buttons["Remind Me Later"].firstMatch
            if later.exists && later.isHittable {
                later.click()
                try await sleepBriefly()
            }
            if blank.waitForExistence(timeout:4) && blank.isHittable {
                press(app,["Start blank"],timeout:8)
            }
            for _ in 0..<6 {
                try await sleepBriefly()
                let currentID = await get("/api/sessions")["current"] as? String
                if currentID != nil && currentID != initial { break }
            }
        }
        let listing = await get("/api/sessions")
        let id = try XCTUnwrap(listing["current"] as? String)
        guard id != initial else {
            print("Available buttons",app.windows.buttons.allElementsBoundByIndex.prefix(12).map { $0.title })
            XCTFail("The launcher did not open a new Project")
            return
        }
        let rows = try XCTUnwrap(listing["sessions"] as? [[String:Any]])
        let saved = try XCTUnwrap(rows.first { $0["id"] as? String == id })
        savedName = saved["name"] as? String
        await checkSaved(id)
        print("Checkpoint saved Project verified")
        try await sleepBriefly()
        try await sleepBriefly()
        if source == prior {
            app.activate()
            let install = ["Install Update", "Install Update…"]
            let offered = app.windows.buttons["Install Update"].firstMatch
            if !offered.waitForExistence(timeout:4) || !offered.isHittable {
                app.menuBars.menuBarItems["HookeUI Beta"].click()
                app.menuItems["Check for Updates…"].click()
            }
            press(app,install,timeout:90)
            press(app,["Install and Relaunch","Install & Relaunch","Install and Restart"],timeout:180)
            try await sleepBriefly()
            try await sleepBriefly()
            print("Sheet",app.sheets.staticTexts.allElementsBoundByIndex.prefix(6).map { $0.value as? String ?? $0.label })
            let restart = firstButton(app,["Restart Now","Stop and Restart"])
            if !restart.waitForExistence(timeout:18) {
                print("Available buttons",app.buttons.allElementsBoundByIndex.prefix(15).map { $0.title })
                XCTFail("Restart signal missing or blocked")
                return
            }
            press(app,["Restart Now","Stop and Restart"],timeout:10)
            try await waitForStudio(current,seconds:160)
            XCTAssertTrue(log.contains("installing update 0.11.1 after user approval"))
            let running = XCUIApplication(url:installed)
            XCTAssertTrue(running.wait(for:.runningForeground,timeout:35))
            // The Mac also exposes a Touch Bar copy of OK. Confirm the post-update sheet itself.
            let ok = running.windows["HookeUI Beta"].sheets.buttons["OK"].firstMatch
            XCTAssertTrue(ok.waitForExistence(timeout:12))
            running.activate()
            print("Sheet", running.sheets.staticTexts.allElementsBoundByIndex.prefix(1).map { $0.value as? String ?? $0.label })
            for _ in 0..<8 {
                if !ok.exists { break }
                if ok.isHittable {
                    print("Press post-update sheet OK")
                    ok.click()
                }
                try await sleepBriefly()
            }
            XCTAssertFalse(ok.exists, "The post-update sheet remained open")
        } else {
            let before = log.components(separatedBy: "studio ready at").count
            print("Checkpoint closing test instance through XCUITest")
            app.terminate()
            XCTAssertTrue(app.wait(for: .notRunning, timeout:60))
            app.launch()
            for _ in 0..<90 {
                if log.components(separatedBy: "studio ready at").count > before { break }
                try await sleepBriefly()
            }
            XCTAssertGreaterThan(log.components(separatedBy: "studio ready at").count, before)
            try await waitForStudio(current,seconds:240)
        }
        await checkSaved(id)
        print("Verified retained Project and new Studio",current)
    }
}
