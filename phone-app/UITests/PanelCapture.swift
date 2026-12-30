// ABOUTME: Photographs every screen of the app from a fixture /live frame, through the simulator-only capture launch:
// ABOUTME: no Mac, no socket, no Face ID. Writes <device>-<screen>-<scheme>.png under CAPTURE_OUT.
import XCTest

final class PanelCapture: XCTestCase {
    /// The fixture frame's clock: every age in it is measured from here.
    private static let now = "1796000000"
    /// The terminal backgrounds the panel follows in each appearance: a warm light one and a navy dark one.
    private static let terminal = ["light": "#fdf6e3", "dark": "#151728"]
    private static let screens: [(name: String, environment: [String: String])] = [
        ("scan", ["CAPTURE_SCREEN": "scan"]),
        ("connecting", ["CAPTURE_SCREEN": "connecting"]),
        ("number", ["CAPTURE_SCREEN": "number", "CAPTURE_NUMBER": "482913"]),
        ("outcome", ["CAPTURE_SCREEN": "outcome", "CAPTURE_DETAIL": "Pairing was denied on the Mac."]),
        ("locked", ["CAPTURE_SCREEN": "locked"]),
        ("unlockAgain", ["CAPTURE_SCREEN": "unlockAgain", "CAPTURE_DETAIL": "Face ID did not match."]),
        ("panel", ["CAPTURE_SCREEN": "panel"]),
        // waiting, ledger and unreadableLead open their tray by a tap on their card, once the card is read on the list.
        ("waiting", ["CAPTURE_SCREEN": "panel"]),
        ("working", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "token-parser"]),
        ("done", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "cinder"]),
        ("idle", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "ember"]),
        ("limits", ["CAPTURE_SCREEN": "panel", "CAPTURE_PICK": "limits"]),
        ("mate", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "auth"]),
        ("stale", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "beacon", "CAPTURE_STATUS": "stale"]),
        ("unreachable", ["CAPTURE_SCREEN": "panel", "CAPTURE_PICK": "limits", "CAPTURE_STATUS": "unreachable"]),
        ("shell", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "zsh-1"]),
        ("unknown", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "relay"]),
        ("exited", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "old-api"]),
        ("long", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "billing-ledger"]),
        ("unreadableLead", ["CAPTURE_SCREEN": "panel"]),
        ("ledger", ["CAPTURE_SCREEN": "panel"]),
        ("unreadablePick", ["CAPTURE_SCREEN": "panel", "CAPTURE_TRAY": "ghost"]),
        ("relocked", ["CAPTURE_SCREEN": "panel", "CAPTURE_STATUS": "relocked"]),
        // The list scrolled to its end, where the resting cards and the shells are.
        ("listEnd", ["CAPTURE_SCREEN": "panel"]),
        // The spoken conversation, over the list of VoiceFrame.json.
        ("voiceButton", ["CAPTURE_SCREEN": "panel"]),
        ("voiceSpeaking", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "speaking"]),
        ("voiceListening", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "listening"]),
        ("voiceConfirm", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "confirm"]),
        ("voiceSent", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "sent"]),
        ("voiceNotSent", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "notSent"]),
        ("voiceUnsure", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "unsure"]),
        ("voiceSkipped", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "skipped"]),
        ("voicePart", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "part"]),
        ("voiceNobody", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "nobody"]),
        ("voiceUnreachable", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "unreachable"]),
        ("voiceNotSetUp", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "notSetUp"]),
        ("voiceBroken", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "broken"]),
        ("voiceLong", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "long"]),
        ("voiceSeveral", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "several"]),
        ("voiceWhich", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "which"]),
        ("voiceScreen", ["CAPTURE_SCREEN": "panel", "CAPTURE_VOICE": "screen"]),
    ]

    @MainActor
    func testCaptureEveryScreen() throws {
        let environment = ProcessInfo.processInfo.environment
        guard let out = environment["CAPTURE_OUT"] else {
            throw XCTSkip("Set TEST_RUNNER_CAPTURE_OUT, TEST_RUNNER_CAPTURE_DEVICE and TEST_RUNNER_CAPTURE_SCHEME.")
        }
        let device = try XCTUnwrap(environment["CAPTURE_DEVICE"], "Set TEST_RUNNER_CAPTURE_DEVICE.")
        let scheme = try XCTUnwrap(environment["CAPTURE_SCHEME"], "Set TEST_RUNNER_CAPTURE_SCHEME to light or dark.")
        let background = try XCTUnwrap(Self.terminal[scheme], "CAPTURE_SCHEME must be light or dark.")
        // Read beside this file: a simulator's test runner sees the Mac's file system.
        let here = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let frameJSON = { (fixture: String) in
            var frame = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: here.appendingPathComponent(fixture)))
                as? [String: Any])
            frame["terminal_background"] = background
            return String(decoding: try JSONSerialization.data(withJSONObject: frame, options: [.sortedKeys]), as: UTF8.self)
        }
        let list = try frameJSON("PanelFixture.json"), waiting = try frameJSON("VoiceFrame.json")
        try FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
        // CAPTURE_ONLY, a comma-separated list of screen names, photographs those alone; empty or unset, every screen.
        let only = environment["CAPTURE_ONLY"].flatMap { $0.isEmpty ? nil : Set($0.split(separator: ",").map(String.init)) }
        for (name, screen) in Self.screens where only?.contains(name) ?? true {
            let app = XCUIApplication()
            app.launchEnvironment = screen.merging(["CAPTURE_FRAME": name.hasPrefix("voice") ? waiting : list,
                                                    "CAPTURE_NOW": Self.now]) { $1 }
            if name == "voiceButton" { app.launchArguments += ["-answer-by-voice", "YES"] }
            if name == "unreadableLead" || name == "ledger" { app.launchArguments.append("-panelStops") }
            app.launch()
            XCTAssertTrue(app.wait(for: .runningForeground, timeout: 15), "\(name) did not start")
            try findsWhatPairingUITestsQueries(on: name, in: app)
            if name == "listEnd" {
                // The cards' own frames read empty to XCUITest, so the list's scroll view is swiped.
                let list = app.scrollViews.firstMatch
                for _ in 0..<4 { list.swipeUp(velocity: .fast) }
            }
            Thread.sleep(forTimeInterval: 1.5)
            let file = URL(fileURLWithPath: out).appendingPathComponent("\(device)-\(name)-\(scheme).png")
            try XCUIScreen.main.screenshot().pngRepresentation.write(to: file)
            let words = try spoken(on: name, in: app)
            if !words.isEmpty {
                try words.write(to: URL(fileURLWithPath: out).appendingPathComponent("\(device)-\(name)-\(scheme).voiceover.txt"),
                                atomically: true, encoding: .utf8)
            }
            app.terminate()
        }
    }

    /// PairingUITests needs a live Mac; the elements it reaches for are checked here on the screens drawn without one.
    @MainActor
    private func findsWhatPairingUITestsQueries(on name: String, in app: XCUIApplication) throws {
        let any = { (identifier: String) in app.descendants(matching: .any).matching(identifier: identifier).firstMatch }
        switch name {
        case "scan":
            XCTAssertTrue(app.textFields["pairing.paste"].waitForExistence(timeout: 10), "scan has no pairing.paste field")
            XCTAssertTrue(app.buttons["pairing.useCode"].exists, "scan has no pairing.useCode button")
        case "number":
            let number = app.staticTexts["pairing.number"]
            XCTAssertTrue(number.waitForExistence(timeout: 10), "number has no pairing.number text")
            XCTAssertEqual(number.label.filter { !$0.isWhitespace }, "482913")
        case "outcome":
            XCTAssertTrue(any("pairing.outcome.scanAgain").waitForExistence(timeout: 10), "outcome has no identifier")
        case "unlockAgain":
            XCTAssertTrue(app.staticTexts["pairing.outcome.unlockAgain"].waitForExistence(timeout: 10),
                          "unlockAgain has no pairing.outcome.unlockAgain text")
            XCTAssertEqual(app.buttons["pairing.unlock"].label, "Try Face ID again")
        case "connecting":
            break
        case "locked":
            XCTAssertTrue(any("pairing.outcome.locked").waitForExistence(timeout: 10), "locked has no identifier")
            XCTAssertEqual(app.buttons["pairing.unlock"].label, "Unlock with Face ID")
        case "panel":
            let paired = any("pairing.outcome.paired")
            XCTAssertTrue(paired.waitForExistence(timeout: 10), "\(name) has no pairing.outcome.paired")
            XCTAssertEqual(paired.label, "Paired")
            // VoiceOver reads Paired alone; the list's identifier carries the count.
            XCTAssertEqual(paired.value as? String, "")
            // The fixture frame has eighteen rows, three of them unreadable, and card settings it cannot read.
            XCTAssertTrue(any("panel.list.rows.15").exists, "the list did not read fifteen rows")
            XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "panel.unreadable").count, 3)
            let sections = app.descendants(matching: .any).matching(identifier: "panel.unreadableSection")
            XCTAssertEqual(sections.allElementsBoundByIndex.map(\.label), ["Card settings, Expected a percentage from 0 "
                + "to 100 at live event field card_settings.context_threshold. Received -1."])
            XCTAssertTrue(any("panel.sessionCard").exists, "\(name) drew no session card")
        case "voiceButton":
            let button = app.buttons["panel.voice"]
            XCTAssertTrue(button.waitForExistence(timeout: 10), "\(name) offers no voice")
            XCTAssertGreaterThanOrEqual(button.frame.height, 44)
        case "limits":
            // A logged-out account says so under its name, and Codex on its reserve says that over the reserve's row.
            XCTAssertTrue(app.staticTexts["log in to old again"].waitForExistence(timeout: 10),
                          "a logged-out account does not say so")
            XCTAssertTrue(app.staticTexts["plan usage used up, on reserve"].exists, "Codex on its reserve does not say so")
        case "unreadableLead":
            let card = cardOnList("vault", in: app)
            XCTAssertTrue(card.label.contains("vault is waiting on you"), card.label)
            XCTAssertTrue(card.label.contains("The phone can't read what it asks."), card.label)
            let readOnce = try onlyCardReads("vault is waiting on you", on: "vault", in: app)
            XCTAssertTrue(readOnce, "vault's line read apart from its card")
            openTray(card, in: app)
        case "relocked":
            // The lock took the refusal with it: the frame read after it is current, with no notice.
            XCTAssertTrue(any("pairing.outcome.paired").waitForExistence(timeout: 10), "relocked drew no list")
            XCTAssertFalse(any("panel.stale").exists, "a refusal outlived the lock")
            XCTAssertFalse(app.staticTexts["A refused frame."].exists, "a refusal's notice outlived the lock")
        case "waiting":
            // The capture draws the list's buttons without a sender.
            let card = cardOnList("beacon", in: app)
            let answers = any("panel.answers.beacon").buttons.matching(identifier: "panel.answer")
            XCTAssertTrue(answers.firstMatch.waitForExistence(timeout: 10), "waiting shows no answers")
            let own = answers.allElementsBoundByIndex
            XCTAssertEqual(own.map(\.label), ["Yes", "No"])
            // A list card's answer does nothing for 0.7 s after its card moved or first drew.
            Thread.sleep(forTimeInterval: 0.8)
            tapSendsNothing(own[0], in: "waiting", app: app)
            openTray(card, in: app)
        case "ledger":
            let card = cardOnList("ledger", in: app)
            XCTAssertTrue(card.label.contains("ledger-docs is waiting on you"), card.label)
            XCTAssertTrue(card.label.contains("The phone can't read what it asks."), card.label)
            let readOnce = try onlyCardReads("ledger-docs is waiting on you", on: "ledger", in: app)
            XCTAssertTrue(readOnce, "a teammate's line read apart from ledger")
            openTray(card, in: app)
        case "unreadablePick":
            let notice = "The Mac lists this session but the phone can't read it. Expected one of working, blocked, "
                + "idle, unknown, exited at live event field groups[0].rows[11].state. Received \"sleeping\"."
            // Past 128 characters an identifier query is refused, so the label is matched by a predicate.
            let said = app.staticTexts.matching(NSPredicate(format: "label == %@", notice)).firstMatch
            XCTAssertTrue(said.waitForExistence(timeout: 10), "a listed, unreadable session reads as ended")
        case "stale":
            XCTAssertTrue(any("panel.stale").waitForExistence(timeout: 10), "a stale detail has no STALE")
        case "unreachable":
            XCTAssertTrue(any("panel.unreachable").waitForExistence(timeout: 10), "an unreachable Mac is not said")
            XCTAssertTrue(any("panel.scanAgain").exists, "an unreachable Mac offers no Scan again")
        default:
            // Limits is pushed over the list on iPhone, so the list's elements are gone; a session's tray is a sheet.
            break
        }
    }

    /// The list's card named `name`, swiped into view: the list builds only the cards near the screen.
    @MainActor
    private func cardOnList(_ name: String, in app: XCUIApplication) -> XCUIElement {
        let card = app.buttons.matching(NSPredicate(format: "identifier == %@ AND label BEGINSWITH %@", "panel.sessionCard",
                                                    name + ", ")).firstMatch
        let list = app.scrollViews.firstMatch
        var swipes = 0
        while !onScreen(card, in: app) && swipes < 8 {
            list.swipeUp(velocity: .slow)
            swipes += 1
        }
        XCTAssertTrue(onScreen(card, in: app), "\(name)'s card never came into view")
        return card
    }

    /// Taps `card` and waits for its tray, as a thumb opens it.
    @MainActor
    private func openTray(_ card: XCUIElement, in app: XCUIApplication) {
        card.tap()
        XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "tray").firstMatch.waitForExistence(timeout: 10),
                      "\(card.label) opened no tray")
    }

    /// Automation labels saved alongside a capture: each card's and the limit card's label on the list, and every labelled
    /// element of a detail; empty for the pairing screens.
    @MainActor
    private func spoken(on name: String, in app: XCUIApplication) throws -> String {
        let elements: [XCUIElement]
        switch name {
        case "panel":
            elements = app.buttons.matching(identifier: "panel.sessionCard").allElementsBoundByIndex
                + app.descendants(matching: .any).matching(identifier: "panel.limits").allElementsBoundByIndex
        case "working", "mate", "limits":
            elements = app.descendants(matching: .any).allElementsBoundByIndex
        default:
            return ""
        }
        return elements.map(\.label).filter { !$0.isEmpty }.map { $0 + "\n" }.joined()
    }
}
