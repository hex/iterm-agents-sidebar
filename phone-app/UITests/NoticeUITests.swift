// ABOUTME: Pairs with the test Mac that notice_e2e.py runs, turns on Answer from notifications, and answers from the buttons
// ABOUTME: of each notification with the app out of sight; it writes down what each shows, and the host compares.
import XCTest

final class NoticeUITests: XCTestCase {
    /// What a notification shows once opened.
    private struct Reading: Encodable {
        let title: String
        let text: String
        let buttons: [String]
    }

    @MainActor private var app: XCUIApplication { XCUIApplication() }
    @MainActor private var springboard: XCUIApplication { XCUIApplication(bundleIdentifier: "com.apple.springboard") }
    private var steps = URL(fileURLWithPath: "/")
    /// The last banner opened, which can still be leaving the screen when the next one is due.
    private var lastBanner = ""

    @MainActor
    func testQuestionsAreAnsweredFromTheirNotifications() async throws {
        continueAfterFailure = false
        steps = URL(fileURLWithPath: try XCTUnwrap(ProcessInfo.processInfo.environment["E2E_STEPS"],
                                                   "Set TEST_RUNNER_E2E_STEPS to the folder the host watches."))
        app.launch()
        _ = try await pair(app, from: { try await self.step("link", in: self.steps) })
        try await turnNoticesOn()
        try await step("switched-on", in: steps)

        // The app in the background: a question's second option.
        try await leaveApp()
        try await step("ask-options", in: steps)
        try await readNotice(of: "options")
        tapButton(1)
        try await stayAway(untilSeen: "options")

        // The app ended: a permission's Yes, which iOS starts it for in the background.
        app.terminate()
        try await step("ask-permission", in: steps)
        try await readNotice(of: "permission")
        tapButton(0)
        try await stayAway(untilSeen: "permission")

        // The host ends the question once its notification is open: the tap is refused, and a second notification says so.
        try await step("ask-late", in: steps)
        try await readNotice(of: "late")
        tapButton(0)
        try await readNotice(of: "refusal")
        try await stayAway(untilSeen: "late")
        print("NOTICE-UI: done")
    }

    /// Turns the switch on in Settings, allows iOS's prompt, and waits until the Mac has taken the registration.
    @MainActor
    private func turnNoticesOn() async throws {
        let settings = app.buttons["panel.settings"]
        try await until("the panel", upTo: .seconds(30)) { settings.exists && settings.isHittable }
        settings.tap()
        let list = app.scrollViews["settings.list"]
        try await until("the settings sheet", upTo: .seconds(20)) { list.exists }
        let notices = app.switches["settings.notices"].firstMatch
        scroll(list, until: notices, in: app)
        XCTAssertEqual(notices.value as? String, "0")
        notices.switches.firstMatch.tap()
        let allow = springboard.buttons["Allow"]
        try await until("iOS's prompt for notifications", upTo: .seconds(20)) { allow.exists && allow.isHittable }
        allow.tap()
        let refusal = app.staticTexts["settings.notices.refusal"]
        // The switch is drawn on, and takes no tap, while the registration is under way.
        try await until("the switch to read on", upTo: .seconds(60), showing: { refusal.exists ? [refusal.label] : [] }) {
            notices.value as? String == "1" && notices.isEnabled && !refusal.exists
        }
    }

    /// iOS shows no banner for the app in front, and the app is in front until the Home animation ends.
    @MainActor
    private func leaveApp() async throws {
        XCUIDevice.shared.press(.home)
        try await until("the app to leave the screen", upTo: .seconds(10)) {
            app.state == .runningBackground || app.state == .runningBackgroundSuspended
        }
        try await Task.sleep(for: .milliseconds(1500))
    }

    /// Opens the next notification from its banner, once the one before it has closed, and hands the host what it shows as
    /// read-<name>.
    @MainActor
    private func readNotice(of name: String) async throws {
        let opened = springboard.otherElements["notification-expanded-view"]
        try await until("the notification before \(name) to close", upTo: .seconds(10)) { !opened.exists }
        let banner = springboard.descendants(matching: .any).matching(identifier: "NotificationShortLookView").firstMatch
        try await until("the banner of \(name)", upTo: .seconds(60)) {
            // One look: a banner can go between a query's answer and its label.
            guard let label = (try? banner.snapshot())?.label, label != lastBanner else { return false }
            lastBanner = label
            return true
        }
        // A press on the element fails the test if the banner leaves the screen first; one on its place does not.
        springboard.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.107)).press(forDuration: 0.8)
        do {
            try await until("the notification of \(name) to open", upTo: .seconds(5)) { opened.exists }
        } catch {
            try keepSpringboard(name)
            throw error
        }
        // The menu of buttons is drawn with the open notification or never; the half second lets its animation end.
        try await Task.sleep(for: .milliseconds(500))
        try keepSpringboard(name)
        let part = { (identifier: String) in opened.descendants(matching: .any).matching(identifier: identifier).firstMatch }
        let text = try XCTUnwrap(part("TextContent.Primary").value as? String, "the notification of \(name) has no text")
        let reading = Reading(title: part("NotificationTitle").label, text: text,
                              buttons: springboard.collectionViews.buttons.allElementsBoundByIndex.map(\.label))
        try JSONEncoder().encode(reading).write(to: steps.appendingPathComponent("read-\(name).json"))
        try await step("read-\(name)", in: steps)
    }

    /// Taps the open notification's button number `index`.
    @MainActor
    private func tapButton(_ index: Int) {
        springboard.collectionViews.buttons.element(boundBy: index).tap()
    }

    /// Watches that the app stays out of sight until the host has seen what the answer to `name` did, and for 8 seconds at
    /// least.
    @MainActor
    private func stayAway(untilSeen name: String) async throws {
        try Data().write(to: steps.appendingPathComponent("tapped-\(name)"))
        let done = steps.appendingPathComponent("tapped-\(name).done")
        let clock = ContinuousClock()
        let least = clock.now + .seconds(8)
        try await until("the host to see the answer to \(name)", upTo: .seconds(60)) {
            XCTAssertNotEqual(app.state, .runningForeground, "the tap on \(name) brought the app to the front")
            return clock.now >= least && FileManager.default.fileExists(atPath: done.path)
        }
    }

    /// Leaves the screen and its elements beside the steps, for the host to keep.
    @MainActor
    private func keepSpringboard(_ name: String) throws {
        try XCUIScreen.main.screenshot().pngRepresentation.write(to: steps.appendingPathComponent("springboard-\(name).png"))
        try Data(springboard.debugDescription.utf8).write(to: steps.appendingPathComponent("springboard-\(name).txt"))
    }
}
