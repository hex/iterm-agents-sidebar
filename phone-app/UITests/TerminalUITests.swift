// ABOUTME: Pairs with the test Mac that terminal_e2e.py runs, opens a terminal on its one card's tmux pane, sends a key
// ABOUTME: bar key, a composer line, two lines twice and a photo, holds the view for the host's shots, and leaves;
// ABOUTME: then opens the terminal of a shell's card, which offers no photo.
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
