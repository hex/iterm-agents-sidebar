// ABOUTME: Decodes H.264 access units with a VTDecompressionSession and reads each frame's index marker.
// ABOUTME: Remakes the session when a keyframe's parameter sets describe a format it cannot take.
import CoreMedia
import CoreVideo
import Foundation
import QuartzCore
import VideoToolbox

enum DecodeError: Error, CustomStringConvertible {
    case noParameterSets(frame: Int)
    case formatDescription(OSStatus, frame: Int)
    case session(OSStatus)
    case blockBuffer(OSStatus, frame: Int)
    case sampleBuffer(OSStatus, frame: Int)

    var description: String {
        switch self {
        case .noParameterSets(let frame): return "frame \(frame) is a slice with no SPS and PPS before it"
        case .formatDescription(let status, let frame): return "format description failed (\(status)) at frame \(frame)"
        case .session(let status): return "VTDecompressionSessionCreate failed (\(status))"
        case .blockBuffer(let status, let frame): return "block buffer failed (\(status)) at frame \(frame)"
        case .sampleBuffer(let status, let frame): return "sample buffer failed (\(status)) at frame \(frame)"
        }
    }
}

/// What one frame's decode gave.
struct Decoded {
    let index: Int
    let status: OSStatus
    let dropped: Bool
    let image: CVImageBuffer?
    let submitted: CFTimeInterval
    let output: CFTimeInterval
}

/// Wraps access units as CMSampleBuffers in AVCC form (4-byte lengths) under the current format description.
final class SampleMaker {
    private(set) var format: CMVideoFormatDescription?
    private(set) var formatChanged = false

    func sample(for units: [NALUnit], index: Int, fps: Int) throws -> CMSampleBuffer {
        formatChanged = false
        let sps = units.first { $0.type == 7 }
        let pps = units.first { $0.type == 8 }
        if let sps, let pps {
            var description: CMFormatDescription?
            let status = sps.bytes.withUnsafeBytes { spsBytes in
                pps.bytes.withUnsafeBytes { ppsBytes in
                    let pointers = [spsBytes.bindMemory(to: UInt8.self).baseAddress!, ppsBytes.bindMemory(to: UInt8.self).baseAddress!]
                    let sizes = [sps.bytes.count, pps.bytes.count]
                    return CMVideoFormatDescriptionCreateFromH264ParameterSets(
                        allocator: nil, parameterSetCount: 2, parameterSetPointers: pointers, parameterSetSizes: sizes,
                        nalUnitHeaderLength: 4, formatDescriptionOut: &description)
                }
            }
            guard status == noErr, let description else { throw DecodeError.formatDescription(status, frame: index) }
            formatChanged = format.map { !CMFormatDescriptionEqual($0, otherFormatDescription: description) } ?? true
            format = description
        }
        guard let format else { throw DecodeError.noParameterSets(frame: index) }
        // Slices and SEI go to the decoder; parameter sets travel in the format description, delimiters nowhere.
        var avcc = Data()
        for unit in units where ![7, 8, 9].contains(unit.type) {
            var length = UInt32(unit.bytes.count).bigEndian
            avcc.append(Data(bytes: &length, count: 4))
            avcc.append(unit.bytes)
        }
        var block: CMBlockBuffer?
        var status = CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil, blockLength: avcc.count,
                                                        blockAllocator: nil, customBlockSource: nil, offsetToData: 0,
                                                        dataLength: avcc.count, flags: 0, blockBufferOut: &block)
        guard status == noErr, let block else { throw DecodeError.blockBuffer(status, frame: index) }
        status = avcc.withUnsafeBytes { CMBlockBufferReplaceDataBytes(with: $0.baseAddress!, blockBuffer: block, offsetIntoDestination: 0, dataLength: avcc.count) }
        guard status == noErr else { throw DecodeError.blockBuffer(status, frame: index) }
        var timing = CMSampleTimingInfo(duration: CMTime(value: 1, timescale: CMTimeScale(fps)),
                                        presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: CMTimeScale(fps)),
                                        decodeTimeStamp: .invalid)
        var size = avcc.count
        var sample: CMSampleBuffer?
        status = CMSampleBufferCreateReady(allocator: nil, dataBuffer: block, formatDescription: format, sampleCount: 1,
                                           sampleTimingEntryCount: 1, sampleTimingArray: &timing, sampleSizeEntryCount: 1,
                                           sampleSizeArray: &size, sampleBufferOut: &sample)
        guard status == noErr, let sample else { throw DecodeError.sampleBuffer(status, frame: index) }
        return sample
    }
}

final class Decoder {
    private var session: VTDecompressionSession?
    private let maker = SampleMaker()
    private(set) var sessionsMade = 0
    /// The time each session took to make, in ms: kept apart from the frame's decode time, which starts after it.
    private(set) var sessionCreateMs: [Double] = []

    deinit { invalidate() }

    func invalidate() {
        if let session { VTDecompressionSessionInvalidate(session) }
        session = nil
    }

    /// Decodes one access unit and waits for its frame, so the time from submit to output is this frame's alone.
    func decode(_ units: [NALUnit], index: Int, fps: Int) throws -> Decoded {
        let sample = try maker.sample(for: units, index: index, fps: fps)
        if session == nil || (maker.formatChanged && !VTDecompressionSessionCanAcceptFormatDescription(session!, formatDescription: maker.format!)) {
            invalidate()
            let attributes = [kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                              kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
            var made: VTDecompressionSession?
            let began = CACurrentMediaTime()
            let status = VTDecompressionSessionCreate(allocator: nil, formatDescription: maker.format!, decoderSpecification: nil,
                                                      imageBufferAttributes: attributes, outputCallback: nil, decompressionSessionOut: &made)
            guard status == noErr, let made else { throw DecodeError.session(status) }
            sessionCreateMs.append((CACurrentMediaTime() - began) * 1000)
            session = made
            sessionsMade += 1
        }
        var result: Decoded?
        let submitted = CACurrentMediaTime()
        let status = VTDecompressionSessionDecodeFrame(session!, sampleBuffer: sample, flags: [], infoFlagsOut: nil) { status, info, image, _, _ in
            result = Decoded(index: index, status: status, dropped: info.contains(.frameDropped), image: image,
                             submitted: submitted, output: CACurrentMediaTime())
        }
        // Synchronous decode: the handler has run when DecodeFrame returns, unless the call itself failed.
        return result ?? Decoded(index: index, status: status, dropped: false, image: nil, submitted: submitted, output: CACurrentMediaTime())
    }
}

/// What a picture's marker says: a frame's index when its check matches, corrupt when every block reads but the
/// check does not match the index (blocks from two frames mixed), unread when a block is neither black nor white.
enum MarkerRead: Equatable {
    case index(Int)
    case corrupt
    case unread
}

/// The check the generator draws beside an index (its `Marker.check`): the low bits of SplitMix64 seeded with it.
func markerCheck(_ index: Int, bits: Int) -> Int {
    var z = UInt64(index) &+ 0x9E37_79B9_7F4A_7C15
    z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
    z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
    return Int((z ^ (z >> 31)) & (1 << UInt64(bits) - 1))
}

/// The pixel formats readBlocks addresses: luma of 4:2:0 biplanar frames (what the decoder gives), or BGRA.
private let addressableFormats: Set<OSType> = [kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                                               kCVPixelFormatType_420YpCbCr8BiPlanarFullRange, kCVPixelFormatType_32BGRA]

/// A pixel format as its four characters, as CoreVideo names them ('420v', '&8v0').
func fourCharacters(_ format: OSType) -> String {
    String([24, 16, 8, 0].map { Character(Unicode.Scalar(UInt8(truncatingIfNeeded: format >> $0))) })
}

/// Copies a picture in a format readBlocks cannot address into a 420v one of the same size: on the iPhone the display
/// layer shows its picture lossless-compressed ('&8v0'), which has no plane to read. A format VideoToolbox cannot
/// convert stops the app, naming the format.
private final class BiplanarCopier {
    static let shared = BiplanarCopier()
    private var session: VTPixelTransferSession?
    /// Reused while the size stays: the reader is done with one copy before it asks for the next.
    private var target: CVPixelBuffer?

    func copy(of image: CVPixelBuffer) -> CVPixelBuffer {
        let format = fourCharacters(CVPixelBufferGetPixelFormatType(image))
        if session == nil {
            var made: VTPixelTransferSession?
            let status = VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &made)
            guard status == noErr, let made else {
                fatalError("readMarker: cannot read pixel format '\(format)': VTPixelTransferSessionCreate failed (\(status))")
            }
            session = made
        }
        let width = CVPixelBufferGetWidth(image), height = CVPixelBufferGetHeight(image)
        if target.map({ CVPixelBufferGetWidth($0) != width || CVPixelBufferGetHeight($0) != height }) ?? true {
            var made: CVPixelBuffer?
            let attributes = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
            let status = CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, attributes, &made)
            guard status == kCVReturnSuccess, let made else {
                fatalError("readMarker: cannot read pixel format '\(format)': no 420v picture \(width)x\(height) to copy it into (\(status))")
            }
            target = made
        }
        let status = VTPixelTransferSessionTransferImage(session!, from: image, to: target!)
        guard status == noErr else {
            fatalError("readMarker: cannot read pixel format '\(format)': VideoToolbox could not convert it to 420v (\(status))")
        }
        return target!
    }
}

/// Reads the frame index and its check, which the generator drew as blocks in the top strip; a picture in a format
/// readBlocks cannot address is read from a 420v copy.
func readMarker(_ image: CVImageBuffer, manifest: Manifest) -> MarkerRead {
    let readable = addressableFormats.contains(CVPixelBufferGetPixelFormatType(image)) ? image : BiplanarCopier.shared.copy(of: image)
    guard let code = readBlocks(readable, bits: manifest.markerIndexBits + manifest.markerCheckBits, block: manifest.markerBlock) else {
        return .unread
    }
    let index = code & (1 << manifest.markerIndexBits - 1)
    return code >> manifest.markerIndexBits == markerCheck(index, bits: manifest.markerCheckBits) ? .index(index) : .corrupt
}

/// The blocks of the top strip as bits, from the luma plane; nil when a block is neither clearly black nor clearly
/// white.
private func readBlocks(_ image: CVImageBuffer, bits: Int, block: Int) -> Int? {
    precondition(bits * block <= CVPixelBufferGetWidth(image), "\(bits) marker blocks do not fit a picture \(CVPixelBufferGetWidth(image)) wide")
    CVPixelBufferLockBaseAddress(image, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(image, .readOnly) }
    // Luma of 4:2:0 biplanar frames (what the decoder gives), or the green byte of BGRA (what a layer may show):
    // either reads black and white blocks alike.
    let base: UnsafePointer<UInt8>
    let stride: Int
    let pixelBytes: Int
    let green: Int
    switch CVPixelBufferGetPixelFormatType(image) {
    case kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, kCVPixelFormatType_420YpCbCr8BiPlanarFullRange:
        base = UnsafePointer(CVPixelBufferGetBaseAddressOfPlane(image, 0)!.assumingMemoryBound(to: UInt8.self))
        stride = CVPixelBufferGetBytesPerRowOfPlane(image, 0)
        pixelBytes = 1
        green = 0
    case kCVPixelFormatType_32BGRA:
        base = UnsafePointer(CVPixelBufferGetBaseAddress(image)!.assumingMemoryBound(to: UInt8.self))
        stride = CVPixelBufferGetBytesPerRow(image)
        pixelBytes = 4
        green = 1
    case let other:
        fatalError("readBlocks: pixel format '\(fourCharacters(other))' is neither 420v, 420f nor BGRA")
    }
    var value = 0
    for bit in 0..<bits {
        var sum = 0
        let centreX = bit * block + block / 2
        let centreY = block / 2
        for y in (centreY - 4)..<(centreY + 4) {
            for x in (centreX - 4)..<(centreX + 4) { sum += Int(base[y * stride + x * pixelBytes + green]) }
        }
        let mean = sum / 64
        // Black and white are 16 and 235 in video range, 0 and 255 in full range and BGRA: these split both.
        if mean > 170 { value |= 1 << bit } else if mean > 80 { return nil }
    }
    return value
}
