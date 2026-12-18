// ABOUTME: The photo the app sends, cut to the one JPEG shape the Mac admits: the metadata segments an encoder writes
// ABOUTME: are dropped, then every rule of the Mac's phone_photo.check_jpeg is read again, with the Mac's words.
import Foundation

/// Why the Mac would refuse a photo, in its own words (`phone_photo.check_jpeg`).
public struct PhotoRefused: Error, Equatable, Sendable {
    public let words: String
}

public enum PhotoSegments {
    /// The longest edge the Mac takes, in pixels.
    public static let maxEdge = 2576
    /// The most ICC profile bytes the Mac takes, over all its APP2 segments.
    public static let maxICCBytes = 64 * 1024

    private static let jfif = Array("JFIF\0".utf8)
    private static let icc = Array("ICC_PROFILE\0".utf8)
    private static let sof0: UInt8 = 0xC0, dht: UInt8 = 0xC4, dqt: UInt8 = 0xDB, dri: UInt8 = 0xDD
    private static let sos: UInt8 = 0xDA, eoi: UInt8 = 0xD9, app0: UInt8 = 0xE0, app2: UInt8 = 0xE2, com: UInt8 = 0xFE
    /// Every start of frame but SOF0's, each a JPEG the Mac does not take: progressive, lossless, arithmetic.
    private static let otherFrames: Set<UInt8> = [0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF]

    /// An encoder's JPEG -> the same bytes without the segments the Mac refuses as metadata: every APPn but the
    /// first JFIF APP0 and the ICC profile's APP2s, those only while the profile is at most 64 KiB whole, and COM.
    /// A JPEG that is still not one the Mac takes is refused in the Mac's words, its byte offsets read on the bytes
    /// the filter kept.
    public static func filtered(_ bytes: [UInt8]) -> Result<[UInt8], PhotoRefused> {
        guard bytes.starts(with: [0xFF, 0xD8]) else { return .failure(.notAJPEG) }
        var kept: [UInt8] = [0xFF, 0xD8]
        let profileFits = iccBytes(bytes) <= maxICCBytes
        var at = 2, sawJFIF = false
        while at + 4 <= bytes.count, bytes[at] == 0xFF {
            let marker = bytes[at + 1]
            let end = at + 2 + (Int(bytes[at + 2]) << 8 | Int(bytes[at + 3]))
            guard end > at + 3, end <= bytes.count else { break }
            if marker == sos { break }
            let data = bytes[(at + 4)..<end]
            let keep: Bool
            switch marker {
            case app0:
                keep = !sawJFIF && data.starts(with: jfif)
                sawJFIF = sawJFIF || keep
            case app2:
                keep = profileFits && data.starts(with: icc)
            case 0xE1...0xEF, com:
                keep = false
            default:
                keep = true
            }
            if keep { kept += bytes[at..<end] }
            at = end
        }
        // The scan and all after it, or, where the walk stopped short of a scan, the bytes it could not read, which the
        // check then refuses as the Mac would.
        kept += bytes[at...]
        if let refused = check(kept) { return .failure(refused) }
        return .success(kept)
    }

    /// The bytes of a photo -> nil when they are the one shape the Mac admits, else its refusal.
    public static func check(_ body: [UInt8]) -> PhotoRefused? {
        guard body.starts(with: [0xFF, 0xD8]) else { return .notAJPEG }
        var at = 2, sawJFIF = false, iccTotal = 0
        var frame: Set<UInt8>? = nil
        var tables: Set<UInt8> = []
        while true {
            guard at + 4 <= body.count else { return .cutShort }
            guard body[at] == 0xFF else { return .broken(at) }
            let marker = body[at + 1]
            let length = Int(body[at + 2]) << 8 | Int(body[at + 3])
            guard length >= 2 else { return .broken(at + 2) }
            guard at + 2 + length <= body.count else { return .cutShort }
            let data = Array(body[(at + 4)..<(at + 2 + length)])
            switch marker {
            case app0:
                if sawJFIF || !data.starts(with: jfif) { return .metadata(marker) }
                sawJFIF = true
            case app2:
                iccTotal += data.count
                if !data.starts(with: icc) || iccTotal > maxICCBytes { return .metadata(marker) }
            case 0xE1...0xEF, com:
                return .metadata(marker)
            case _ where otherFrames.contains(marker):
                return .notBaseline
            case sof0:
                guard frame == nil else { return .broken(at) }
                switch readFrame(data, at: at) {
                case .failure(let refused): return refused
                case .success(let ids): frame = ids
                }
            case dqt, dht, dri:
                if marker != dri, !wholeTables(marker, data) { return .broken(at) }
                tables.insert(marker)
            case sos:
                guard let frame, tables.isSuperset(of: [dqt, dht]) else { return .broken(at) }
                if let refused = checkScanHeader(data, frame: frame, at: at) { return refused }
                return checkScan(body, from: at + 2 + length)
            default:
                return .broken(at)
            }
            at += 2 + length
        }
    }

    /// Does a DQT's or DHT's data hold one or more whole tables and nothing else? A DQT table is its precision and
    /// id byte, then 64 values of 1 byte, or of 2 when the precision is 1; a DHT table is its class and id byte, 16
    /// counts, then as many symbols as the counts add up to.
    private static func wholeTables(_ marker: UInt8, _ data: [UInt8]) -> Bool {
        var at = 0
        while at < data.count {
            if marker == dqt {
                let precision = Int(data[at] >> 4)
                guard precision <= 1 else { return false }
                at += 1 + 64 * (precision + 1)
            } else {
                guard at + 17 <= data.count else { return false }
                at += 17 + data[(at + 1)..<(at + 17)].reduce(0) { $0 + Int($1) }
            }
        }
        return at > 0 && at == data.count
    }

    private static func iccBytes(_ bytes: [UInt8]) -> Int {
        var at = 2, total = 0
        while at + 4 <= bytes.count, bytes[at] == 0xFF, bytes[at + 1] != sos {
            let end = at + 2 + (Int(bytes[at + 2]) << 8 | Int(bytes[at + 3]))
            guard end > at + 3, end <= bytes.count else { break }
            if bytes[at + 1] == app2, bytes[(at + 4)..<end].starts(with: icc) { total += end - at - 4 }
            at = end
        }
        return total
    }

    private static func readFrame(_ data: [UInt8], at: Int) -> Result<Set<UInt8>, PhotoRefused> {
        guard data.count >= 6 else { return .failure(.broken(at)) }
        let height = Int(data[1]) << 8 | Int(data[2]), width = Int(data[3]) << 8 | Int(data[4])
        let count = Int(data[5])
        guard data[0] == 8 else { return .failure(.notBaseline) }
        guard count == 1 || count == 3, data.count == 6 + 3 * count, height > 0, width > 0 else {
            return .failure(.broken(at))
        }
        guard height <= maxEdge, width <= maxEdge else { return .failure(.tooLarge) }
        let ids = Set((0..<count).map { data[6 + 3 * $0] })
        guard ids.count == count else { return .failure(.broken(at)) }
        return .success(ids)
    }

    private static func checkScanHeader(_ data: [UInt8], frame: Set<UInt8>, at: Int) -> PhotoRefused? {
        guard let first = data.first, data.count == 1 + 2 * Int(first) + 3 else { return .broken(at) }
        let count = Int(first)
        let ids = (0..<count).map { data[1 + 2 * $0] }
        guard Set(ids).count == count, Set(ids) == frame else { return .broken(at) }
        guard Array(data[(1 + 2 * count)...]) == [0, 63, 0] else { return .notBaseline }
        return nil
    }

    private static func checkScan(_ body: [UInt8], from start: Int) -> PhotoRefused? {
        var at = start
        while true {
            guard let found = body[at...].firstIndex(of: 0xFF), found + 1 < body.count else { return .cutShort }
            let following = body[found + 1]
            if following == 0 || (0xD0...0xD7).contains(following) {
                at = found + 2
            } else if following == eoi {
                return found + 2 == body.count ? nil : .afterEnd
            } else if following == sos {
                return .twoScans
            } else {
                return .broken(found)
            }
        }
    }
}

extension PhotoRefused {
    static let notAJPEG = PhotoRefused(words: "not a JPEG")
    static let notBaseline = PhotoRefused(words: "the photo is not a baseline JPEG")
    static let tooLarge = PhotoRefused(words: "the photo is larger than \(PhotoSegments.maxEdge) pixels")
    static let cutShort = PhotoRefused(words: "the photo is cut short")
    static let afterEnd = PhotoRefused(words: "the photo has bytes after its end")
    static let twoScans = PhotoRefused(words: "the photo has more than one scan")

    static func metadata(_ marker: UInt8) -> PhotoRefused {
        let name = marker == 0xFE ? "COM" : "APP\(marker - 0xE0)"
        return PhotoRefused(words: "the photo carries metadata (\(name))")
    }

    static func broken(_ at: Int) -> PhotoRefused {
        PhotoRefused(words: "the photo's structure is broken at byte \(at)")
    }
}
