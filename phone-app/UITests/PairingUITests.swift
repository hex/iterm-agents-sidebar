// ABOUTME: Unlocks the phone in Simulator and drives pairing while the host allows the request.
import Darwin
import XCTest

final class PairingUITests: XCTestCase {
    @MainActor
    func testPairsFromPastedLink() async throws {
        continueAfterFailure = false
        let link = try XCTUnwrap(ProcessInfo.processInfo.environment["PAIRING_LINK"],
                                 "Set TEST_RUNNER_PAIRING_LINK in the xcodebuild environment.")
        XCTAssertFalse(link.isEmpty, "PAIRING_LINK is empty.")

        let app = XCUIApplication()
        app.launch()
        let paired = try await pair(app, from: { link })
        let firstCard = app.descendants(matching: .any).matching(identifier: "panel.sessionCard").firstMatch
        // The list's identifier carries the frame's row count, which VoiceOver never reads out.
        let prefix = "panel.list.rows."
        let list = app.descendants(matching: .any).matching(NSPredicate(format: "identifier BEGINSWITH %@", prefix))
            .firstMatch
        var cardCount: Int?
        try await waitFor(firstCard, on: app, named: "a panel card and the frame's row count",
                          upTo: .seconds(30), onPanel: true) {
            guard list.exists, let count = Int(list.identifier.dropFirst(prefix.count)), count > 0 else { return false }
            cardCount = count
            return true
        }
        XCTAssertEqual(paired.label, "Paired")
        print("PANEL-CARDS: \(try XCTUnwrap(cardCount))")
        fflush(nil)

        for orientation in [UIDeviceOrientation.portrait, .landscapeLeft] {
            XCUIDevice.shared.orientation = orientation
            try await waitFor(firstCard, on: app, named: "a panel card after rotating", upTo: .seconds(10), onPanel: true)
            XCTAssertEqual(paired.label, "Paired")
            let screenshot = XCTAttachment(screenshot: app.screenshot())
            screenshot.name = "panel-\(orientation == .portrait ? "portrait" : "landscape")"
            screenshot.lifetime = .keepAlways
            add(screenshot)
        }
        XCUIDevice.shared.orientation = .portrait
    }
}
