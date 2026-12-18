// ABOUTME: Reads a generated stream: its manifest and its Annex B bytes split into one access unit per frame.
// ABOUTME: Splits each access unit into NAL units on 3- and 4-byte start codes, refusing a malformed stream loudly.
import Foundation

struct FrameRecord: Decodable {
    /// The frame's index in the generator's sequence, the value its marker carries.
    let index: Int
    let offset: Int
    let length: Int
    let keyframe: Bool
    let encodeMs: Double
}

/// Where a stream's size changes: from `frame` on, its pictures are `width` by `height`.
struct SizeChange: Decodable {
    let frame: Int
    let width: Int
    let height: Int
}

struct Manifest: Decodable {
    let name: String
    let workload: String
    let width: Int
    let height: Int
    let fps: Int
    let targetBitrate: Int
    let achievedBitrate: Int
    let profileIdc: Int
    let levelIdc: Int
    let markerIndexBits: Int
    let markerCheckBits: Int
    let markerBlock: Int
    let frames: [FrameRecord]
    /// Set only for a stream whose size changes mid-stream.
    let sizeChange: SizeChange?
}

/// One NAL unit's bytes, without its start code, emulation-prevention bytes kept: VideoToolbox wants them.
struct NALUnit {
    let bytes: Data
    var type: UInt8 { bytes[bytes.startIndex] & 0x1F }
}

enum StreamError: Error, CustomStringConvertible {
    case noStartCode(frame: Int)
    case emptyUnit(frame: Int, at: Int)
    case outOfBounds(frame: Int, offset: Int, length: Int, size: Int)

    var description: String {
        switch self {
        case .noStartCode(let frame): return "frame \(frame) does not begin with a start code"
        case .emptyUnit(let frame, let at): return "frame \(frame) holds an empty NAL unit at byte \(at)"
        case .outOfBounds(let frame, let offset, let length, let size):
            return "frame \(frame) at \(offset)+\(length) runs past the stream's \(size) bytes"
        }
    }
}

/// Splits one access unit of Annex B on its start codes. A 4-byte start code is a zero byte and a 3-byte one, so
/// the zero bytes before any 3-byte start code belong to no unit (trailing_zero_8bits) and are dropped.
func splitAnnexB(_ unit: Data, frame: Int) throws -> [NALUnit] {
    let bytes = [UInt8](unit)
    var starts: [(code: Int, payload: Int)] = []
    var index = 0
    while index + 2 < bytes.count {
        if bytes[index] == 0, bytes[index + 1] == 0, bytes[index + 2] == 1 {
            starts.append((index, index + 3))
            index += 3
        } else {
            index += 1
        }
    }
    guard let first = starts.first, bytes[0..<first.code].allSatisfy({ $0 == 0 }) else {
        throw StreamError.noStartCode(frame: frame)
    }
    var units: [NALUnit] = []
    for (position, start) in starts.enumerated() {
        var end = position + 1 < starts.count ? starts[position + 1].code : bytes.count
        while end > start.payload, bytes[end - 1] == 0 { end -= 1 }
        guard end > start.payload else { throw StreamError.emptyUnit(frame: frame, at: start.code) }
        units.append(NALUnit(bytes: Data(bytes[start.payload..<end])))
    }
    return units
}

struct StreamFile {
    let manifest: Manifest
    /// Each frame's NAL units, in decode order.
    let frames: [[NALUnit]]
    let bytes: Int

    init(name: String, folder: URL) throws {
        manifest = try JSONDecoder().decode(Manifest.self, from: Data(contentsOf: folder.appendingPathComponent("\(name).json")))
        let data = try Data(contentsOf: folder.appendingPathComponent("\(name).h264"))
        bytes = data.count
        frames = try manifest.frames.enumerated().map { index, record in
            guard record.offset >= 0, record.length > 0, record.offset + record.length <= data.count else {
                throw StreamError.outOfBounds(frame: index, offset: record.offset, length: record.length, size: data.count)
            }
            return try splitAnnexB(data.subdata(in: record.offset..<record.offset + record.length), frame: index)
        }
    }
}
