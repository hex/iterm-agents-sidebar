// ABOUTME: Presses Esc, Ctrl-C, Tab, Shift-Tab, Enter and the arrows on a hardware keyboard into each engine.
// ABOUTME: Each engine's sent bytes must be the ones xterm's ctlseqs documents, in both cursor-key modes.
import XCTest

final class HardwareKeyTests: XCTestCase {
    private struct Press {
        let name: String
        let key: String
        let modifiers: XCUIElement.KeyModifierFlags
        let normal: String
        let application: String
    }

    // XTerm Control Sequences: PC-style function keys; cursor keys are CSI x with DECCKM reset, SS3 x with it set.
    private let presses = [
        Press(name: "Esc", key: XCUIKeyboardKey.escape.rawValue, modifiers: [], normal: "1b", application: "1b"),
        Press(name: "Ctrl-C", key: "c", modifiers: .control, normal: "03", application: "03"),
        Press(name: "Tab", key: XCUIKeyboardKey.tab.rawValue, modifiers: [], normal: "09", application: "09"),
        Press(name: "Shift-Tab", key: XCUIKeyboardKey.tab.rawValue, modifiers: .shift, normal: "1b 5b 5a", application: "1b 5b 5a"),
        Press(name: "Enter", key: XCUIKeyboardKey.return.rawValue, modifiers: [], normal: "0d", application: "0d"),
        Press(name: "Up", key: XCUIKeyboardKey.upArrow.rawValue, modifiers: [], normal: "1b 5b 41", application: "1b 4f 41"),
        Press(name: "Down", key: XCUIKeyboardKey.downArrow.rawValue, modifiers: [], normal: "1b 5b 42", application: "1b 4f 42"),
        Press(name: "Right", key: XCUIKeyboardKey.rightArrow.rawValue, modifiers: [], normal: "1b 5b 43", application: "1b 4f 43"),
        Press(name: "Left", key: XCUIKeyboardKey.leftArrow.rawValue, modifiers: [], normal: "1b 5b 44", application: "1b 4f 44"),
    ]

    func testGhosttyFresh() { check(engine: "ghostty", preamble: false) }
    func testGhosttyAfterAttach() { check(engine: "ghostty", preamble: true) }
    func testSwiftTermFresh() { check(engine: "swiftterm", preamble: false) }
    func testSwiftTermAfterAttach() { check(engine: "swiftterm", preamble: true) }

    /// With the preamble, the engine has parsed tmux's attach (which sets DECCKM), so arrows are application keys.
    private func check(engine: String, preamble: Bool) {
        let app = XCUIApplication()
        app.launchArguments = ["-keys", engine] + (preamble ? ["-preamble"] : [])
        app.launch()
        let status = app.staticTexts["status"]
        XCTAssertTrue(status.waitForExistence(timeout: 30))
        XCTAssertTrue(wait(for: status, labelStartsWith: "keys \(engine)") , "status read \(status.label)")
        let sent = app.staticTexts["sent"]
        for press in presses {
            app.buttons["clear"].tap()
            XCTAssertTrue(wait(for: sent, labelEquals: "-"))
            app.typeKey(press.key, modifierFlags: press.modifiers)
            let expected = preamble ? press.application : press.normal
            let arrived = wait(for: sent, labelEquals: expected)
            XCTAssertTrue(arrived, "\(engine) \(press.name): sent \(sent.label), xterm sends \(expected); "
                          + "HID usages the engine left unhandled: \(app.staticTexts["unhandled"].label)")
            add(XCTAttachment(string: "\(engine) preamble=\(preamble) \(press.name): \(sent.label)"))
        }
    }

    private func wait(for element: XCUIElement, labelEquals label: String) -> Bool {
        let predicate = NSPredicate(format: "label == %@", label)
        return XCTWaiter.wait(for: [expectation(for: predicate, evaluatedWith: element)], timeout: 3) == .completed
    }

    private func wait(for element: XCUIElement, labelStartsWith prefix: String) -> Bool {
        let predicate = NSPredicate(format: "label BEGINSWITH %@", prefix)
        return XCTWaiter.wait(for: [expectation(for: predicate, evaluatedWith: element)], timeout: 30) == .completed
    }
}
