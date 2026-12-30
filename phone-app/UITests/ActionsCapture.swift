// ABOUTME: Photographs the card tray, the settings sheet and each outcome's toast from the fixture frame through the
// ABOUTME: simulator-only capture launch, and checks every control they add takes a tap across 44 pt or more.
import XCTest

final class ActionsCapture: XCTestCase {
    /// The fixture frame's clock: its reports and working spans are measured from here.
    private static let now = "1789480000"
    private static let terminal = ["light": "#fdf6e3", "dark": "#151728"]
    /// A pick-any question on atlas, for the ticks.
    private static let ticks = #"{"question": "Which caches?", "options": ["Redis", "Memcached", "None"], "multi": true, "more": 0}"#
    /// A question with the id that the taskmaster's choice names.
    private static let stores = #"{"question": "Redis or SQLite?", "options": ["Redis (Recommended)", "SQLite"], "multi": false, "more": 0, "id": "toolu_ask"}"#
    /// Each state: its launch, and the question it stands on atlas in place of the fixture's, as JSON.
    private static let states: [(name: String, launch: [String: String], question: String?)] = [
        ("taskmasterList", [:], nil),
        ("taskmasterOff", [:], nil),
        ("taskmasterDeciding", [:], nil),
        ("taskmasterChoosing", [:], stores),
        ("taskmasterChosen", [:], stores),
        ("taskmasterFilter", [:], nil),
        ("taskmasterTray", ["CAPTURE_TRAY": "s-luna"], nil),
        ("taskmasterMenu", ["CAPTURE_TRAY": "s-luna"], nil),
        ("taskmasterPage", ["CAPTURE_SETTINGS": "taskmaster", "CAPTURE_WEEK": week], nil),
        ("taskmasterHow", ["CAPTURE_SETTINGS": "taskmaster", "CAPTURE_WEEK": week], nil),
        ("taskmasterPrompt", ["CAPTURE_SETTINGS": "taskmaster", "CAPTURE_WEEK": week], nil),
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
        ("voiceSwitchOff", ["CAPTURE_SETTINGS": "fixture", "CAPTURE_VOICE_SWITCH": "off"], nil),
        ("voiceSwitchDownloading", ["CAPTURE_SETTINGS": "fixture", "CAPTURE_VOICE_SWITCH": "downloading"], nil),
        ("voiceSwitchOn", ["CAPTURE_SETTINGS": "fixture", "CAPTURE_VOICE_SWITCH": "on"], nil),
        ("voiceSwitchRefused", ["CAPTURE_SETTINGS": "fixture", "CAPTURE_VOICE_SWITCH": "refused"], nil),
        ("voiceSwitchRemoval", ["CAPTURE_SETTINGS": "fixture", "CAPTURE_VOICE_SWITCH": "removal"], nil),
        ("toastSending", ["CAPTURE_TOAST": "sending"], nil),
        ("toastAccepted", ["CAPTURE_TOAST": "accepted"], nil),
        ("toastDraft", ["CAPTURE_TOAST": "draft"], nil),
        ("toastDeclined", ["CAPTURE_TOAST": "declined"], nil),
        ("toastNotSent", ["CAPTURE_TOAST": "notSent"], nil),
        ("toastNoAnswer", ["CAPTURE_TOAST": "noAnswer"], nil),
        ("toastUnexpected", ["CAPTURE_TOAST": "unexpected"], nil),
        ("terminalWaiting", ["CAPTURE_TRAY": "s9"], nil),
        ("restingList", [:], nil),
        ("restingCommands", [:], nil),
        ("restingGate", ["CAPTURE_TRAY": "s9"], nil),
        ("restingMenu", ["CAPTURE_TRAY": "s-cache"], nil),
        ("busyList", [:], nil),
        ("busyEnd", [:], nil),
        ("busyTray", ["CAPTURE_TRAY": "s-luna"], nil),
        ("busyTasks", ["CAPTURE_TRAY": "s-luna"], nil),
        ("busyDisk", ["CAPTURE_TRAY": "s-luna"], nil),
        ("busyMate", [:], nil),
        ("busyLowDisk", [:], nil),
        ("busyMachines", [:], nil),
        ("busyLimits", ["CAPTURE_PICK": "limits"], nil),
        ("busyDetails", ["CAPTURE_TRAY": "s-luna"], nil),
        ("busyDetailsEnd", ["CAPTURE_TRAY": "s-luna"], nil),
        ("busyActivity", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("busyActivityDay", ["CAPTURE_SETTINGS": "fixture"], nil),
        ("busyActivityEnd", ["CAPTURE_SETTINGS": "fixture"], nil),
    ]
    /// The Mac's answer to GET /taskmaster: two sessions' decisions, one of each kind among them.
    private static let week = #"""
        {"days": 7, "unread": 0, "sessions": [
          {"folder": "/work/cache", "pane": "s-luna", "decisions": [
            {"id": "toolu_2", "at": 1789479420, "outcome": "answered", "code": null, "reason": null, "pane": "s-luna", "questions": [
              {"question": "Push feat/eviction so CI runs?", "option": "Push it (Recommended)", "sure": 95, "effect": "owner", "rule": "You may push feature branches.", "reason": "The branch is a feature branch, and its tests passed."}]},
            {"id": "toolu_1", "at": 1789479120, "outcome": "answered", "code": null, "reason": null, "pane": "s-luna", "questions": [
              {"question": "Which entries should leave the cache first?", "option": "The least recently used (Recommended)", "sure": 94, "reason": "You asked for the smallest change, and the store already keeps the time of each read."}]},
            {"id": "toolu_0", "at": 1789477920, "outcome": "left", "code": "owner", "reason": "It deletes data.", "pane": null, "questions": [
              {"question": "Drop the old cache table now?", "option": "Drop it (Recommended)", "sure": 71, "reason": "It deletes data that no backup holds."}]}]},
          {"folder": "/work/atlas", "pane": null, "decisions": [
            {"id": "a2", "at": 1789322640, "outcome": "answered", "code": null, "reason": null, "pane": null, "questions": [
              {"question": "Keep the old endpoint for one release?", "option": "Keep it (Recommended)", "sure": 91, "reason": "Two clients still call it."}]},
            {"id": "a1", "at": 1789320000, "outcome": "typing", "code": null, "reason": null, "pane": null, "questions": [
              {"question": "Which test runner?", "option": "The one the repo uses (Recommended)", "sure": 97, "reason": "It is configured already."}]},
            {"id": "a0", "at": 1789213560, "outcome": "left", "code": "recommendation", "reason": "No option is recommended.", "pane": null, "questions": [
              {"question": "Which name for the public method?"}]}]}]}
        """#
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
                                   "panel.taskmaster", "taskmaster.howItDecides", "taskmaster.extraPrompt",
                                   "extraPrompt.cancel", "extraPrompt.save", "taskmaster.decision", "taskmaster.goBack",
                                   "panel.command", "panel.commands", "closedWindows.dismiss", "closedWindows.restore", "commands.command",
                                   "panel.warning", "panel.teammate", "tray.work",
                                   "settings.finished", "settings.taskmaster", "settings.look", "settings.onACard", "settings.rows",
                                   "settings.experimental", "settings.voice", "settings.voice.openSettings", "settings.history", "settings.activity", "settings.panel"]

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
        let fixtures = here.appendingPathComponent("../Tests/Fixtures")
        let answer = try Data(contentsOf: here.appendingPathComponent("../Tests/Fixtures/panel-answers/settings-read.http"))
        let settings = String(decoding: answer, as: UTF8.self).components(separatedBy: "\r\n\r\n")[1]
        try FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
        var small: [String] = []
        var sizes = ""
        for state in Self.states where only?.contains(state.name) ?? true {
            let fixture = state.name.hasPrefix("resting") ? "daemon-frame-resting.json" : "daemon-frame.json"
            let framed = try Data(contentsOf: fixtures.appendingPathComponent(fixture))
            var frame = try XCTUnwrap(JSONSerialization.jsonObject(with: framed) as? [String: Any])
            frame["terminal_background"] = background
            if let question = state.question {
                let asked = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(question.utf8)) as? [String: Any])
                frame = Self.asking(frame, "s-ask", asked)
            }
            if state.name.hasPrefix("taskmaster") {
                frame = Self.answered(frame, "s-luna", on: state.name != "taskmasterOff",
                                      deciding: state.name == "taskmasterDeciding" ? "s-ask" : nil,
                                      typed: ["taskmasterChoosing": false, "taskmasterChosen": true][state.name])
            }
            if Self.paned.contains(state.name) { frame = Self.inPane(frame, "s9") }
            if Self.onlyWaiting.contains(state.name) { frame = Self.waiting(frame) }
            if state.name.hasPrefix("busy") {
                let more = try Data(contentsOf: here.appendingPathComponent("BusyFrame.json"))
                frame = Self.busy(frame, try XCTUnwrap(JSONSerialization.jsonObject(with: more) as? [String: Any]))
            }
            if state.name == "settingsManyAgents" { frame = Self.manyAgents(frame, "s-luna") }
            let frameJSON = String(decoding: try JSONSerialization.data(withJSONObject: frame, options: [.sortedKeys]),
                                   as: UTF8.self)
            var launch = ["CAPTURE_SCREEN": "panel", "CAPTURE_FRAME": frameJSON, "CAPTURE_NOW": Self.now]
            launch.merge(state.launch) { $1 }
            if state.name.hasPrefix("busy") {
                let answers = try Data(contentsOf: here.appendingPathComponent("BusyAnswers.json"))
                let read = try XCTUnwrap(JSONSerialization.jsonObject(with: answers) as? [String: Any])
                for (name, key) in ["CAPTURE_CONTEXT": "context", "CAPTURE_ACTIVITY": "activity"] {
                    let answer = try JSONSerialization.data(withJSONObject: try XCTUnwrap(read[key]))
                    launch[name] = String(decoding: answer, as: UTF8.self)
                }
            }
            if let kind = launch["CAPTURE_SETTINGS"] {
                var shown = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(settings.utf8)) as? [String: Any])
                if kind == "taskmaster" {
                    shown["taskmaster"] = true
                    shown["taskmaster_prompt"] = "Prefer the smaller change. Leave how things look to me.\n"
                        + "You may push feature branches. Leave main to me."
                }
                launch["CAPTURE_SETTINGS"] = String(decoding: try JSONSerialization.data(withJSONObject: shown), as: UTF8.self)
            }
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

    /// The frame with the taskmaster on or off, waiting ten minutes, the card it decides for, and two questions it answered
    /// on session `id`'s row, which is a Claude Code session here: the taskmaster answers no other. With `typed`, it chose
    /// the first option on atlas, and `typed` says whether its key is in.
    private static func answered(_ frame: [String: Any], _ id: String, on: Bool, deciding: String?, typed: Bool?) -> [String: Any] {
        var frame = frame
        let answers: [[String: Any]] = [
            ["id": "toolu_1", "at": 1789479120,
             "questions": [["question": "Which entries should leave the cache first?",
                            "option": "The least recently used (Recommended)", "sure": 94]],
             "reason": "You asked for the smallest change, and the store already keeps the time of each read."],
            ["id": "toolu_2", "at": 1789479420,
             "questions": [["question": "Push feat/eviction so CI runs?", "option": "Push it (Recommended)", "sure": 95,
                            "rule": "You may push feature branches."]],
             "reason": "The branch is a feature branch, and its tests passed."],
        ]
        // The fixture frame is the daemon's, read from the repository: groups of rows, or the capture stops here.
        frame["groups"] = (frame["groups"] as! [[String: Any]]).map { group in
            group.merging(["rows": (group["rows"] as! [[String: Any]]).map { row in
                guard row["session_id"] as? String == id else { return row }
                return row.merging(["provider": "claude", "model": "Fable 5.1", "taskmaster": ["answers": answers]]) { $1 }
            }]) { $1 }
        }
        let choice = typed.map { ["session": "s-ask", "question": "toolu_ask", "pick": 1, "typed": $0] as [String: Any] }
        frame["taskmaster"] = ["on": on, "wait": 10, "deciding": deciding ?? NSNull(), "choice": choice ?? NSNull()] as [String: Any]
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

    /// The frame with what `more`, BusyFrame.json, lays over it: work under way on its rows, three more rows, and what the
    /// Mac warns of.
    private static func busy(_ frame: [String: Any], _ more: [String: Any]) -> [String: Any] {
        // Both files are read from the repository and have these shapes, or the capture stops here.
        let rows = more["rows"] as! [String: [String: Any]]
        var frame = frame.merging(more["frame"] as! [String: Any]) { $1 }
        for section in ["accounts", "card_settings"] {
            frame[section] = (frame[section] as! [String: Any]).merging(more[section] as! [String: Any]) { $1 }
        }
        var groups = (frame["groups"] as! [[String: Any]]).map { group in
            group.merging(["rows": (group["rows"] as! [[String: Any]]).map { row in
                // A null in the file takes the row's field away.
                row.merging(rows[row["session_id"] as! String] ?? [:]) { $1 }.filter { !($0.value is NSNull) }
            }]) { $1 }
        }
        groups[0]["rows"] = (groups[0]["rows"] as! [[String: Any]]) + (more["more"] as! [[String: Any]])
        frame["groups"] = groups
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
        case "taskmasterList", "taskmasterOff", "taskmasterDeciding":
            XCTAssertTrue(any("panel.taskmaster").waitForExistence(timeout: 10), "\(name) has no hood")
            XCTAssertEqual(any("panel.taskmaster").value as? String,
                           ["taskmasterList": "On", "taskmasterOff": "Off", "taskmasterDeciding": "On, deciding on a question"][state])
        case "taskmasterChoosing", "taskmasterChosen":
            XCTAssertTrue(any("panel.answer").waitForExistence(timeout: 10), "\(name) shows no answers")
            XCTAssertEqual(labels("panel.answer").filter { $0.hasSuffix(", the taskmaster's choice") },
                           ["Redis (Recommended), the taskmaster's choice"])
            guard state == "taskmasterChosen" else { break }
            any("panel.answer").coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
            XCTAssertFalse(any("tray.answer").waitForExistence(timeout: 2), "\(name) opens the tray from an answered row")
        case "taskmasterFilter":
            XCTAssertTrue(any("panel.find.filter").waitForExistence(timeout: 10), "\(name) has no filter")
            any("panel.find.filter").tap()
            XCTAssertTrue(any("panel.find.chip.blocked").waitForExistence(timeout: 10), "\(name) has no Needs you")
            any("panel.find.chip.blocked").tap()
        case "taskmasterTray":
            XCTAssertTrue(any("tray.taskmaster").waitForExistence(timeout: 10), "\(name) shows no answers")
            XCTAssertEqual(labels("taskmaster.goBack"), ["Go back", "Go back"])
        case "taskmasterMenu":
            XCTAssertTrue(any("tray.more").waitForExistence(timeout: 10))
            any("tray.more").tap()
            XCTAssertTrue(app.buttons["Leave its questions to me"].waitForExistence(timeout: 10), "\(name) offers no Leave")
        case "taskmasterPage":
            let line = app.buttons.matching(identifier: "taskmaster.decision").element(boundBy: 0)
            XCTAssertTrue(line.waitForExistence(timeout: 15), "\(name) lists no decisions")
            line.tap()
            XCTAssertTrue(any("taskmaster.goBack").waitForExistence(timeout: 10), "\(name) opens to no Go back")
        case "taskmasterHow":
            XCTAssertTrue(any("taskmaster.howItDecides").waitForExistence(timeout: 15), "\(name) has no How it decides")
            any("taskmaster.howItDecides").tap()
            XCTAssertTrue(app.navigationBars["How it decides"].waitForExistence(timeout: 10), "\(name) never opens it")
        case "taskmasterPrompt":
            XCTAssertTrue(any("taskmaster.extraPrompt").waitForExistence(timeout: 15), "\(name) has no Extra prompt")
            any("taskmaster.extraPrompt").tap()
            XCTAssertTrue(any("extraPrompt.box").waitForExistence(timeout: 10), "\(name) never opens it")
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
            XCTAssertTrue(app.switches["settings.notices"].exists, "\(name) has no switch for this device's notifications")
        case let state where state.hasPrefix("voiceSwitch"):
            let row = app.switches["settings.voice"]
            XCTAssertTrue(app.buttons["settings.alerts"].waitForExistence(timeout: 15), "\(name) has no settings")
            bringUp(row, in: app.scrollViews["settings.list"])
            XCTAssertTrue(row.exists, "\(name) has no switch for the voice")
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
            if state == "settingsWaiting" {
                XCTAssertTrue(app.switches["Bring it forward"].isEnabled, "\(name) holds off a switch that needs no other")
                XCTAssertFalse(app.switches["Go back once it resumes"].isEnabled, "\(name) offers a switch held off by the one above it")
            }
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
            XCTAssertEqual(any("terminal.state").label, "Waiting <1m", "\(name) does not say the card waits")
            XCTAssertTrue(any("terminal.end").waitForExistence(timeout: 10), "\(name) never says why it did not open")
            XCTAssertFalse(app.buttons["terminal.send"].isEnabled, "\(name) sends with no text and no terminal")
        case "restingList", "restingCommands":
            XCTAssertTrue(any("closedWindows.restore").waitForExistence(timeout: 10), "\(name) offers no closed windows")
            XCTAssertTrue(any("panel.commands").waitForExistence(timeout: 10), "\(name) has no list of commands")
            let shown = labels("panel.command")
            XCTAssertEqual(shown, Array(["/test", "/deploy-staging", "/lint"].prefix(shown.count)))
            XCTAssertFalse(shown.isEmpty, "\(name) shows no command")
            guard state == "restingCommands" else { return }
            any("panel.commands").tap()
            XCTAssertTrue(any("commands.command").waitForExistence(timeout: 10), "\(name) lists no commands")
            // A list builds only the rows it shows: at Accessibility L the fourth takes a scroll.
            var listed = Set(labels("commands.command")), swipes = 0
            while listed.count < 4 && swipes < 3 {
                any("commands.command").swipeUp()
                listed.formUnion(labels("commands.command"))
                swipes += 1
            }
            XCTAssertEqual(listed.count, 4)
        case "restingGate":
            XCTAssertTrue(any("tray.answer").waitForExistence(timeout: 10), "\(name) shows no answers")
        case "restingMenu":
            XCTAssertTrue(any("tray.more").waitForExistence(timeout: 10))
            any("tray.more").tap()
            XCTAssertTrue(app.buttons.matching(NSPredicate(format: "label BEGINSWITH '/deploy-staging'")).firstMatch
                .waitForExistence(timeout: 10), "\(name)'s menu lists no project command")
        case "busyList":
            XCTAssertTrue(any("panel.warning").waitForExistence(timeout: 10), "\(name) warns of nothing")
            XCTAssertEqual(labels("panel.warning"), ["12 GB free on this Mac", "mini is not connected", "Log in to old again"])
        case "busyEnd":
            let list = app.scrollViews.firstMatch
            for _ in 0..<4 { list.swipeUp(velocity: .fast) }
        case "busyTray", "busyTasks", "busyDisk":
            XCTAssertTrue(any("tray.work").waitForExistence(timeout: 10), "\(name) shows no work")
            let rows = app.buttons.matching(identifier: "tray.work")
            XCTAssertEqual(rows.allElementsBoundByIndex.map(\.label), ["Tasks, 3 open, 1 started", "Commands, 2 running",
                "Scheduled, next in 8m", "Memory, 6.2 GB · node", "Disk, 12.3 GB in 24 hours", "Details, $4.21 · 3h"])
            guard state != "busyTray" else { return }
            rows.element(boundBy: state == "busyTasks" ? 0 : 4).tap()
            XCTAssertTrue(any("page.close").waitForExistence(timeout: 10), "\(name) opened no page")
        case "busyDetails", "busyDetailsEnd":
            let row = app.buttons.matching(NSPredicate(format: "identifier == 'tray.work' AND label BEGINSWITH 'Details'")).firstMatch
            XCTAssertTrue(row.waitForExistence(timeout: 10), "\(name) has no Details row")
            app.scrollViews.firstMatch.swipeUp(velocity: .slow)
            row.tap()
            XCTAssertTrue(any("details.line").waitForExistence(timeout: 10), "\(name) opened no details")
            app.navigationBars["Details"].swipeUp(velocity: .fast)
            guard state == "busyDetailsEnd" else { return }
            for _ in 0..<3 { app.collectionViews.firstMatch.swipeUp(velocity: .fast) }
            XCTAssertTrue(any("details.commits").exists, "\(name) draws no commits")
        case "busyActivity", "busyActivityDay", "busyActivityEnd":
            let row = any("settings.activity")
            XCTAssertTrue(row.waitForExistence(timeout: 10), "\(name) has no settings")
            bringUp(row, in: app.scrollViews["settings.list"])
            row.tap()
            let days = app.buttons.matching(identifier: "activity.day")
            XCTAssertTrue(days.firstMatch.waitForExistence(timeout: 10), "\(name) shows no days")
            XCTAssertEqual(days.count, 7)
            if state == "busyActivityDay" { days.element(boundBy: 2).tap() }
            if state == "busyActivityEnd" { for _ in 0..<3 { app.collectionViews.firstMatch.swipeUp(velocity: .fast) } }
        case "busyMate":
            XCTAssertTrue(any("panel.teammate").waitForExistence(timeout: 10), "\(name) has no teammate to tap")
            // Clear of the bar at the foot, which takes a tap on what lies under it.
            app.scrollViews.firstMatch.swipeUp(velocity: .slow)
            any("panel.teammate").tap()
            XCTAssertTrue(app.staticTexts["Teammate of atlas"].waitForExistence(timeout: 10), "\(name) opened no teammate's tray")
        case "busyLowDisk", "busyMachines":
            XCTAssertTrue(any("panel.warning").waitForExistence(timeout: 10), "\(name) warns of nothing")
            app.buttons.matching(identifier: "panel.warning").element(boundBy: state == "busyLowDisk" ? 0 : 1).tap()
            XCTAssertTrue(any("page.close").waitForExistence(timeout: 10), "\(name) opened no page")
        case "busyLimits":
            XCTAssertTrue(any("limits.autoSwitch").waitForExistence(timeout: 10), "\(name) has no Auto-switch")
            XCTAssertTrue(any("limits.coming").exists, "\(name) names no coming switch")
        case "toastDraft":
            XCTAssertTrue(any("toast.stash").waitForExistence(timeout: 10))
        case let toast where toast.hasPrefix("toast"):
            XCTAssertTrue(any("toast").waitForExistence(timeout: 10), "\(name) shows no toast")
        default:
            XCTFail("no state \(state)")
        }
    }
}
