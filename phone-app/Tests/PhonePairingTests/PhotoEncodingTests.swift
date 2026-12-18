// ABOUTME: Encodes made-up photos as the app encodes a picked one, on this Mac's ImageIO: the long edge, the orientation
// ABOUTME: drawn into the pixels, no metadata left, the quality ladder under a byte limit, and the refusals.
import CoreGraphics
import Foundation
import ImageIO
import Testing
import UniformTypeIdentifiers
@testable import PhonePairing

/// A picture `width` by `height`: two colours side by side, or random noise, which no quality compresses well.
private func picture(width: Int, height: Int, noise: Bool = false) throws -> CGImage {
    let context = try #require(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                                         space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                         bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
    if noise {
        let pixels = try #require(context.data).bindMemory(to: UInt64.self, capacity: width * height / 2)
        var random = SystemRandomNumberGenerator()
        for index in 0..<(width * height / 2) { pixels[index] = random.next() }
    } else {
        context.setFillColor(red: 0.9, green: 0.2, blue: 0.1, alpha: 1)
        context.fill(CGRect(x: 0, y: 0, width: width / 2, height: height))
        context.setFillColor(red: 0.1, green: 0.3, blue: 0.9, alpha: 1)
        context.fill(CGRect(x: width / 2, y: 0, width: width - width / 2, height: height))
    }
    return try #require(context.makeImage())
}

/// `image` as a JPEG file carrying `properties`, as a camera writes one.
private func jpegFile(_ image: CGImage, properties: [CFString: Any] = [:]) throws -> Data {
    let out = NSMutableData()
    let destination = try #require(CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil))
    CGImageDestinationAddImage(destination, image, properties as CFDictionary)
    #expect(CGImageDestinationFinalize(destination))
    return out as Data
}

/// The pixel width and height ImageIO reads from `data`, and its orientation, 1 when it names none.
private func shape(_ data: Data) throws -> (width: Int, height: Int, orientation: Int) {
    let source = try #require(CGImageSourceCreateWithData(data as CFData, nil))
    let properties = try #require(CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any])
    return (try #require(properties[kCGImagePropertyPixelWidth] as? Int),
            try #require(properties[kCGImagePropertyPixelHeight] as? Int),
            properties[kCGImagePropertyOrientation] as? Int ?? 1)
}

/// The words a refused encode gives, nil for a photo.
private func refusal(_ encoded: Result<PanelPhoto, PhotoPreparationFailure>) -> String? {
    if case let .failure(refused) = encoded { return refused.words }
    return nil
}

@Test func aCameraPhotoComesOutUprightAt2576WithNoLocationAndPassesTheMacsCheck() throws {
    // 4,000 by 3,000 stored on its side (orientation 6: shown turned 90 degrees clockwise), with a location.
    let camera = try jpegFile(try picture(width: 4000, height: 3000), properties: [
        kCGImagePropertyOrientation: 6,
        kCGImagePropertyGPSDictionary: [kCGImagePropertyGPSLatitude: 45.5, kCGImagePropertyGPSLatitudeRef: "N",
                                        kCGImagePropertyGPSLongitude: 25.6, kCGImagePropertyGPSLongitudeRef: "E"],
    ])
    #expect(PhotoSegments.check(Array(camera)) == PhotoRefused(words: "the photo carries metadata (APP1)"))
    let photo = try PhotoEncoding.encode(camera, size: .full).get()
    let sent = try shape(photo.jpeg)
    #expect([sent.width, sent.height, sent.orientation] as [Int] == [1932, 2576, 1])
    #expect(PhotoSegments.check(Array(photo.jpeg)) == nil)
    #expect(try macCheck(Array(photo.jpeg)) == "ok")
    #expect(photo.jpeg.count <= PhotoEncoding.byteLimit)
}

@Test func aPhotoSmallerThanTheEdgeKeepsItsSize() throws {
    let photo = try PhotoEncoding.encode(try jpegFile(try picture(width: 1200, height: 900)), size: .full).get()
    let sent = try shape(photo.jpeg)
    #expect([sent.width, sent.height] as [Int] == [1200, 900])
}

@Test func overTheLimitTheNextQualityDownIsSentAndPastTheLastNoneIs() throws {
    let picked = try jpegFile(try picture(width: 2000, height: 1500, noise: true))
    let first = try PhotoEncoding.encode(picked, size: .full).get()
    let lower = try PhotoEncoding.encoded(picked, size: .full, limit: first.jpeg.count - 1).get().photo
    #expect(lower.jpeg.count < first.jpeg.count)
    #expect(try macCheck(Array(lower.jpeg)) == "ok")
    #expect(refusal(PhotoEncoding.encoded(picked, size: .full, limit: 1000).map(\.photo))
            == "the photo is too large to send")
}

@Test func noiseAtTheFullEdgeIsTooLargeToSendAtEveryQuality() throws {
    let picked = try jpegFile(try picture(width: 2576, height: 2576, noise: true))
    #expect(refusal(PhotoEncoding.encode(picked, size: .full)) == "the photo is too large to send")
}

@Test func bytesThatAreNoImageCannotBeRead() {
    #expect(refusal(PhotoEncoding.encode(Data("not a picture".utf8), size: .full)) == "the photo cannot be read")
    #expect(refusal(PhotoEncoding.encode(Data(), size: .full)) == "the photo cannot be read")
}

@Test func byDefaultALargeNoisyPhotoGoesOutAtHalfQualityOrAboveInAtMost256KiB() throws {
    let picked = try jpegFile(try picture(width: 4000, height: 3000, noise: true))
    let sent = try PhotoEncoding.encoded(picked, size: .fitted, limit: PhotoSize.fitted.byteLimit).get()
    #expect(sent.photo.jpeg.count <= 262_144)
    #expect(sent.quality >= 0.5)
    let drawn = try shape(sent.photo.jpeg)
    #expect(max(drawn.width, drawn.height) == sent.edge)
    #expect(sent.edge < 2576)
    #expect(try macCheck(Array(sent.photo.jpeg)) == "ok")
}

@Test func byDefaultNoiseOver256KiBEvenAtTheShortestEdgeSaysToTurnOnFullSize() throws {
    let picked = try jpegFile(try picture(width: 2576, height: 2576, noise: true))
    #expect(refusal(PhotoEncoding.encode(picked, size: .fitted))
            == "the photo is over 256 KiB even at 1024 px; turn on Full size")
}

@Test func atFullSizeALargeNoisyPhotoKeepsItsLongEdgeOf2576() throws {
    let picked = try jpegFile(try picture(width: 4000, height: 3000, noise: true))
    let sent = try shape(try PhotoEncoding.encode(picked, size: .full).get().jpeg)
    #expect([sent.width, sent.height] as [Int] == [2576, 1932])
}

@Test func aNoisyCameraImageWithStrokesFitsAMentionAndPassesTheMacsCheck() throws {
    let context = try #require(CGContext(data: nil, width: 4000, height: 3000, bitsPerComponent: 8, bytesPerRow: 16000,
                                         space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                         bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
    context.draw(try picture(width: 4000, height: 3000, noise: true), in: CGRect(x: 0, y: 0, width: 4000, height: 3000))
    context.setStrokeColor(red: 1, green: 149.0 / 255, blue: 0, alpha: 1)
    context.setLineWidth(32)
    context.setLineCap(.round)
    context.strokeEllipse(in: CGRect(x: 500, y: 900, width: 800, height: 600))
    context.strokeLineSegments(between: [CGPoint(x: 1500, y: 1200), CGPoint(x: 2800, y: 600),
                                         CGPoint(x: 1500, y: 1350), CGPoint(x: 3100, y: 2100)])

    let image = try #require(context.makeImage())
    let photo = try PhotoEncoding.encode(image, size: .fitted).get()
    let sent = try shape(photo.jpeg)
    #expect(photo.jpeg.count <= 262_144)
    #expect(max(sent.width, sent.height) >= 1024)
    #expect(sent.width * 3 == sent.height * 4)
    #expect(PhotoSegments.check(Array(photo.jpeg)) == nil)
}

@Test func aSmallFlatImageAndItsLosslessFileSendTheSameFittedJPEG() throws {
    let image = try picture(width: 320, height: 240)
    let png = NSMutableData()
    let destination = try #require(CGImageDestinationCreateWithData(png, UTType.png.identifier as CFString, 1, nil))
    CGImageDestinationAddImage(destination, image, nil)
    try #require(CGImageDestinationFinalize(destination))

    let picked = try PhotoEncoding.encode(png as Data, size: .fitted).get()
    let drawn = try PhotoEncoding.encode(image, size: .fitted).get()
    #expect(drawn.jpeg == picked.jpeg)
}
