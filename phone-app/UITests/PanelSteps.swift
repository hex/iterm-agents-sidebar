// ABOUTME: The steps the Simulator UI tests that drive a test Mac share: a step the host takes through files, a wait that
// ABOUTME: looks once more at its deadline, and a card's tray opened from the list and closed again.
import XCTest

extension XCTestCase {
    /// Finds the card named `name` in the list, taps it and waits for its tray.
    @MainActor
    func openTray(of name: String, in app: XCUIApplication) async throws {
        let card = app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier == %@ AND label CONTAINS %@", "panel.sessionCard", name)).firstMatch
        try await bringIntoList(card, in: app)
        card.tap()
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        try await until("the tray of \(name)", upTo: .seconds(10)) { tray.exists }
    }

    /// Swipes the tray down until it leaves, so the next tap lands on the panel beneath: a tray scrolled through its
    /// content takes its first swipes back to the top.
    @MainActor
    func closeTray(in app: XCUIApplication) async throws {
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        var swipes = 0
        while tray.exists && swipes < 4 {
            tray.swipeDown(velocity: .fast)
            swipes += 1
            try? await until("the tray to close", upTo: .seconds(3)) { !tray.exists }
        }
        try await until("the tray to close", upTo: .seconds(5)) { !tray.exists }
    }

    /// Chooses the photo the host added to the library from the photo menu that is opening: Choose Photo, then the
    /// picker's photo taken in 2031, a date panel_actions_e2e.py's located_photo writes and no photo the Simulator
    /// ships with has.
    @MainActor
    func chooseHostPhoto(in app: XCUIApplication) async throws {
        let choose = app.buttons["Choose Photo"]
        try await until("the photo menu", upTo: .seconds(10)) { choose.exists && choose.isHittable }
        choose.tap()
        let photo = app.images.matching(NSPredicate(format: "label BEGINSWITH %@ AND label CONTAINS %@", "Photo", "2031"))
            .firstMatch
        try await until("the host's photo in the picker", upTo: .seconds(30)) { photo.exists && photo.isHittable }
        photo.tap()
    }

    /// Swipes the list of cards up, then down, until `element` can be tapped: the list draws only the cards near the
    /// screen.
    @MainActor
    func bringIntoList(_ element: XCUIElement, in app: XCUIApplication) async throws {
        let list = app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier BEGINSWITH %@", "panel.list.rows.")).firstMatch
        try await until("the list of cards", upTo: .seconds(30)) { list.exists }
        for up in [true, false] {
            var swipes = 0
            while !onScreen(element, in: app) && swipes < 8 {
                if up { list.swipeUp(velocity: .slow) } else { list.swipeDown(velocity: .slow) }
                swipes += 1
            }
        }
        // Still between two looks: a swipe's glide can carry the list on, and a tap then lands on another card.
        var last = CGRect.null
        try await until("\(element) still in the list", upTo: .seconds(10)) {
            let frame = element.exists ? element.frame : .null
            defer { last = frame }
            return frame == last && onScreen(element, in: app)
        }
    }

    /// Whether `element` has its middle on screen, clear of the bars: asked by its frame, since a card the list has
    /// scrolled away can have no point XCTest can call hittable.
    @MainActor
    func onScreen(_ element: XCUIElement, in app: XCUIApplication) -> Bool {
        guard element.exists else { return false }
        let frame = element.frame
        let screen = app.windows.firstMatch.frame.insetBy(dx: 0, dy: 100)
        return !frame.isEmpty && screen.contains(CGPoint(x: frame.midX, y: frame.midY))
    }

/// Asks the host to take `name` (`<steps>/<name>`) and waits for it to say done (`<name>.done`) -> what it wrote
    /// there.
    @MainActor
    @discardableResult
    func step(_ name: String, in steps: URL) async throws -> String {
        try Data().write(to: steps.appendingPathComponent(name))
        let done = steps.appendingPathComponent(name + ".done")
        try await until("the host to take \(name)", upTo: .seconds(90)) { FileManager.default.fileExists(atPath: done.path) }
        return try String(contentsOf: done, encoding: .utf8)
    }

    /// Waits for `isTrue`, looking once more at or after the deadline, so a look a busy Simulator held past the deadline
    /// is never the last; one that never holds leaves the screen and its elements beside the steps, for the host to keep.
    @MainActor
    func until(_ what: String, upTo timeout: Duration, showing: () -> [String] = { [] },
               _ isTrue: () -> Bool) async throws {
        let clock = ContinuousClock()
        let deadline = clock.now + timeout
        while true {
            let looked = clock.now
            if isTrue() { return }
            if looked >= deadline { break }
            try await clock.sleep(for: .milliseconds(250))
        }
        if let steps = ProcessInfo.processInfo.environment["E2E_STEPS"] {
            let folder = URL(fileURLWithPath: steps)
            try? XCUIScreen.main.screenshot().pngRepresentation.write(to: folder.appendingPathComponent("failed.png"))
            try? Data(XCUIApplication().debugDescription.utf8).write(to: folder.appendingPathComponent("failed.txt"))
        }
        throw StepFailed(description: "Waited \(timeout) for \(what). Toasts: \(showing())")
    }
}
