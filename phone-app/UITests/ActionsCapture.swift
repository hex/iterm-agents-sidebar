// ABOUTME: Photographs the card tray, the settings sheet and each outcome's toast from the fixture frame through the
// ABOUTME: simulator-only capture launch, and checks every control they add takes a tap across 44 pt or more.
import XCTest

final class ActionsCapture: XCTestCase {
    /// The fixture frame's clock: its reports and working spans are measured from here.
    private static let now = "1789480000"
    private static let terminal = ["light": "#fdf6e3", "dark": "#151728"]
    /// A pick-any question on atlas, for the ticks.
    private static let ticks = #"{"question": "Which caches?", "options": ["Redis", "Memcached", "None"], "multi": true, "more": 0}"#
    /// Each state: its launch, and the question it stands on atlas in place of the fixture's, as JSON.
    private static let states: [(name: String, launch: [String: String], question: String?)] = [
        ("trayGate", ["CAPTURE_TRAY": "s9"], nil),
        ("trayChoice", ["CAPTURE_TRAY": "s-ask"], nil),
        ("trayTicks", ["CAPTURE_TRAY": "s-ask"], ticks),
        ("trayReply", ["CAPTURE_TRAY": "s-luna"], nil),
        ("trayShell", ["CAPTURE_TRAY": "s-zsh"], nil),
        ("trayHold", ["CAPTURE_TRAY": "s-ask", "CAPTURE_HOLD": "Close"], nil),
        ("settings", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsFinishes", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsRows", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("toastSending", ["CAPTURE_TOAST": "sending"], nil),
        ("toastAccepted", ["CAPTURE_TOAST": "accepted"], nil),
        ("toastDeclined", ["CAPTURE_TOAST": "declined"], nil),
        ("toastNotSent", ["CAPTURE_TOAST": "notSent"], nil),
        ("toastNoAnswer", ["CAPTURE_TOAST": "noAnswer"], nil),
        ("toastUnexpected", ["CAPTURE_TOAST": "unexpected"], nil),
    ]
    /// The controls this work adds, by identifier.
    private static let controls = ["tray.answer", "tray.tick", "tray.tile", "tray.hold", "tray.send", "tray.replyBox",
                                   "toast.retry", "panel.settings"]

    @MainActor
    func testCaptureActions() throws {
        let environment = ProcessInfo.processInfo.environment
        guard let out = environment["CAPTURE_OUT"] else {
            throw XCTSkip("Set TEST_RUNNER_CAPTURE_OUT, TEST_RUNNER_CAPTURE_DEVICE and TEST_RUNNER_CAPTURE_SCHEME.")
        }
        let device = try XCTUnwrap(environment["CAPTURE_DEVICE"], "Set TEST_RUNNER_CAPTURE_DEVICE.")
        let scheme = try XCTUnwrap(environment["CAPTURE_SCHEME"], "Set TEST_RUNNER_CAPTURE_SCHEME to light or dark.")
        let background = try XCTUnwrap(Self.terminal[scheme], "CAPTURE_SCHEME must be light or dark.")
        let accessible = environment["CAPTURE_AX"] == "1"
        let only = environment["CAPTURE_ONLY"].flatMap { $0.isEmpty ? nil : Set($0.split(separator: ",").map(String.init)) }
        let here = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let fixture = here.appendingPathComponent("../Tests/Fixtures/daemon-frame.json")
        let answer = try Data(contentsOf: here.appendingPathComponent("../Tests/Fixtures/panel-answers/settings-read.http"))
        let settings = String(decoding: answer, as: UTF8.self).components(separatedBy: "\r\n\r\n")[1]
        try FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
        var small: [String] = []
        var sizes = ""
        for state in Self.states where only?.contains(state.name) ?? true {
            var frame = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: fixture)) as? [String: Any])
            frame["terminal_background"] = background
            if let question = state.question {
                let asked = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(question.utf8)) as? [String: Any])
                frame = Self.asking(frame, "s-ask", asked)
            }
            let frameJSON = String(decoding: try JSONSerialization.data(withJSONObject: frame, options: [.sortedKeys]),
                                   as: UTF8.self)
            var launch = ["CAPTURE_SCREEN": "panel", "CAPTURE_FRAME": frameJSON, "CAPTURE_NOW": Self.now]
            launch.merge(state.launch) { $1 }
            // On iPad the tray sits in the detail pane under the picked card; on iPhone a card's tap opens it as a sheet.
            if device == "ipad", let session = launch.removeValue(forKey: "CAPTURE_TRAY") { launch["CAPTURE_PICK"] = session }
            if launch["CAPTURE_SETTINGS"] != nil { launch["CAPTURE_SETTINGS"] = settings }
            let app = XCUIApplication()
            app.launchEnvironment = launch
            if accessible {
                app.launchArguments = ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityL"]
            }
            app.launch()
            let name = "\(device)-\(state.name)-\(scheme)\(accessible ? "-ax" : "")"
            XCTAssertTrue(app.wait(for: .runningForeground, timeout: 15), "\(name) did not start")
            try reach(state.name, in: app, named: name)
            Thread.sleep(forTimeInterval: 1.5)
            try XCUIScreen.main.screenshot().pngRepresentation
                .write(to: URL(fileURLWithPath: out).appendingPathComponent(name + ".png"))
            for identifier in Self.controls {
                for control in app.descendants(matching: .any).matching(identifier: identifier).allElementsBoundByIndex
                    where control.exists && control.isHittable {
                    let box = control.frame
                    sizes += "\(name)\t\(identifier)\t\(Int(box.width))x\(Int(box.height))\n"
                    if box.width < 44 || box.height < 44 {
                        small.append("\(name) \(identifier) \"\(control.label)\" is \(box.width)x\(box.height)")
                    }
                }
            }
            app.terminate()
        }
        try sizes.write(to: URL(fileURLWithPath: out)
            .appendingPathComponent("\(device)-\(scheme)\(accessible ? "-ax" : "")-targets.tsv"), atomically: true, encoding: .utf8)
        XCTAssertTrue(small.isEmpty, "Tap targets under 44 pt:\n" + small.joined(separator: "\n"))
    }

    /// The frame with `question` standing on session `id`'s row.
    private static func asking(_ frame: [String: Any], _ id: String, _ question: [String: Any]) -> [String: Any] {
        var frame = frame
        // The fixture frame is the daemon's, read from the repository: groups of rows, or the capture stops here.
        var groups = frame["groups"] as! [[String: Any]]
        for g in groups.indices {
            var rows = groups[g]["rows"] as! [[String: Any]]
            for r in rows.indices where rows[r]["session_id"] as? String == id { rows[r]["question"] = question }
            groups[g]["rows"] = rows
        }
        frame["groups"] = groups
        return frame
    }

    /// Waits for what the state draws, and scrolls a settings state to its section.
    @MainActor
    private func reach(_ state: String, in app: XCUIApplication, named name: String) throws {
        let any = { (identifier: String) in app.descendants(matching: .any).matching(identifier: identifier).firstMatch }
        let labels = { (identifier: String) in
            app.descendants(matching: .any).matching(identifier: identifier).allElementsBoundByIndex.map(\.label)
        }
        switch state {
        case "trayGate":
            XCTAssertTrue(any("tray.answer").waitForExistence(timeout: 10), "\(name) shows no answers")
            XCTAssertEqual(labels("tray.answer"), ["Yes", "No"])
        case "trayChoice":
            XCTAssertTrue(any("tray.answer").waitForExistence(timeout: 10), "\(name) shows no answers")
            XCTAssertEqual(labels("tray.answer"), ["Redis", "SQLite"])
        case "trayTicks":
            XCTAssertTrue(any("tray.tick").waitForExistence(timeout: 10), "\(name) shows no ticks")
            XCTAssertEqual(labels("tray.answer"), ["Submit"])
        case "trayReply":
            XCTAssertTrue(any("tray.reply").waitForExistence(timeout: 10), "\(name) has no reply field")
        case "trayShell":
            XCTAssertTrue(any("tray.tile").waitForExistence(timeout: 10), "\(name) has no tiles")
            let titles = app.descendants(matching: .any).matching(NSPredicate(format: "identifier IN %@", ["tray.tile", "tray.hold"]))
                .allElementsBoundByIndex.map(\.label)
            XCTAssertEqual(titles, ["Show on the Mac", "Close"], "a shell offers its pane and Close alone")
            XCTAssertFalse(any("tray.reply").exists, "a shell takes no reply: no agent runs there")
        case "trayHold":
            // The held tile is the last; a lazy grid makes it only once it nears the screen, and one cut by the screen's
            // foot still reads as hittable, so the tray scrolls until it is whole.
            let held = app.descendants(matching: .any)
                .matching(NSPredicate(format: "identifier == %@ AND label == %@", "tray.hold", "Close")).firstMatch
            let foot = app.windows.firstMatch.frame.maxY - 34
            func whole() -> Bool { held.exists && held.isHittable && held.frame.maxY <= foot }
            XCTAssertTrue(any("tray.tile").waitForExistence(timeout: 10), "\(name) has no tiles")
            // On iPad the tray is the detail pane, whole on screen; on iPhone it is a sheet that scrolls.
            var swipes = 0
            while !whole() && any("tray").exists && swipes < 8 {
                any("tray").swipeUp(velocity: .slow)
                swipes += 1
            }
            XCTAssertTrue(whole(), "\(name) never shows its held tile whole")
        case "settings":
            XCTAssertTrue(app.switches["Play sounds"].waitForExistence(timeout: 15), "\(name) has no settings")
        case "settingsFinishes", "settingsRows":
            let head = state == "settingsFinishes" ? "WHEN ONE FINISHES" : "ROWS"
            XCTAssertTrue(app.switches["Play sounds"].waitForExistence(timeout: 15), "\(name) has no settings")
            let list = app.collectionViews.firstMatch
            let heading = app.staticTexts.matching(NSPredicate(format: "label ==[c] %@", head)).firstMatch
            // Short drags: the list shows little under the pinned preview on iPad, and a whole swipe carries the heading
            // past it between two looks.
            var drags = 0
            while !(heading.exists && heading.isHittable) && drags < 30 {
                list.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.85))
                    .press(forDuration: 0.05, thenDragTo: list.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.7)))
                drags += 1
            }
            XCTAssertTrue(heading.isHittable, "\(name) never shows its heading in view")
            // The heading stays clear of the navigation bar and the pinned preview.
            let preview = any("settings.preview")
            if preview.exists { XCTAssertGreaterThanOrEqual(heading.frame.minY, preview.frame.maxY, "\(name) heading under the preview") }
        case let toast where toast.hasPrefix("toast"):
            XCTAssertTrue(any("toast").waitForExistence(timeout: 10), "\(name) shows no toast")
        default:
            XCTFail("no state \(state)")
        }
    }
}
