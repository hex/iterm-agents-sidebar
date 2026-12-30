// ABOUTME: Pairs with the test Mac that voice_e2e.py runs, turns on Answer by voice, and answers what waits by typing each
// ABOUTME: answer where the microphone would hear it; it writes down what the phone shows and says, and the host compares.
import XCTest

final class VoiceUITests: XCTestCase {
    /// What the conversation shows, and every line it has said, once it listens.
    private struct Reading: Encodable {
        let session: String
        let question: String
        let command: String?
        let choices: [String]
        let said: [String]
    }

    /// One object throughout: it carries the launch argument.
    @MainActor private lazy var app = XCUIApplication()
    private var steps = URL(fileURLWithPath: "/")
    /// The lines said when the phone last listened.
    private var lines = 0

    @MainActor
    func testWaitingAgentsAreAnsweredByVoice() async throws {
        continueAfterFailure = false
        steps = URL(fileURLWithPath: try XCTUnwrap(ProcessInfo.processInfo.environment["E2E_STEPS"],
                                                   "Set TEST_RUNNER_E2E_STEPS to the folder the host watches."))
        app.launchArguments = ["-typedVoice"]
        app.launch()
        _ = try await pair(app, from: { try await self.step("link", in: self.steps) })
        try await turnVoiceOn()
        try await step("switched-on", in: steps)
        XCTAssertFalse(app.buttons["panel.voice"].exists, "the list offers the voice while nobody waits")

        // A question by its option's words, then a permission.
        try await step("ask-both", in: steps)
        try await openConversation()
        try await read("question")
        try await say(try words(ofChoice: 1))
        try await listens(for: "a yes to the question")
        try await say("yes")
        try await read("command")
        try await say("go ahead")
        try await listens(for: "a yes to the command")
        try await say("yes")
        try await closes()
        try await step("answered-both", in: steps)

        // A no takes nothing along: the question comes again, and taps answer it.
        try await step("ask-again", in: steps)
        try await openConversation()
        try await listens(for: "an answer")
        try await say(try words(ofChoice: 0))
        try await listens(for: "the no")
        try await say("no")
        try await read("again")
        try await tap(app.buttons.matching(identifier: "voice.choice").element(boundBy: 2))
        try await listens(for: "a yes to the tapped choice")
        // Yes takes no tap in its first 0.7 s.
        try await Task.sleep(for: .seconds(1))
        try await tap(app.buttons["voice.yes"])
        try await closes()
        try await step("answered-again", in: steps)

        // The question is answered at the Mac before the yes. What waits next holds the screen while the refusal is read.
        try await step("ask-late", in: steps)
        try await openConversation()
        try await listens(for: "an answer")
        try await say(try words(ofChoice: 0))
        try await listens(for: "a yes that comes late")
        try await step("answer-elsewhere", in: steps)
        try await say("yes")
        try await read("late")
        try await say("decline")
        try await listens(for: "a yes to the refusal")
        try await say("yes")
        try await closes()
        try await step("answered-late", in: steps)

        // The Mac goes out of reach with the conversation open. That screen stays until Try again.
        try await step("ask-reach", in: steps)
        try await openConversation()
        try await listens(for: "an answer")
        try await step("panel-off", in: steps)
        try await say("skip")
        let title = app.staticTexts["voice.title"]
        try await until("the Mac to be out of reach", upTo: .seconds(60), showing: { self.said }) { title.exists }
        try await Task.sleep(for: .seconds(4))
        XCTAssertEqual(title.label, "I can’t reach your Mac")
        try await step("panel-on", in: steps)
        lines = 0
        try await tap(app.buttons["voice.tryAgain"])
        try await read("reached")
        try await say("stop")
        try await closes()
        try await step("left", in: steps)
        print("VOICE-UI: done")
    }

    /// Turns the switch on in Settings and waits until the Mac has taken the registration.
    @MainActor
    private func turnVoiceOn() async throws {
        let settings = app.buttons["panel.settings"]
        try await until("the panel", upTo: .seconds(30)) { settings.exists && settings.isHittable }
        settings.tap()
        let list = app.scrollViews["settings.list"]
        try await until("the settings sheet", upTo: .seconds(20)) { list.exists }
        let voice = app.switches["settings.voice"].firstMatch
        scroll(list, until: voice, in: app)
        XCTAssertEqual(voice.value as? String, "0")
        voice.tap()
        let refusal = app.staticTexts["settings.voice.refusal"]
        try await until("the switch to read on", upTo: .seconds(60), showing: { refusal.exists ? [refusal.label] : [] }) {
            voice.value as? String == "1" && voice.isEnabled && !refusal.exists
        }
        app.buttons["settings.done"].tap()
        try await until("the settings to close", upTo: .seconds(10)) { !list.exists }
    }

    @MainActor
    private func openConversation() async throws {
        lines = 0
        try await tap(app.buttons["panel.voice"])
    }

    @MainActor
    private func closes() async throws {
        let close = app.buttons["voice.close"]
        try await until("the conversation to close", upTo: .seconds(30), showing: { self.said }) { !close.exists }
    }

    // MARK: The conversation

    /// One look: an element can go between a query's answer and its label.
    @MainActor
    private func label(_ identifier: String) -> String? {
        (try? app.staticTexts[identifier].firstMatch.snapshot())?.label
    }

    @MainActor
    private var said: [String] {
        label("voice.said").map { $0.isEmpty ? [] : $0.components(separatedBy: "\n") } ?? []
    }

    /// Waits until the phone has said something more and listens.
    @MainActor
    private func listens(for what: String) async throws {
        try await until("the phone to listen for \(what)", upTo: .seconds(60), showing: { self.said }) {
            said.count > lines && label("voice.turn") == "Listening"
        }
        lines = said.count
    }

    /// Hands the host what the conversation shows and has said as read-<name>, once it listens.
    @MainActor
    private func read(_ name: String) async throws {
        try await listens(for: "an answer to \(name)")
        let reading = Reading(session: try XCTUnwrap(label("voice.session")), question: try XCTUnwrap(label("voice.question")),
                              command: label("voice.command"),
                              choices: app.buttons.matching(identifier: "voice.choice").allElementsBoundByIndex.map(\.label),
                              said: said)
        try JSONEncoder().encode(reading).write(to: steps.appendingPathComponent("read-\(name).json"))
        try await step("read-\(name)", in: steps)
    }

    /// The words of a question's choice, without its number, as the screen has them: this test knows none of them.
    @MainActor
    private func words(ofChoice index: Int) throws -> String {
        let choice = app.buttons.matching(identifier: "voice.choice").element(boundBy: index).label
        return String(choice[try XCTUnwrap(choice.range(of: ", "), "\(choice) has no number").upperBound...])
    }

    @MainActor
    private func say(_ words: String) async throws {
        let field = app.textFields["voice.typed"]
        try await until("the field that hears", upTo: .seconds(10)) { field.exists && field.isEnabled && field.isHittable }
        try await focus(field)
        field.typeText(words + "\n")
    }

    @MainActor
    private func tap(_ button: XCUIElement) async throws {
        try await until("\(button) to take a tap", upTo: .seconds(20), showing: { self.said }) {
            button.exists && button.isHittable
        }
        button.tap()
    }
}
