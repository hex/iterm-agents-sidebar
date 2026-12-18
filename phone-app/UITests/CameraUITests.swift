// ABOUTME: Sends one drawn-on fixture photo to camera_e2e.py's pane and presses Send separately.
// ABOUTME: Checks the working strip, the answer card and the full photo's mark count.
import UIKit
import XCTest

final class CameraUITests: XCTestCase {
    @MainActor
    func testDrawSendAndOpenAnswer() async throws {
        continueAfterFailure = false
        let environment = ProcessInfo.processInfo.environment
        let steps = URL(fileURLWithPath: try XCTUnwrap(environment["E2E_STEPS"]))
        let app = XCUIApplication()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let size = CGSize(width: 768, height: 1024)
        let fixture = UIGraphicsImageRenderer(size: size, format: format).jpegData(withCompressionQuality: 0.9) { context in
            UIColor.darkGray.setFill()
            context.fill(CGRect(origin: .zero, size: size))
            UIColor.systemBlue.setFill()
            context.fill(CGRect(x: 96, y: 128, width: 192, height: 192))
        }
        app.launchEnvironment["CAMERA_FIXTURE_JPEG"] = fixture.base64EncodedString()
        app.launch()
        _ = try await pair(app, from: { try await self.step("link", in: steps) })
        try await openTray(of: "camera-e2e", in: app)
        let tile = app.buttons.matching(NSPredicate(format: "identifier == %@ AND label == %@", "tray.tile",
                                                   "Camera")).firstMatch
        try await until("the Camera tile", upTo: .seconds(10)) { tile.exists && tile.isHittable }
        tile.tap()
        let shutter = app.buttons["Take photo"]
        try await until("the fixture preview", upTo: .seconds(10)) {
            app.images["Fixture photo"].exists && shutter.exists && shutter.isEnabled
        }
        shutter.tap()
        let undo = app.buttons["Undo"]
        try await until("the frozen photo", upTo: .seconds(10)) { undo.exists && !undo.isEnabled }
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.35, dy: 0.4))
        start.press(forDuration: 0.2, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.65, dy: 0.5)))
        try await until("a stroke to undo", upTo: .seconds(10)) { undo.isEnabled }
        app.buttons["Put in prompt"].tap()
        let send = app.buttons["camera.send"]
        try await until("Send after upload", upTo: .seconds(60)) { send.exists && send.isHittable && send.isEnabled }
        try await step("typed", in: steps)
        send.tap()
        try await step("sent", in: steps)
        let working = app.staticTexts["Claude is looking"]
        try await until("the working strip", upTo: .seconds(30)) { working.exists }
        XCTAssertEqual(working.label, "Claude is looking")
        try await step("working", in: steps)
        let answer = app.staticTexts["Look at the blue square."]
        try await until("the answer card", upTo: .seconds(30)) { answer.exists && app.buttons["Open photo"].exists }
        XCTAssertEqual(answer.label, "Look at the blue square.")
        app.buttons["Open photo"].tap()
        let screen = app.descendants(matching: .any).matching(NSPredicate(format: "identifier BEGINSWITH %@",
                                                                         "camera.answer.marks.")).firstMatch
        try await until("the marked photo", upTo: .seconds(10)) { screen.exists && app.buttons["Back to camera"].exists }
        XCTAssertEqual(screen.identifier, "camera.answer.marks.3")
        try await step("opened", in: steps)
    }
}
