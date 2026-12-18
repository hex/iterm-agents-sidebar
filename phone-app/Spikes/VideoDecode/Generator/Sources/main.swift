// ABOUTME: Draws terminal-like text frames and encodes them with VideoToolbox's hardware H.264 encoder.
// ABOUTME: Writes each stream as an Annex B elementary stream plus a JSON manifest the iOS spike reads.
import CoreGraphics
import CoreMedia
import CoreText
import CoreVideo
import Foundation
import VideoToolbox

// MARK: - What is generated

/// A size change mid-stream, as a phone's new screen brings (decision 4 of the phone video design): from `frame` on,
/// a new compression session encodes the same source at `width` by `height`, its first frame a keyframe with new
/// parameter sets.
struct SizeChange: Codable {
    let frame: Int
    let width: Int
    let height: Int
}

/// One stream's shape: the pixel size the Mac would capture, the size it is encoded at, and §7's bitrate.
struct Size {
    let name: String
    let sourceWidth: Int
    let sourceHeight: Int
    let width: Int
    let height: Int
    let scale: CGFloat
    let bitrate: Int
    var change: SizeChange? = nil
}

/// How the text changes from frame to frame.
enum Workload: String, CaseIterable {
    /// Text unchanged; only the top strip (the frame marker, standing in for a status bar graph) changes.
    case idle
    /// Output arriving: the text scrolls up one line every third frame (20 lines a second at 60 fps).
    case stream
    /// Every frame a different full screen of text, as a fast `cat` or a TUI redraw: the worst case.
    case flood
}

let sizes = [
    // A pane of 800 x 500 points on a Retina display, at §7's pane bitrate.
    Size(name: "pane", sourceWidth: 1600, sourceHeight: 1000, width: 1600, height: 1000, scale: 2, bitrate: 342_000),
    // The same pane scaled on the Mac to about an iPhone's pixel width before encoding.
    Size(name: "pane-phone", sourceWidth: 1600, sourceHeight: 1000, width: 1180, height: 738, scale: 2, bitrate: 342_000),
    // A full-width window on a 14-inch Retina display, at §7's window bitrate.
    Size(name: "window", sourceWidth: 3024, sourceHeight: 1890, width: 3024, height: 1890, scale: 2, bitrate: 826_000),
    // A tall pane at the design's largest portrait encode size, 1890 x 3024; made only when SIZES names it.
    Size(name: "pane-tall", sourceWidth: 1890, sourceHeight: 3024, width: 1890, height: 3024, scale: 2, bitrate: 342_000),
    // A wide pane at the design's largest landscape encode size, 3024 x 1890, at the pane's bitrate; only when named.
    Size(name: "pane-wide", sourceWidth: 3024, sourceHeight: 1890, width: 3024, height: 1890, scale: 2, bitrate: 342_000),
    // The 1600 x 1000 pane until frame 300, then the same pane scaled to 1180 x 738 by a new session; only when named.
    Size(name: "pane-switch", sourceWidth: 1600, sourceHeight: 1000, width: 1600, height: 1000, scale: 2, bitrate: 342_000,
         change: SizeChange(frame: 300, width: 1180, height: 738)),
]

/// SIZES picks the sizes by name, comma-separated; by default the first three, the streams the app plays.
let chosenSizes: [Size] = ProcessInfo.processInfo.environment["SIZES"].map { text -> [Size] in
    text.split(separator: ",").map { name in
        guard let size = sizes.first(where: { $0.name == name }) else {
            fatalError("SIZES names \(name), which is none of \(sizes.map(\.name))")
        }
        return size
    }
} ?? Array(sizes.prefix(3))

/// WORKLOADS picks the workloads by name, comma-separated; by default all three.
let chosenWorkloads: [Workload] = ProcessInfo.processInfo.environment["WORKLOADS"].map { text -> [Workload] in
    text.split(separator: ",").map { name in
        guard let workload = Workload(rawValue: String(name)) else {
            fatalError("WORKLOADS names \(name), which is none of \(Workload.allCases.map(\.rawValue))")
        }
        return workload
    }
} ?? Workload.allCases

/// FPS sets the frame rate (60 by default).
let fps = ProcessInfo.processInfo.environment["FPS"].map { text -> Int in
    guard let value = Int(text), value > 0 else { fatalError("FPS must be a whole number above 0, not \(text)") }
    return value
} ?? 60
/// SECONDS sets each stream's length (10 by default); every frame index must fit the marker.
let seconds = ProcessInfo.processInfo.environment["SECONDS"].map { text -> Int in
    guard let value = Int(text), value > 0 else { fatalError("SECONDS must be a whole number above 0, not \(text)") }
    return value
} ?? 10
let frameCount = fps * seconds
/// KEYFRAME_PERIOD forces a keyframe every that many whole seconds, as a regular period would; without it, one
/// keyframe is forced halfway, as a new viewer or a decoder that lost its place would ask for.
let keyframePeriod = ProcessInfo.processInfo.environment["KEYFRAME_PERIOD"].map { text -> Int in
    guard let value = Int(text), value > 0 else { fatalError("KEYFRAME_PERIOD must be a whole number above 0, not \(text)") }
    return value
}
/// The frames forced to be keyframes, the first frame's own aside.
let forcedKeyframes: [Int] = keyframePeriod.map { period in
    Array(stride(from: period * fps, to: frameCount, by: period * fps))
} ?? [frameCount / 2]
/// STILL_KEYFRAMES=n: after the last frame the pane goes still, nothing reaches the encoder, and every 2 s, n times,
/// the last frame's buffer is given again with ForceKeyFrame, as the helper encodes the buffer it kept for a phone
/// waiting on a still pane (decisions 2 and 3). Their sizes are printed and kept out of the stream and its rates.
let stillKeyframes = ProcessInfo.processInfo.environment["STILL_KEYFRAMES"].map { text -> Int in
    guard let value = Int(text), value > 0 else { fatalError("STILL_KEYFRAMES must be a whole number above 0, not \(text)") }
    return value
} ?? 0
let stillGapSeconds = 2

// MARK: - The frame marker

/// The frame index and a check of it as 36 blocks in the top strip, white for 1 and black for 0, so the decoder can
/// check that every frame it shows is the one it should be, in order. The first 10 blocks are the index; the other
/// 26 are the low bits of a SplitMix64 hash of it, of which about half change from one frame to the next, so a
/// picture whose blocks mix two frames' markers almost never carries a check that matches its index blocks, and
/// reads as corrupt rather than as an earlier frame. The app computes the same hash (`markerCheck` in Decoder.swift).
enum Marker {
    static let indexBits = 10
    static let checkBits = 26
    static let bits = indexBits + checkBits
    static let block = 32
    static let stripHeight = 32

    static func check(_ index: Int) -> Int {
        var hash = SeededGenerator(seed: UInt64(index))
        return Int(hash.next() & (1 << UInt64(checkBits) - 1))
    }

    static func draw(_ index: Int, in context: CGContext, height: Int) {
        precondition(index < 1 << indexBits, "frame \(index) does not fit the marker's \(indexBits) index bits")
        precondition(bits * block <= context.width, "the marker's \(bits * block) pixels do not fit a frame \(context.width) wide")
        let code = index | check(index) << indexBits
        for bit in 0..<bits {
            let on = (code >> bit) & 1 == 1
            context.setFillColor(on ? CGColor(gray: 1, alpha: 1) : CGColor(gray: 0, alpha: 1))
            // CoreGraphics' origin is bottom left; the strip is the top of the frame.
            context.fill(CGRect(x: bit * block, y: height - stripHeight, width: block, height: stripHeight))
        }
    }
}

// MARK: - Terminal-like text

/// SplitMix64: the same seed gives the same text on every run and every Mac, so runs can be repeated.
struct SeededGenerator: RandomNumberGenerator {
    private var state: UInt64
    init(seed: UInt64) { state = seed }
    mutating func next() -> UInt64 {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}

/// Lines that look like an agent's terminal: a prompt, tool calls, test output, code. Generic words only.
struct TextSource {
    private var generator: SeededGenerator
    private var counter = 0
    private let words = ["session", "worker", "queue", "render", "frame", "buffer", "socket", "request", "parse",
                         "handler", "result", "config", "update", "status", "record", "stream", "decode", "layout"]

    init(seed: UInt64) { generator = SeededGenerator(seed: seed) }

    private mutating func word() -> String { words.randomElement(using: &generator)! }

    mutating func line(columns: Int) -> (String, CGColor) {
        counter += 1
        let pick = counter % 7
        var text: String
        var colour = CGColor(red: 0.85, green: 0.85, blue: 0.85, alpha: 1)
        switch pick {
        case 0:
            text = "❯ run tests --filter \(word())_\(counter)"
            colour = CGColor(red: 0.55, green: 0.8, blue: 1, alpha: 1)
        case 1:
            text = "  ⎿  tests/test_\(word()).py::test_\(word())_\(counter) PASSED"
            colour = CGColor(red: 0.5, green: 0.9, blue: 0.5, alpha: 1)
        case 2:
            text = "  func \(word())\(counter)(_ value: Int) -> \(word().capitalized) {"
        case 3:
            text = "      let \(word()) = try await \(word()).next(after: \(counter))"
        case 4:
            text = "⏺ Update(\(word())/\(word()).swift) · +\(counter % 40) −\(counter % 13)"
            colour = CGColor(red: 1, green: 0.75, blue: 0.45, alpha: 1)
        case 5:
            text = "  [\(String(format: "%05d", counter))] \(word()) \(word()) took \(counter % 997) ms"
            colour = CGColor(red: 0.7, green: 0.7, blue: 0.7, alpha: 1)
        default:
            text = String((0..<min(columns, 120)).map { _ in "abcdefghijklmnopqrstuvwxyz _-./{}()=".randomElement(using: &generator)! })
        }
        if text.count > columns { text = String(text.prefix(columns)) }
        return (text, colour)
    }
}

/// Draws lines of monospaced text into a bitmap of the source size.
struct TextPainter {
    let size: Size
    let font: CTFont
    let lineHeight: CGFloat
    let columns: Int
    let rows: Int

    init(size: Size) {
        self.size = size
        font = CTFontCreateWithName("Menlo" as CFString, 12 * size.scale, nil)
        lineHeight = ceil(CTFontGetAscent(font) + CTFontGetDescent(font) + CTFontGetLeading(font) + 2 * size.scale)
        let advance = 7.2 * size.scale
        columns = Int(CGFloat(size.sourceWidth - 20) / advance)
        rows = Int(CGFloat(size.sourceHeight - Marker.stripHeight) / lineHeight)
    }

    func context(width: Int, height: Int) -> CGContext {
        CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                  space: CGColorSpace(name: CGColorSpace.sRGB)!,
                  bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
    }

    /// An image `lines.count` lines tall holding every line, top to bottom.
    func page(_ lines: [(String, CGColor)]) -> CGImage {
        let height = Int(lineHeight) * lines.count
        let context = context(width: size.sourceWidth, height: height)
        context.setFillColor(CGColor(red: 0.08, green: 0.09, blue: 0.11, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: size.sourceWidth, height: height))
        for (row, line) in lines.enumerated() {
            let attributed = NSAttributedString(string: line.0, attributes: [
                kCTFontAttributeName as NSAttributedString.Key: font,
                kCTForegroundColorAttributeName as NSAttributedString.Key: line.1,
            ])
            let ctLine = CTLineCreateWithAttributedString(attributed)
            context.textPosition = CGPoint(x: 10, y: CGFloat(height) - CGFloat(row + 1) * lineHeight + CTFontGetDescent(font) + size.scale)
            CTLineDraw(ctLine, context)
        }
        return context.makeImage()!
    }
}

/// Every frame of one workload, drawn on demand at the source size.
struct Scene {
    let painter: TextPainter
    let workload: Workload
    let tall: CGImage
    let pages: [CGImage]

    init(size: Size, workload: Workload, seed: UInt64) {
        let painter = TextPainter(size: size)
        var source = TextSource(seed: seed)
        let rowsShown = painter.rows
        let scrolledLines = frameCount / 3 + rowsShown
        tall = painter.page((0..<scrolledLines).map { _ in source.line(columns: painter.columns) })
        pages = workload == .flood
            ? (0..<24).map { _ in painter.page((0..<rowsShown).map { _ in source.line(columns: painter.columns) }) }
            : []
        self.painter = painter
        self.workload = workload
    }

    /// Draws frame `index` of the text area, below the top strip, into `context` of the source size.
    func draw(_ index: Int, into context: CGContext) {
        let size = painter.size
        let area = CGRect(x: 0, y: 0, width: size.sourceWidth, height: size.sourceHeight - Marker.stripHeight)
        context.setFillColor(CGColor(red: 0.08, green: 0.09, blue: 0.11, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: size.sourceWidth, height: size.sourceHeight))
        switch workload {
        case .idle:
            drawSlice(of: tall, fromLine: 0, in: area, context: context)
        case .stream:
            drawSlice(of: tall, fromLine: index / 3, in: area, context: context)
        case .flood:
            // A pseudo-random page per frame, never the same twice in a row.
            context.draw(pages[(index * 7) % pages.count], in: CGRect(x: 0, y: area.height - CGFloat(pages[0].height),
                                                                         width: CGFloat(pages[0].width), height: CGFloat(pages[0].height)))
        }
    }

    private func drawSlice(of image: CGImage, fromLine line: Int, in area: CGRect, context: CGContext) {
        let top = CGFloat(line) * painter.lineHeight
        let slice = image.cropping(to: CGRect(x: 0, y: top, width: CGFloat(image.width), height: min(area.height, CGFloat(image.height) - top)))!
        context.draw(slice, in: CGRect(x: 0, y: area.height - CGFloat(slice.height), width: CGFloat(slice.width), height: CGFloat(slice.height)))
    }
}

// MARK: - Encoding

struct FrameRecord: Codable {
    /// The frame's index in the sequence drawn, which its marker carries; frames an encoder dropped leave gaps.
    let index: Int
    let offset: Int
    let length: Int
    let keyframe: Bool
    let encodeMs: Double
}

struct Manifest: Codable {
    let name: String
    let workload: String
    let width: Int
    let height: Int
    let sourceWidth: Int
    let sourceHeight: Int
    let fps: Int
    let targetBitrate: Int
    let achievedBitrate: Int
    let profileIdc: Int
    let levelIdc: Int
    let markerIndexBits: Int
    let markerCheckBits: Int
    let markerBlock: Int
    let frames: [FrameRecord]
    /// The generator's own CPU outside drawing, as a share of a core; the hardware encoder runs in VTEncoderXPCService.
    let callerCpuPercent: Double
    let encodeMsMedian: Double
    let encodeMsMax: Double
    let firstKeyframeBytes: Int
    let forcedKeyframeBytes: Int
    let seed: UInt64
    /// DataRateLimits as a multiple of the target over one second, when the stream was made under it.
    let rateLimitFactor: Double?
    /// Set only for a stream whose size changes mid-stream.
    let sizeChange: SizeChange?
    /// The keyframes of the buffer kept on a still pane (STILL_KEYFRAMES), in bytes; they are not in the stream.
    let stillKeyframeBytes: [Int]
}

final class Encoder {
    private var session: VTCompressionSession!
    private let lock = NSLock()
    private var stream = Data()
    private var records: [Int: FrameRecord] = [:]
    private var submitted: [Int: CFAbsoluteTime] = [:]
    private(set) var sps = Data()
    private(set) var failures: [String] = []

    init(width: Int, height: Int, bitrate: Int, rateLimitFactor: Double?) {
        let specification = [kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder: true] as CFDictionary
        let status = VTCompressionSessionCreate(allocator: nil, width: Int32(width), height: Int32(height),
                                                codecType: kCMVideoCodecType_H264, encoderSpecification: specification,
                                                imageBufferAttributes: nil, compressedDataAllocator: nil,
                                                outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        precondition(status == noErr, "VTCompressionSessionCreate failed: \(status) at \(width)x\(height)")
        set(kVTCompressionPropertyKey_RealTime, kCFBooleanTrue)
        set(kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel)
        set(kVTCompressionPropertyKey_AverageBitRate, bitrate as CFNumber)
        set(kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse)
        set(kVTCompressionPropertyKey_ExpectedFrameRate, fps as CFNumber)
        set(kVTCompressionPropertyKey_MaxKeyFrameInterval, 100_000 as CFNumber)
        if let rateLimitFactor {
            // At most factor times the target's bytes in any one second.
            set(kVTCompressionPropertyKey_DataRateLimits, [Int(Double(bitrate) * rateLimitFactor / 8), 1] as CFArray)
        }
        VTCompressionSessionPrepareToEncodeFrames(session)
    }

    private func set(_ key: CFString, _ value: CFTypeRef) {
        let status = VTSessionSetProperty(session, key: key, value: value)
        precondition(status == noErr, "VTSessionSetProperty \(key) failed: \(status)")
    }

    func encode(_ buffer: CVPixelBuffer, index: Int, forceKeyframe: Bool) {
        let options = forceKeyframe ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil
        lock.lock(); submitted[index] = CFAbsoluteTimeGetCurrent(); lock.unlock()
        let status = VTCompressionSessionEncodeFrame(session, imageBuffer: buffer,
                                                     presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: CMTimeScale(fps)),
                                                     duration: CMTime(value: 1, timescale: CMTimeScale(fps)),
                                                     frameProperties: options, infoFlagsOut: nil) { [self] status, _, sample in
            self.received(status: status, sample: sample, index: index)
        }
        precondition(status == noErr, "VTCompressionSessionEncodeFrame failed: \(status) at frame \(index)")
    }

    /// The stream and its frames in order, each with its index; with `allowDrops`, frames the encoder dropped are
    /// missing from both.
    func finish(allowDrops: Bool) -> (Data, [(index: Int, record: FrameRecord)]) {
        VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid)
        VTCompressionSessionInvalidate(session)
        lock.lock(); defer { lock.unlock() }
        precondition(failures.isEmpty, "encoder failures: \(failures)")
        precondition(allowDrops || records.count == submitted.count, "encoded \(records.count) of \(submitted.count) frames")
        return (stream, records.keys.sorted().map { ($0, records[$0]!) })
    }

    private func received(status: OSStatus, sample: CMSampleBuffer?, index: Int) {
        let done = CFAbsoluteTimeGetCurrent()
        lock.lock(); defer { lock.unlock() }
        // An encoder under DataRateLimits may drop a frame: no sample, status noErr.
        if status == noErr && sample == nil { return }
        guard status == noErr, let sample else {
            failures.append("frame \(index): status \(status), sample \(sample == nil ? "missing" : "present")")
            return
        }
        let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
        let keyframe = !(attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool ?? false)
        let offset = stream.count
        let fourByte: [UInt8] = [0, 0, 0, 1]
        let threeByte: [UInt8] = [0, 0, 1]
        if keyframe {
            // Parameter sets with 4-byte start codes, slices with 3-byte ones: both are legal Annex B, and the
            // decoder's splitter must take the mix.
            let format = CMSampleBufferGetFormatDescription(sample)!
            for parameterIndex in 0..<2 {
                var pointer: UnsafePointer<UInt8>?
                var length = 0
                let found = CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: parameterIndex,
                                                                               parameterSetPointerOut: &pointer, parameterSetSizeOut: &length,
                                                                               parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil)
                precondition(found == noErr, "parameter set \(parameterIndex) missing at frame \(index)")
                stream.append(contentsOf: fourByte)
                stream.append(pointer!, count: length)
                if parameterIndex == 0 { sps = Data(bytes: pointer!, count: length) }
            }
        }
        let block = CMSampleBufferGetDataBuffer(sample)!
        var total = 0
        var base: UnsafeMutablePointer<CChar>?
        precondition(CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &total, dataPointerOut: &base) == noErr)
        var cursor = 0
        while cursor < total {
            let length = base!.advanced(by: cursor).withMemoryRebound(to: UInt8.self, capacity: 4) { bytes in
                Int(bytes[0]) << 24 | Int(bytes[1]) << 16 | Int(bytes[2]) << 8 | Int(bytes[3])
            }
            stream.append(contentsOf: threeByte)
            base!.advanced(by: cursor + 4).withMemoryRebound(to: UInt8.self, capacity: length) { stream.append($0, count: length) }
            cursor += 4 + length
        }
        records[index] = FrameRecord(index: index, offset: offset, length: stream.count - offset, keyframe: keyframe,
                                     encodeMs: (done - submitted[index]!) * 1000)
    }
}

func pixelBuffer(width: Int, height: Int) -> CVPixelBuffer {
    var buffer: CVPixelBuffer?
    let attributes = [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary
    let status = CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_32BGRA, attributes, &buffer)
    precondition(status == kCVReturnSuccess, "CVPixelBufferCreate failed: \(status)")
    return buffer!
}

func cpuSeconds() -> Double {
    var usage = rusage()
    getrusage(RUSAGE_SELF, &usage)
    return Double(usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) + Double(usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1e6
}

// MARK: - Main

let arguments = CommandLine.arguments
guard arguments.count == 2 else {
    FileHandle.standardError.write("usage: generate-streams <output folder>\n".data(using: .utf8)!)
    exit(2)
}
let output = URL(fileURLWithPath: arguments[1], isDirectory: true)
try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
/// RATE_LIMIT_FACTOR=2 sets DataRateLimits at twice each size's target; the encoder may then drop frames, which
/// the manifest's frame indices show and the app's marker check follows.
let rateLimitFactor = ProcessInfo.processInfo.environment["RATE_LIMIT_FACTOR"].map { text -> Double in
    guard let factor = Double(text), factor > 0 else { fatalError("RATE_LIMIT_FACTOR must be a positive number, not \(text)") }
    return factor
}
/// BITRATE=<bits/s> sets every stream's AverageBitRate target in place of its size's own (342,000 for a pane,
/// 826,000 for the window); without it each size keeps its own.
let bitrateOverride = ProcessInfo.processInfo.environment["BITRATE"].map { text -> Int in
    guard let value = Int(text), value > 0 else { fatalError("BITRATE must be a whole number of bits a second above 0, not \(text)") }
    return value
}
/// SEED picks the text; the same seed draws the same frames.
let seed = ProcessInfo.processInfo.environment["SEED"].map { text -> UInt64 in
    guard let value = UInt64(text) else { fatalError("SEED must be a whole number, not \(text)") }
    return value
} ?? 1

/// Whether the hardware encoder takes each size at all, before anything is encoded.
func probeHardwareSizes() {
    let specification = [kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder: true] as CFDictionary
    for (width, height) in [(3024, 1890), (4096, 2304), (4098, 2304), (5120, 1000), (5120, 2880), (1000, 4096), (1000, 4098), (4096, 4096)] {
        var session: VTCompressionSession?
        let status = VTCompressionSessionCreate(allocator: nil, width: Int32(width), height: Int32(height),
                                                codecType: kCMVideoCodecType_H264, encoderSpecification: specification,
                                                imageBufferAttributes: nil, compressedDataAllocator: nil,
                                                outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        if let session { VTCompressionSessionInvalidate(session) }
        print("hardware H.264 session at \(width)x\(height): \(status == noErr ? "made" : "refused, status \(status)")")
    }
}

precondition(frameCount <= 1 << Marker.indexBits,
             "\(frameCount) frames (FPS \(fps) for \(seconds) s) do not fit the marker's \(Marker.indexBits) index bits")
probeHardwareSizes()
/// Each run adds its streams to the folder's streams.json, so runs at different settings can fill one folder.
let listURL = output.appendingPathComponent("streams.json")
var names: [String] = FileManager.default.fileExists(atPath: listURL.path)
    ? try JSONDecoder().decode([String].self, from: Data(contentsOf: listURL))
    : []
for size in chosenSizes {
    let sizeNumber = sizes.firstIndex { $0.name == size.name }!
    if let change = size.change {
        precondition(change.frame > 0 && change.frame < frameCount,
                     "\(size.name) changes size at frame \(change.frame), outside 1..<\(frameCount)")
    }
    for workload in chosenWorkloads {
        let workloadNumber = Workload.allCases.firstIndex(of: workload)!
        let name = "\(size.name)-\(workload.rawValue)"
        // Each stream its own text, the same for a given SEED.
        let scene = Scene(size: size, workload: workload, seed: seed &* 100 &+ UInt64(sizeNumber * 10 + workloadNumber))
        let bitrate = bitrateOverride ?? size.bitrate
        var width = size.width
        var height = size.height
        var encoder = Encoder(width: width, height: height, bitrate: bitrate, rateLimitFactor: rateLimitFactor)
        let source = scene.painter.context(width: size.sourceWidth, height: size.sourceHeight)
        var buffers = (0..<3).map { _ in pixelBuffer(width: width, height: height) }
        /// The stream before a size change, its frames, and its SPS, once the first session has finished.
        var beforeChange: (stream: Data, indexed: [(index: Int, record: FrameRecord)], sps: [UInt8])?
        let started = CFAbsoluteTimeGetCurrent()
        let startedCpu = cpuSeconds()
        var drawCpu = 0.0
        for frame in 0..<frameCount {
            if let change = size.change, frame == change.frame {
                let (stream, indexed) = encoder.finish(allowDrops: rateLimitFactor != nil)
                beforeChange = (stream, indexed, [UInt8](encoder.sps))
                width = change.width
                height = change.height
                encoder = Encoder(width: width, height: height, bitrate: bitrate, rateLimitFactor: rateLimitFactor)
                buffers = (0..<3).map { _ in pixelBuffer(width: width, height: height) }
            }
            // Real time, as a capture would deliver frames, so the encoder's rate control sees a live stream.
            let due = started + Double(frame) / Double(fps)
            let wait = due - CFAbsoluteTimeGetCurrent()
            if wait > 0 { usleep(useconds_t(wait * 1e6)) }
            let drawStart = cpuSeconds()
            scene.draw(frame, into: source)
            let image = source.makeImage()!
            let buffer = buffers[frame % buffers.count]
            CVPixelBufferLockBaseAddress(buffer, [])
            let target = CGContext(data: CVPixelBufferGetBaseAddress(buffer), width: width, height: height,
                                   bitsPerComponent: 8, bytesPerRow: CVPixelBufferGetBytesPerRow(buffer),
                                   space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                   bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
            target.interpolationQuality = .high
            target.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
            Marker.draw(frame, in: target, height: height)
            CVPixelBufferUnlockBaseAddress(buffer, [])
            drawCpu += cpuSeconds() - drawStart
            encoder.encode(buffer, index: frame, forceKeyframe: forcedKeyframes.contains(frame))
        }
        let wall = CFAbsoluteTimeGetCurrent() - started
        let callerCpu = (cpuSeconds() - startedCpu - drawCpu) / wall * 100
        // The pane goes still: no frame for stillGapSeconds, then the kept buffer as a keyframe, stillKeyframes times.
        let lastBuffer = buffers[(frameCount - 1) % buffers.count]
        let stillIndices = (0..<stillKeyframes).map { frameCount - 1 + ($0 + 1) * stillGapSeconds * fps }
        for index in stillIndices {
            let wait = started + Double(index) / Double(fps) - CFAbsoluteTimeGetCurrent()
            if wait > 0 { usleep(useconds_t(wait * 1e6)) }
            encoder.encode(lastBuffer, index: index, forceKeyframe: true)
        }
        let (lastStream, lastIndexed) = encoder.finish(allowDrops: rateLimitFactor != nil)
        let still = lastIndexed.filter { stillIndices.contains($0.index) }
        let moving = lastIndexed.filter { !stillIndices.contains($0.index) }
        let movingEnd = moving.map { $0.record.offset + $0.record.length }.max() ?? 0
        precondition(still.map(\.index) == stillIndices && still.allSatisfy { $0.record.keyframe && $0.record.offset >= movingEnd },
                     "kept-buffer keyframes \(still.map { ($0.index, $0.record.keyframe, $0.record.offset) }), expected keyframes at \(stillIndices) after byte \(movingEnd)")
        let afterChange = lastStream.prefix(movingEnd)
        let stream: Data
        let indexed: [(index: Int, record: FrameRecord)]
        if let beforeChange {
            let shift = beforeChange.stream.count
            stream = beforeChange.stream + afterChange
            indexed = beforeChange.indexed + moving.map { entry in
                (entry.index, FrameRecord(index: entry.record.index, offset: entry.record.offset + shift, length: entry.record.length,
                                          keyframe: entry.record.keyframe, encodeMs: entry.record.encodeMs))
            }
        } else {
            stream = Data(afterChange)
            indexed = moving
        }
        let frames = indexed.map(\.record)
        let sps = beforeChange?.sps ?? [UInt8](encoder.sps)
        let encodeMs = frames.map(\.encodeMs).sorted()
        let keyframes = frames.filter(\.keyframe).map(\.index)
        if rateLimitFactor == nil {
            let expected = Set([0] + forcedKeyframes + (size.change.map { [$0.frame] } ?? [])).sorted()
            precondition(keyframes == expected, "keyframes at \(keyframes), expected \(expected)")
        }
        // Bytes per second of the stream, by the second each frame was drawn for, converted once at the end.
        var bytesPerSecond = [Int](repeating: 0, count: seconds)
        for frame in frames { bytesPerSecond[min(seconds - 1, frame.index / fps)] += frame.length }
        let manifest = Manifest(
            name: name, workload: workload.rawValue, width: size.width, height: size.height,
            sourceWidth: size.sourceWidth, sourceHeight: size.sourceHeight, fps: fps, targetBitrate: bitrate,
            achievedBitrate: stream.count * 8 / seconds, profileIdc: Int(sps[1]), levelIdc: Int(sps[3]),
            markerIndexBits: Marker.indexBits, markerCheckBits: Marker.checkBits, markerBlock: Marker.block, frames: frames, callerCpuPercent: callerCpu,
            encodeMsMedian: encodeMs[encodeMs.count / 2], encodeMsMax: encodeMs.last!,
            firstKeyframeBytes: frames[0].length,
            forcedKeyframeBytes: forcedKeyframes.first.flatMap { forced in frames.first { $0.index == forced }?.length } ?? 0,
            seed: seed, rateLimitFactor: rateLimitFactor, sizeChange: size.change,
            stillKeyframeBytes: still.map(\.record.length))
        try stream.write(to: output.appendingPathComponent("\(name).h264"))
        let json = JSONEncoder()
        json.outputFormatting = [.sortedKeys]
        try json.encode(manifest).write(to: output.appendingPathComponent("\(name).json"))
        let limit = rateLimitFactor.map { " under DataRateLimits at \($0)x" } ?? ""
        let period = keyframePeriod.map { " with a keyframe every \($0) s" } ?? ""
        let change = size.change.map { " changing to \($0.width)x\($0.height) (level \(Int([UInt8](encoder.sps)[3]))) at frame \($0.frame)" } ?? ""
        let kept = stillKeyframes > 0
            ? ", kept-buffer keyframes every \(stillGapSeconds) s after the last frame \(manifest.stillKeyframeBytes) bytes" : ""
        print(String(format: "%@%@%@%@ seed %llu %dx%d profile %d level %d: %d kbit/s (target %d), %d of %d frames, keyframes at %@ (%d and %d bytes), keyframe bytes %@%@, largest frame %d bytes, kbit in each second %@, encode median %.1f ms max %.1f ms, generator cpu outside drawing %.1f%% of a core, wall %.1f s",
                     name, limit, period, change, seed, size.width, size.height, manifest.profileIdc, manifest.levelIdc,
                     manifest.achievedBitrate / 1000, bitrate / 1000, frames.count, frameCount,
                     keyframes.description, manifest.firstKeyframeBytes, manifest.forcedKeyframeBytes,
                     frames.filter(\.keyframe).map(\.length).description, kept,
                     frames.map(\.length).max()!, bytesPerSecond.map { $0 * 8 / 1000 }.description,
                     manifest.encodeMsMedian, manifest.encodeMsMax, callerCpu, wall))
        if !names.contains(name) { names.append(name) }
    }
}
try JSONSerialization.data(withJSONObject: names).write(to: listURL)
