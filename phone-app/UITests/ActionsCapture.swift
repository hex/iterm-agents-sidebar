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
        ("trayHold", ["CAPTURE_TRAY": "s-ask"], nil),
        ("settings", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsAlerts", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsWaiting", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsFinished", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsLook", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsOnACard", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsOnlyWaiting", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsManyAgents", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsRows", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsExperimental", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("settingsPanel", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("toastSending", ["CAPTURE_TOAST": "sending"], nil),
        ("toastAccepted", ["CAPTURE_TOAST": "accepted"], nil),
        ("toastDraft", ["CAPTURE_TOAST": "draft"], nil),
        ("toastDeclined", ["CAPTURE_TOAST": "declined"], nil),
        ("toastNotSent", ["CAPTURE_TOAST": "notSent"], nil),
        ("toastNoAnswer", ["CAPTURE_TOAST": "noAnswer"], nil),
        ("toastUnexpected", ["CAPTURE_TOAST": "unexpected"], nil),
        ("terminalWaiting", ["CAPTURE_TRAY": "s9"], nil),
    ]
    /// The settings page each state opens from the first page, by its row's identifier: its title, a row it shows, and
    /// what VoiceOver reads on the card it previews.
    private static let pages: [String: (id: String, title: String, shows: String, preview: String?)] = [
        "settingsAlerts": ("alerts", "Alerts", "Volume", nil),
        "settingsWaiting": ("waiting", "When a session waits", "Bring it forward", nil),
        "settingsFinished": ("finished", "When one finishes", "Green wash", nil),
        "settingsLook": ("look", "Look", "Card style", nil),
        "settingsOnACard": ("onACard", "On a card", "Branch", "Add cache eviction"),
        "settingsOnlyWaiting": ("onACard", "On a card", "Branch", "npm run migrate"),
        "settingsManyAgents": ("onACard", "On a card", "Branch", nil),
        "settingsRows": ("rows", "Rows", "Warn above", nil),
        "settingsExperimental": ("experimental", "Experimental", "Link cards", nil),
        "settingsPanel": ("panel", "The panel", "Rebuild the panel", nil),
    ]
    /// The states whose frame keeps only the cards that wait on you, so the preview is one that asks.
    private static let onlyWaiting: Set<String> = ["settingsOnlyWaiting"]
    /// The states whose card runs in a pane of the Mac's tmux, so its tray offers Open terminal: web-shop, waiting.
    private static let paned: Set<String> = ["terminalWaiting"]
    /// The controls this work adds, by identifier.
    private static let controls = ["tray.compose", "tray.more", "tray.answer", "tray.tick", "tray.tile", "tray.hold", "tray.send", "tray.replyBox",
                                   "toast.retry", "toast.stash", "panel.settings", "settings.alerts", "settings.waiting",
                                   "settings.finished", "settings.look", "settings.onACard", "settings.rows",
                                   "settings.experimental", "settings.history", "settings.activity", "settings.panel"]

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
            if Self.paned.contains(state.name) { frame = Self.inPane(frame, "s9") }
            if Self.onlyWaiting.contains(state.name) { frame = Self.waiting(frame) }
            if state.name == "settingsManyAgents" { frame = Self.manyAgents(frame, "s-luna") }
            let frameJSON = String(decoding: try JSONSerialization.data(withJSONObject: frame, options: [.sortedKeys]),
                                   as: UTF8.self)
            var launch = ["CAPTURE_SCREEN": "panel", "CAPTURE_FRAME": frameJSON, "CAPTURE_NOW": Self.now]
            launch.merge(state.launch) { $1 }
            if launch["CAPTURE_SETTINGS"] != nil { launch["CAPTURE_SETTINGS"] = settings }
            let app = XCUIApplication()
            app.launchEnvironment = launch
            if accessible {
                app.launchArguments = ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityL"]
            }
            if Self.pages[state.name]?.preview != nil { app.launchArguments.append("-panelStops") }
            app.launch()
            let name = "\(device)-\(state.name)-\(scheme)\(accessible ? "-ax" : "")"
            XCTAssertTrue(app.wait(for: .runningForeground, timeout: 15), "\(name) did not start")
            try reach(state.name, in: app, named: name)
            for identifier in ["tray.answer", "tray.tick"] {
                let rows = app.buttons.matching(identifier: identifier).allElementsBoundByIndex
                if let row = rows.first(where: { $0.isEnabled && $0.isHittable }) {
                    tapSendsNothing(row, in: name, app: app)
                }
            }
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

    /// The frame with session `id`'s row in pane %0 of the Mac's tmux.
    private static func inPane(_ frame: [String: Any], _ id: String) -> [String: Any] {
        var frame = frame
        // The fixture frame is the daemon's, read from the repository: groups of rows, or the capture stops here.
        var groups = frame["groups"] as! [[String: Any]]
        for g in groups.indices {
            var rows = groups[g]["rows"] as! [[String: Any]]
            for r in rows.indices where rows[r]["session_id"] as? String == id { rows[r]["tmux_pane"] = "%0" }
            groups[g]["rows"] = rows
        }
        frame["groups"] = groups
        return frame
    }

    /// The frame with twenty subagents running on session `id`'s row.
    private static func manyAgents(_ frame: [String: Any], _ id: String) -> [String: Any] {
        var frame = frame
        // The fixture frame is the daemon's, read from the repository: groups of rows, or the capture stops here.
        frame["groups"] = (frame["groups"] as! [[String: Any]]).map { group in
            group.merging(["rows": (group["rows"] as! [[String: Any]]).map { row in
                guard row["session_id"] as? String == id else { return row }
                return row.merging(["subagents": (1...20).map { ["name": "explorer-\($0)", "type": "Explore", "since": 1789479000] }]) { $1 }
            }]) { $1 }
        }
        return frame
    }

    /// The frame with only the rows that wait on you.
    private static func waiting(_ frame: [String: Any]) -> [String: Any] {
        var frame = frame
        // The fixture frame is the daemon's, read from the repository: groups of rows, or the capture stops here.
        frame["groups"] = (frame["groups"] as! [[String: Any]]).map { group in
            group.merging(["rows": (group["rows"] as! [[String: Any]]).filter { $0["state"] as? String == "blocked" }]) { $1 }
        }
        return frame
    }

    /// Checks that VoiceOver reads `words` on the settings' preview card and none of its answers. The automation tree
    /// keeps the hidden answers, so the stops come from the app's probe.
    @MainActor
    private func checkPreview(_ words: String, in app: XCUIApplication, named name: String) throws {
        let any = { (identifier: String) in app.descendants(matching: .any).matching(identifier: identifier).firstMatch }
        let bottom = any("settings.preview").frame.maxY
        let value = try XCTUnwrap(any("test.panelStops").value as? String, "\(name) has no accessibility probe")
        let stops = try JSONDecoder().decode([PanelStop].self, from: Data(value.utf8))
        let head = try XCTUnwrap(stops.firstIndex { $0.label == "Preview" }, "\(name)'s probe missed the preview")
        let read = stops[head...].prefix { $0.frame.minY < bottom }
        XCTAssertTrue(read.contains { $0.label.contains(words) }, "\(name)'s preview does not read \(words): \(read.map(\.label))")
        XCTAssertFalse(read.contains { $0.identifier == "panel.answer" }, "\(name)'s preview offers its answers: \(read.map(\.label))")
    }

    /// Drags the settings list up in short drags near its left edge, where no switch lies under the finger, until `element`'s middle is in the upper 0.7 of the list or the list has reached its end. A drag that
    /// moves the list farther than that band, as on iPad, can carry the element past the list's top; one drag the other
    /// way then brings it back under the top, so on both devices the element's top ends at or below the list's.
    @MainActor
    private func bringUp(_ element: XCUIElement, in list: XCUIElement) {
        var last = CGRect.null
        var drags = 0
        while drags < 40 {
            let frame = element.exists ? element.frame : .null
            if !frame.isNull && (frame.midY < list.frame.minY + list.frame.height * 0.7 || frame == last) { break }
            last = frame
            list.coordinate(withNormalizedOffset: CGVector(dx: 0.15, dy: 0.85))
                .press(forDuration: 0.05, thenDragTo: list.coordinate(withNormalizedOffset: CGVector(dx: 0.15, dy: 0.7)))
            drags += 1
        }
        if element.exists && element.frame.minY < list.frame.minY {
            list.coordinate(withNormalizedOffset: CGVector(dx: 0.15, dy: 0.7))
                .press(forDuration: 0.05, thenDragTo: list.coordinate(withNormalizedOffset: CGVector(dx: 0.15, dy: 0.85)))
        }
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
            XCTAssertTrue(any("tray.compose").waitForExistence(timeout: 10), "\(name) has no Reply")
            any("tray.compose").tap()
            XCTAssertTrue(any("tray.reply").waitForExistence(timeout: 10), "\(name) has no reply field")
        case "trayShell":
            XCTAssertTrue(any("tray.more").waitForExistence(timeout: 10))
            XCTAssertEqual(labels("tray.tile"), ["Show on the Mac"])
            XCTAssertFalse(any("tray.compose").exists, "a shell takes no reply: no agent runs there")
            any("tray.more").tap()
            XCTAssertTrue(app.buttons["Close session…"].waitForExistence(timeout: 10))
        case "trayHold":
            // Keep the original capture name for the confirmation that replaced holding Close.
            XCTAssertTrue(any("tray.more").waitForExistence(timeout: 10))
            any("tray.more").tap()
            XCTAssertTrue(app.buttons["Close session…"].waitForExistence(timeout: 10))
            app.buttons["Close session…"].tap()
            XCTAssertTrue(app.buttons["Close"].waitForExistence(timeout: 10))
        case "settings":
            XCTAssertTrue(app.buttons["settings.alerts"].waitForExistence(timeout: 15), "\(name) has no settings")
            XCTAssertEqual(app.buttons["settings.alerts"].value as? String, "Sounds at 40%, macOS notifications")
            XCTAssertFalse(any("settings.preview").exists, "\(name) pins a card to the first page")
        case let state where Self.pages[state] != nil:
            let page = try XCTUnwrap(Self.pages[state])
            let row = app.buttons["settings.\(page.id)"]
            XCTAssertTrue(row.waitForExistence(timeout: 15), "\(name) has no settings")
            bringUp(row, in: app.scrollViews["settings.list"])
            row.tap()
            XCTAssertTrue(app.navigationBars[page.title].waitForExistence(timeout: 10), "\(name) never opens \(page.title)")
            let shown = app.descendants(matching: .any).matching(NSPredicate(format: "label == %@", page.shows)).firstMatch
            XCTAssertTrue(shown.waitForExistence(timeout: 10), "\(name) shows no \(page.shows)")
            XCTAssertEqual(any("settings.preview").exists, page.id == "onACard", "\(name): the preview is On a card's alone")
            if let words = page.preview { try checkPreview(words, in: app, named: name) }
            if state == "settingsManyAgents" {
                XCTAssertTrue(app.switches["Subagents"].isHittable, "\(name)'s preview leaves its rows no room")
            }
        case "terminalWaiting":
            // The terminal opens over the tray; with no Mac to open on, it says so under the last screen.
            let open = app.buttons.matching(NSPredicate(format: "identifier == %@ AND label == %@", "tray.tile",
                                                        "Open terminal")).firstMatch
            XCTAssertTrue(any("tray.tile").waitForExistence(timeout: 10), "\(name) has no tiles")
            // The terminal control stays in the bar under the answers.
            var swipes = 0
            while !(open.exists && open.isHittable) && swipes < 8 {
                any("tray").swipeUp(velocity: .slow)
                swipes += 1
            }
            XCTAssertTrue(open.isHittable, "\(name) offers no Open terminal")
            open.tap()
            XCTAssertTrue(app.buttons["terminal.done"].waitForExistence(timeout: 10), "\(name) opened no terminal")
            XCTAssertEqual(any("terminal.state").label, "Waiting", "\(name) does not say the card waits")
            XCTAssertTrue(any("terminal.end").waitForExistence(timeout: 10), "\(name) never says why it did not open")
            XCTAssertFalse(app.buttons["terminal.send"].isEnabled, "\(name) sends with no text and no terminal")
        case "toastDraft":
            XCTAssertTrue(any("toast.stash").waitForExistence(timeout: 10))
        case let toast where toast.hasPrefix("toast"):
            XCTAssertTrue(any("toast").waitForExistence(timeout: 10), "\(name) shows no toast")
        default:
            XCTFail("no state \(state)")
        }
    }
}
