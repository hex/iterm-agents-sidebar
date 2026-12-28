// ABOUTME: Types into the test Mac's agent pane, sends a photo and steps to the shell pane and back.
// ABOUTME: The title and camera follow the pane, and Done returns to the tray that opened the terminal.
import Darwin
import XCTest

final class TerminalUITests: XCTestCase {
    @MainActor
    func testTheKeyBarAndTheComposerTypeIntoThePane() async throws {
        continueAfterFailure = false
        let environment = ProcessInfo.processInfo.environment
        let steps = URL(fileURLWithPath: try XCTUnwrap(environment["E2E_STEPS"],
                                                       "Set TEST_RUNNER_E2E_STEPS to the folder the host watches."))
        let app = XCUIApplication()
        app.launch()
        _ = try await pair(app, from: { try await self.step("link", in: steps) })

        try await openTray(of: "term-e2e", in: app)
        let open = app.buttons.matching(NSPredicate(format: "identifier == %@ AND label == %@", "tray.tile",
                                                    "Open terminal")).firstMatch
        try await until("the Open terminal tile", upTo: .seconds(10)) { open.exists && open.isHittable }
        open.tap()
        let shiftTab = app.buttons["terminal.key.shiftTab"]
        try await until("the terminal to open", upTo: .seconds(60)) { shiftTab.exists && shiftTab.isEnabled }
        try await step("attached", in: steps)

        shiftTab.tap()
        try await step("key", in: steps)

        let composer = app.textFields["terminal.composer"]
        composer.tap()
        composer.typeText("hello world")
        app.buttons["terminal.send"].tap()
        // Send empties the composer once the text has gone into the pane.
        try await until("the composer to empty", upTo: .seconds(10)) { (composer.value as? String) != "hello world" }
        let screen = app.descendants(matching: .any).matching(identifier: "terminal.screen").firstMatch
        try await until("the terminal's size", upTo: .seconds(10),
                        showing: { ["the terminal reads \(screen.label) and \(String(describing: screen.value))"] }) {
            screen.exists && ((screen.value as? String)?.contains("columns") ?? false)
        }
        XCTAssertEqual(screen.label, "Terminal")
        let size = try XCTUnwrap(screen.value as? String)
        try Data(size.utf8).write(to: steps.appendingPathComponent("size.txt"))
        try await step("typed", in: steps)

        // Two lines from the composer, once with the pane's bracketed paste on and once with it off; the host
        // switches the pane's mode and reads what the pane got.
        for (mode, sent) in [("paste-on", "pasted"), ("paste-off", "bare")] {
            try await step(mode, in: steps)
            composer.tap()
            composer.typeText("one\ntwo")
            try await until("the composer to hold the two lines", upTo: .seconds(10),
                            showing: { ["the composer holds \(String(describing: composer.value))"] }) {
                (composer.value as? String) == "one\ntwo"
            }
            app.buttons["terminal.send"].tap()
            try await until("the composer to empty", upTo: .seconds(10)) { (composer.value as? String) != "one\ntwo" }
            try await step(sent, in: steps)
        }

        // A photo from the composer's camera: the menu and the library leave the terminal open, and the line above the
        // controls says what the toast beneath says.
        app.buttons["terminal.photoButton"].tap()
        try await chooseHostPhoto(in: app)
        let line = app.staticTexts["terminal.photo"]
        try await until("the photo line to say the Mac typed it", upTo: .seconds(60),
                        showing: { [line.exists ? line.label : "no photo line"] }) {
            line.exists && line.label == "Photo typed, not sent: the Mac could not check the prompt"
        }
        XCTAssertTrue(shiftTab.exists && shiftTab.isEnabled, "choosing a photo closed the terminal")
        try await step("photo", in: steps)

        let next = app.buttons["terminal.key.next"]
        let title = app.staticTexts["terminal.title"]
        next.tap()
        try await until("the shell pane to open", upTo: .seconds(60)) {
            title.exists && title.label == "shell-e2e" && shiftTab.exists && shiftTab.isEnabled
        }
        XCTAssertFalse(app.buttons["terminal.photoButton"].exists)
        composer.tap()
        composer.typeText("to the shell")
        app.buttons["terminal.send"].tap()
        try await until("the shell's composer to empty", upTo: .seconds(10)) {
            composer.exists && (composer.value as? String) != "to the shell" && !app.buttons["terminal.send"].isEnabled
        }
        try await step("typed-next", in: steps)

        // The tray's card goes away while the shell stays open. Only Next loses its destination.
        try await step("agent-gone", in: steps)
        let clock = ContinuousClock()
        let deadline = clock.now + .seconds(5)
        var sawOnlyShell = false
        while true {
            let looked = clock.now
            XCTAssertTrue(title.exists)
            XCTAssertEqual(title.label, "shell-e2e")
            XCTAssertTrue(shiftTab.exists && shiftTab.isEnabled)
            XCTAssertTrue(next.exists)
            if !next.isEnabled {
                sawOnlyShell = true
            } else {
                XCTAssertFalse(sawOnlyShell, "Next came back before the agent did")
            }
            if looked >= deadline { break }
            try await clock.sleep(for: .milliseconds(250))
        }
        XCTAssertTrue(sawOnlyShell, "Next stayed on with only the shell left")
        try await step("agent-back", in: steps)
        try await until("Next to offer the agent again", upTo: .seconds(10)) { next.exists && next.isEnabled }
        next.tap()
        try await until("the agent pane and its camera to return", upTo: .seconds(60)) {
            title.exists && title.label == "term-e2e" && shiftTab.exists && shiftTab.isEnabled
                && app.buttons["terminal.photoButton"].exists
        }

        // The Mac picks a pane beside the agent's: the terminal says why it closed, and Open again brings it back.
        try await step("another-picked", in: steps)
        let end = app.staticTexts["terminal.end"]
        try await until("the terminal to say why it closed", upTo: .seconds(10),
                        showing: { [end.exists ? end.label : "no end"] }) {
            end.exists && end.label == "The terminal closed because another pane was picked. "
                + "Your keys would have gone to that pane."
        }
        XCTAssertFalse(shiftTab.isEnabled, "the key bar still types after the terminal closed")
        try await step("closed", in: steps)
        app.buttons["terminal.openAgain"].tap()
        try await until("the agent pane to open again", upTo: .seconds(60)) {
            !end.exists && title.label == "term-e2e" && shiftTab.exists && shiftTab.isEnabled
        }
        shiftTab.tap()
        try await step("key-again", in: steps)

        app.buttons["terminal.done"].tap()
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        try await until("the tray under the terminal", upTo: .seconds(10)) { tray.exists }
        try await step("left", in: steps)

        // A shell's terminal: the Mac types a photo's path only into an agent's prompt, so it has no camera.
        try await closeTray(in: app)
        try await openTray(of: "shell-e2e", in: app)
        try await until("the shell's Open terminal tile", upTo: .seconds(10)) { open.exists && open.isHittable }
        open.tap()
        try await until("the shell's terminal to open", upTo: .seconds(60)) { shiftTab.exists && shiftTab.isEnabled }
        XCTAssertFalse(app.buttons["terminal.photoButton"].exists, "a shell's terminal offers a photo")
        app.buttons["terminal.done"].tap()
        try await until("the shell's tray under the terminal", upTo: .seconds(10)) { tray.exists }
        try await step("shell", in: steps)
        print("TERMINAL-UI: done")
        fflush(nil)
    }
}
