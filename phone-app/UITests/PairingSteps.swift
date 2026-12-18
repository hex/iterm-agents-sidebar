// ABOUTME: The steps a Simulator UI test takes to pair with a test Mac from a pasted link: Face ID, the link, the six
// ABOUTME: digits it prints for the host to allow on the Mac, and the wait for Paired.
import Darwin
import XCTest
import notify

extension XCTestCase {
    /// Pairs the launched `app` from the link `link` gives once the app can take it: prints PAIRING-NUMBER for the host,
    /// which allows the request on the Mac, and waits for Paired -> the Paired heading.
    @MainActor
    func pair(_ app: XCUIApplication, from link: () async throws -> String) async throws -> XCUIElement {
        let paste = app.textFields["pairing.paste"]
        try await unlockUntilPasteIsAvailable(paste, on: app)
        paste.tap()
        let keyboardTip = app.buttons["Continue"].firstMatch
        if keyboardTip.waitForExistence(timeout: 3) {
            keyboardTip.tap()
            paste.tap()
        }
        try await focus(paste)
        let link = try await link()
        paste.typeText(link)
        guard let typed = paste.value as? String else {
            throw StepFailed(description: "The pairing field has no readable text at character index 0.")
        }
        let matchingCharacters = zip(link, typed).prefix {
            String($0.0).utf8.elementsEqual(String($0.1).utf8)
        }.count
        guard matchingCharacters == link.count, matchingCharacters == typed.count else {
            throw StepFailed(description:
                "The pairing field differs from PAIRING_LINK at zero-based character index \(matchingCharacters).")
        }
        let useCode = app.buttons["pairing.useCode"]
        if !useCode.isHittable { app.scrollViews.firstMatch.swipeUp() }
        useCode.tap()

        let numberText = app.staticTexts["pairing.number"]
        try await waitFor(numberText, on: app, named: "the pairing number", upTo: .seconds(60))
        let number = numberText.label.filter { !$0.isWhitespace }
        XCTAssertEqual(number.utf8.count, 6)
        XCTAssertTrue(number.utf8.allSatisfy { (48...57).contains($0) }, "Unexpected pairing number \(number).")
        let line = "PAIRING-NUMBER: \(number)"
        print(line)
        fflush(nil)
        let attachment = XCTAttachment(string: line)
        attachment.name = "Pairing number"
        attachment.lifetime = .keepAlways
        add(attachment)

        let paired = app.descendants(matching: .any).matching(identifier: "pairing.outcome.paired").firstMatch
        try await waitFor(paired, on: app, named: "the Paired heading", upTo: .seconds(150), onPanel: true)
        return paired
    }

    @MainActor
    func unlockUntilPasteIsAvailable(_ paste: XCUIElement, on app: XCUIApplication) async throws {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let faceID = NSPredicate(format: "label ==[c] %@ OR identifier ==[c] %@ OR identifier ==[c] %@ OR label == %@",
                                 "Face ID", "Face ID", "FaceID", "Unlock the key that pairs this device with your Mac.")
        let appPrompt = app.descendants(matching: .any).matching(faceID).firstMatch
        let systemPrompt = springboard.descendants(matching: .any).matching(faceID).firstMatch
        let retryScreen = app.staticTexts["pairing.outcome.unlockAgain"]
        let retryButton = app.buttons["pairing.unlock"]
        let unexpected = app.descendants(matching: .any).matching(NSPredicate(format: "identifier IN %@", [
            "pairing.outcome.paired", "pairing.outcome.scanAgain", "panel.unreachable",
        ])).firstMatch
        let clock = ContinuousClock()
        let deadline = clock.now + .seconds(60)
        var matchedPrompt = false
        var retries = 0
        while clock.now < deadline {
            if paste.exists { return }
            if unexpected.exists { break }
            if retryScreen.exists {
                if retries == 2 { break }
                if retryButton.isHittable {
                    retryButton.tap()
                    retries += 1
                    matchedPrompt = false
                }
            } else if !matchedPrompt, appPrompt.exists || systemPrompt.exists {
                let status = notify_post("com.apple.BiometricKit_Sim.pearl.match")
                XCTAssertEqual(status, 0, "The Simulator rejected the Face ID match notification.")
                matchedPrompt = true
            }
            try await clock.sleep(until: min(deadline, clock.now + .milliseconds(250)))
        }
        let onScreen = app.staticTexts.allElementsBoundByIndex.map(\.label)
        throw UnexpectedScreen(expected: "the pairing link field after Face ID", text: onScreen.joined(separator: " | "))
    }

    // On iPad a tap can land while the Face ID sheet or the keyboard tip is still leaving, and the field stays unfocused.
    @MainActor
    func focus(_ field: XCUIElement) async throws {
        let clock = ContinuousClock()
        let deadline = clock.now + .seconds(10)
        while clock.now < deadline {
            if field.value(forKey: "hasKeyboardFocus") as? Bool == true { return }
            field.tap()
            try await clock.sleep(until: min(deadline, clock.now + .milliseconds(500)))
        }
        throw UnexpectedScreen(expected: "keyboard focus in the pairing field", text: field.debugDescription)
    }

    @MainActor
    func waitFor(_ element: XCUIElement, on app: XCUIApplication, named name: String,
                         upTo timeout: Duration, onPanel: Bool = false,
                         isReady: () -> Bool = { true }) async throws {
        var outcomes = [
            "pairing.outcome.scanAgain", "pairing.outcome.unlockAgain", "pairing.scanRefusal", "panel.unreachable",
        ]
        if !onPanel { outcomes.append("pairing.outcome.paired") }
        let otherOutcome = app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier IN %@", outcomes)).firstMatch
        let clock = ContinuousClock()
        let deadline = clock.now + timeout
        while clock.now < deadline {
            if otherOutcome.exists { break }
            if element.exists, isReady() { return }
            try await clock.sleep(until: min(deadline, clock.now + .milliseconds(250)))
        }
        let onScreen = app.staticTexts.allElementsBoundByIndex.map(\.label)
        let outcome = otherOutcome.exists ? [otherOutcome.label] : []
        throw UnexpectedScreen(expected: name, text: (outcome + onScreen).joined(separator: " | "))
    }

    struct UnexpectedScreen: Error, CustomStringConvertible {
        let expected: String
        let text: String
        var description: String { "Expected \(expected). Screen text: \(text)" }
    }

    struct StepFailed: Error, CustomStringConvertible {
        let description: String
    }
}
