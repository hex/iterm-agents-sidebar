// ABOUTME: Runs the app's photo filter over the fixtures the Mac's check reads: a clean photo goes through byte for byte,
// ABOUTME: metadata goes and what is left passes the Mac's own check_jpeg, and every other refusal has the Mac's words.
import Foundation
import Testing
@testable import PhonePairing

private let photos = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("Fixtures/photos")

/// expected.json: each fixture's name -> the Mac's refusal, or null for a photo it takes.
private func expected() throws -> [String: String?] {
    let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: photos.appendingPathComponent("expected.json")))
    let names = try #require(raw as? [String: Any])
    return names.mapValues { $0 as? String }
}

private func fixture(_ name: String) throws -> [UInt8] {
    Array(try Data(contentsOf: photos.appendingPathComponent(name)))
}

/// The Mac's phone_photo.check_jpeg over `bytes`: "ok", or its words.
func macCheck(_ bytes: [UInt8]) throws -> String {
    let program = """
    import json, sys
    import phone_photo
    print(json.dumps({"words": phone_photo.check_jpeg(sys.stdin.buffer.read()) or "ok"}))
    """
    return try #require(MacSide.runPython(program, stdin: Data(bytes))["words"])
}

@Test func thePhotosTheMacTakesGoThroughByteForByte() throws {
    let clean = try expected().filter { $0.value == nil }.keys.sorted()
    #expect(clean == ["baseline-icc.jpg", "baseline.jpg", "edge-2576.jpg"])
    for name in clean {
        let bytes = try fixture(name)
        #expect(PhotoSegments.filtered(bytes) == .success(bytes), "\(name)")
    }
}

@Test func metadataGoesAndWhatIsLeftPassesTheMacsCheck() throws {
    let marked = try expected().filter { $0.value?.hasPrefix("the photo carries metadata") == true }.keys.sorted()
    #expect(marked == ["comment.jpg", "exif-app1.jpg", "iptc-app13.jpg"])
    for name in marked {
        let bytes = try fixture(name)
        #expect(PhotoSegments.check(bytes) == PhotoRefused(words: try #require(expected()[name] ?? nil)), "\(name)")
        let kept = try PhotoSegments.filtered(bytes).get()
        #expect(kept.count < bytes.count, "\(name)")
        #expect(PhotoSegments.check(kept) == nil, "\(name)")
        #expect(try macCheck(kept) == "ok", "\(name)")
    }
}

@Test func everyOtherRefusalHasTheMacsWords() throws {
    let refused = try expected().compactMapValues { $0 }.filter { !$0.value.hasPrefix("the photo carries metadata") }
    #expect(refused.count == 9)
    for (name, words) in refused {
        #expect(PhotoSegments.filtered(try fixture(name)) == .failure(PhotoRefused(words: words)), "\(name)")
    }
}

@Test func aSecondJFIFAndAnOversizedProfileGoWhileTheRestStays() throws {
    let base = try fixture("baseline.jpg")
    // SOI, then a second JFIF APP0 and 65 KiB of ICC profile in two APP2s ahead of the first table.
    func segment(_ marker: UInt8, _ data: [UInt8]) -> [UInt8] {
        let length = data.count + 2
        return [0xFF, marker, UInt8(length >> 8), UInt8(length & 0xFF)] + data
    }
    let icc = Array("ICC_PROFILE\0".utf8)
    let extra = segment(0xE0, Array("JFIF\0".utf8) + [1, 1, 0, 0, 1, 0, 1, 0, 0])
        + segment(0xE2, icc + [1, 2] + [UInt8](repeating: 7, count: 40_000))
        + segment(0xE2, icc + [2, 2] + [UInt8](repeating: 7, count: 26_000))
    let firstSegmentAfterJFIF = 2 + 2 + (Int(base[4]) << 8 | Int(base[5]))
    let marked = Array(base[..<firstSegmentAfterJFIF]) + extra + Array(base[firstSegmentAfterJFIF...])
    #expect(PhotoSegments.check(marked) == PhotoRefused(words: "the photo carries metadata (APP0)"))
    #expect(PhotoSegments.filtered(marked) == .success(base))
}
