// ABOUTME: The camera burns its own strokes and text into the frozen pixels before the fitted JPEG encode.
// ABOUTME: Pixel checks use the top left as the origin. Edits and undo share one insertion order.
import CoreGraphics
import Foundation
import ImageIO
import Testing
@testable import PhonePairing

private func frozen(width: Int = 1000, height: Int = 800, noise: Bool = false) throws -> CGImage {
    let context = try #require(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                         bytesPerRow: width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                         bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
    if noise {
        let words = try #require(context.data).bindMemory(to: UInt64.self, capacity: width * height / 2)
        var random = SystemRandomNumberGenerator()
        for index in 0..<(width * height / 2) { words[index] = random.next() }
    } else {
        context.setFillColor(red: 0, green: 0, blue: 1, alpha: 1)
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
    }
    return try #require(context.makeImage())
}

@Test func aFailedBurnNamesTheStepThatStoppedTheShot() throws {
    let canvas = ShotCanvas(try frozen())
    let failed = canvas.burn(in: nil).flatMap { PhotoEncoding.encode($0, size: .fitted) }
    #expect(failed == .failure(.bitmap))
    let jpeg = PhotoEncoding.encode(canvas.frozen, size: .fitted, jpeg: { _, _ in nil })
    #expect(jpeg == .failure(.jpeg))
    let invalid = PhotoEncoding.encode(canvas.frozen, size: .fitted, jpeg: { _, _ in Data() })
    guard case let .failure(bitmap) = failed, case let .failure(encode) = jpeg,
          case let .failure(check) = invalid else {
        Issue.record("A missing bitmap, failed encode or invalid JPEG must stop the upload")
        return
    }
    #expect(bitmap.shotResult == .notSent("The phone could not create the bitmap for the shot."))
    #expect(encode.shotResult == .notSent("The phone could not encode the shot as JPEG."))
    #expect(check.shotResult == .refused(.declined("not a JPEG")))
    #expect(PhotoPreparationFailure.colorSpace.shotResult == .notSent("The phone could not create the shot's sRGB color space."))
    #expect(PhotoPreparationFailure.textLayout.shotResult == .notSent("The phone could not lay out the text on the shot."))
    #expect(PhotoPreparationFailure.drawing.shotResult == .notSent("The phone could not make an image from the finished drawing."))
    #expect(PhotoPreparationFailure.resize.shotResult == .notSent("The phone could not resize the shot."))
    #expect(PhotoPreparationFailure.overMention.shotResult ==
        .refused(.declined("the photo is over 256 KiB even at 1024 px; turn on Full size")))
    #expect(PhotoPreparationFailure.tooLargeToSend.shotResult == .refused(.declined("the photo is too large to send")))
    #expect(PhotoPreparationFailure.unreadable.shotResult == .refused(.declined("the photo cannot be read")))
}

@Test func theBurnedCameraShotFitsTheDefaultSend() throws {
    var canvas = ShotCanvas(try frozen(width: 4000, height: 3000, noise: true))
    #expect(canvas.addStroke([CGPoint(x: 100, y: 200), CGPoint(x: 2800, y: 700)]) == .applied)
    #expect(canvas.addStroke([CGPoint(x: 300, y: 900), CGPoint(x: 3100, y: 2100)]) == .applied)
    let image = try canvas.burn().get()
    #expect([image.width, image.height] as [Int] == [4000, 3000])
    let photo = try PhotoEncoding.encode(image, size: .fitted).get()
    #expect(photo.jpeg.count <= 262_144)
    let source = try #require(CGImageSourceCreateWithData(photo.jpeg as CFData, nil))
    let sent = try #require(CGImageSourceCreateImageAtIndex(source, 0, nil))
    #expect(max(sent.width, sent.height) >= 1024)
    #expect(PhotoSegments.check(Array(photo.jpeg)) == nil)
}

@Test func inkLandsAtTheTopLeftAndInsideTheMovedTextBox() throws {
    var canvas = ShotCanvas(try frozen())
    #expect(canvas.addStroke([CGPoint(x: 20, y: 25), CGPoint(x: 80, y: 60)]) == .applied)
    #expect(canvas.addText("Old", at: .zero) == .applied)
    #expect(canvas.editText(at: 1, to: "Look here for the second line", position: CGPoint(x: 200, y: 100)) == .applied)
    let image = try canvas.burn().get()
    let data = try #require(image.dataProvider?.data)
    let bytes = try #require(CFDataGetBytePtr(data))
    func rgb(_ x: Int, _ y: Int) -> [UInt8] {
        let i = y * image.bytesPerRow + x * 4
        return [bytes[i], bytes[i + 1], bytes[i + 2]]
    }
    #expect(rgb(20, 25) == [255, 149, 0])
    #expect(rgb(80, 60) == [255, 149, 0])
    #expect(rgb(999, 799) == [0, 0, 255])
    var ink = CGRect.null
    var white = false, black = false
    for y in 0..<image.height {
        for x in 0..<image.width where x >= 100 || y >= 100 {
            let color = rgb(x, y)
            if color == [0, 0, 255] { continue }
            ink = ink.union(CGRect(x: x, y: y, width: 1, height: 1))
            white = white || color == [255, 255, 255]
            black = black || color == [0, 0, 0]
        }
    }
    #expect(white && black)
    #expect(CGRect(x: 200, y: 100, width: 600, height: 150).contains(ink))
    #expect(ink.height > 50)
    withExtendedLifetime(data) {}
}

@Test func capsReportRefusalsAndUndoFollowsInsertionOrder() throws {
    var canvas = ShotCanvas(try frozen())
    let stroke = [CGPoint.zero, CGPoint(x: 50, y: 50)]
    #expect(canvas.addStroke(stroke) == .applied)
    #expect(canvas.addText("One", at: .zero) == .applied)
    let points = (0..<5000).map { CGPoint(x: $0 % 1000, y: $0 / 1000) }
    #expect(canvas.addStroke(points) == .thinned)
    let kept = (0..<2000).map { points[$0 * 4999 / 1999] }
    #expect(canvas.items.last == .stroke(kept))
    canvas.undo()
    #expect(canvas.items == [.stroke(stroke), .text("One", .zero)])
    canvas.undo()
    #expect(canvas.items == [.stroke(stroke)])
    for _ in 1..<200 { #expect(canvas.addStroke(stroke) == .applied) }
    #expect(canvas.drawSpent)
    #expect(canvas.addStroke(stroke) == .strokeLimit)
    #expect(!canvas.textSpent)
    #expect(canvas.addText(String(repeating: "i", count: 80), at: .zero) == .applied)
    #expect(canvas.editText(at: 200, to: String(repeating: "i", count: 81), position: .zero) == .characterLimit)
    #expect(canvas.items.last == .text(String(repeating: "i", count: 80), .zero))
    #expect(canvas.addText("1\n2\n3\n4", at: .zero) == .lineLimit)
    #expect(canvas.addText(String(repeating: "W", count: 70), at: .zero) == .lineLimit)
    for _ in 1..<12 { #expect(canvas.addText("Two", at: .zero) == .applied) }
    #expect(canvas.textSpent)
    #expect(canvas.addText("Too many", at: .zero) == .textLimit)
    #expect(canvas.items.count == 212)
    canvas.undo()
    #expect(!canvas.textSpent)
}
