// ABOUTME: The path after capture: the helper's scale step, the design's H.264 encoder and the 2 s keyframe ticks.
// ABOUTME: Writes an Annex B stream and a manifest the video decode spike reads, and an mp4 with the encoder's own timestamps.
import AVFoundation
import CoreMedia
import CoreVideo
import Foundation
import VideoToolbox

/// Crops a frame to the pane and scales it to the encode size, 420v in and out, for a capture of the whole window.
final class Scaler {
    private let session: VTPixelTransferSession
    private let pool: CVPixelBufferPool
    /// The pane in the source frame's pixels, origin at the top left; nil to scale the whole frame.
    private let crop: CGRect?
    let output: PixelSize

    init(output: PixelSize, crop: CGRect?) {
        self.output = output
        self.crop = crop
        var session: VTPixelTransferSession?
        let status = VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &session)
        precondition(status == noErr, "VTPixelTransferSessionCreate failed: \(status)")
        self.session = session!
        let mode = crop == nil ? kVTScalingMode_Normal : kVTScalingMode_CropSourceToCleanAperture
        let set = VTSessionSetProperty(self.session, key: kVTPixelTransferPropertyKey_ScalingMode, value: mode)
        precondition(set == noErr, "scaling mode failed: \(set)")
        pool = makePool(output, format: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange)
    }

    func scale(_ source: CVPixelBuffer) throws -> CVPixelBuffer {
        if let crop {
            let width = Double(CVPixelBufferGetWidth(source)), height = Double(CVPixelBufferGetHeight(source))
            guard crop.minX >= 0, crop.minY >= 0, crop.maxX <= width, crop.maxY <= height else {
                throw UsageError("crop \(json(crop)) is outside the \(Int(width))x\(Int(height)) frame")
            }
            // A clean aperture is named by its size and its centre's offset from the frame's centre.
            let aperture: [CFString: Any] = [
                kCVImageBufferCleanApertureWidthKey: crop.width, kCVImageBufferCleanApertureHeightKey: crop.height,
                kCVImageBufferCleanApertureHorizontalOffsetKey: crop.midX - width / 2,
                kCVImageBufferCleanApertureVerticalOffsetKey: crop.midY - height / 2,
            ]
            CVBufferSetAttachment(source, kCVImageBufferCleanApertureKey, aperture as CFDictionary, .shouldNotPropagate)
        }
        var target: CVPixelBuffer?
        let made = CVPixelBufferPoolCreatePixelBuffer(nil, pool, &target)
        guard made == kCVReturnSuccess, let target else { throw UsageError("scaler pool gave no buffer: \(made)") }
        let status = VTPixelTransferSessionTransferImage(session, from: source, to: target)
        guard status == noErr else { throw UsageError("VTPixelTransferSessionTransferImage failed: \(status)") }
        return target
    }
}

func makePool(_ size: PixelSize, format: OSType) -> CVPixelBufferPool {
    let attributes: [CFString: Any] = [
        kCVPixelBufferPixelFormatTypeKey: format, kCVPixelBufferWidthKey: size.width, kCVPixelBufferHeightKey: size.height,
        kCVPixelBufferIOSurfacePropertiesKey: [:] as [CFString: Any],
    ]
    var pool: CVPixelBufferPool?
    let status = CVPixelBufferPoolCreate(nil, nil, attributes as CFDictionary, &pool)
    precondition(status == kCVReturnSuccess, "CVPixelBufferPoolCreate failed: \(status) at \(size)")
    return pool!
}

struct FrameRecord: Codable {
    /// The frame's position in the stream, which the spike paces by.
    let index: Int
    /// Seconds from the interval's start to when the helper took the frame, its timestamp in the encoder and the mp4.
    let time: Double
    let offset: Int
    let length: Int
    let keyframe: Bool
    let encodeMs: Double
}

/// The video decode spike's Manifest (App/StreamFile.swift) and what this helper adds after it. Capture frames carry no
/// marker, so the spike reads every one as unread; the marker fields are the generator's, which the spike needs.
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
    /// Why each frame was encoded, by position: "start", "frame" (a changed frame), or "tick" (the kept buffer as a keyframe).
    let reasons: [String]
    let keyframeSeconds: Double
    let seconds: Double
    let helperCpuPercent: Double
    let usingHardwareEncoder: Bool
}

/// VideoToolbox's hardware H.264 encoder at the design's settings (decision 3), collecting Annex B in frame order.
final class Encoder {
    private var session: VTCompressionSession!
    private let lock = NSLock()
    /// By the frame's position in the stream.
    private var units: [Int: (data: Data, keyframe: Bool, encodeMs: Double, sample: CMSampleBuffer)] = [:]
    private var submitted: [Int: Double] = [:]
    private var failures: [String] = []
    private(set) var sps = Data()
    let usingHardware: Bool
    private let fps: Int
    private let encoded: (Int, Int, Bool, Double) -> Void

    init(size: PixelSize, fps: Int, bitrate: Int, encoded: @escaping (Int, Int, Bool, Double) -> Void) {
        self.fps = fps
        self.encoded = encoded
        let specification = [kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder: true] as CFDictionary
        let status = VTCompressionSessionCreate(allocator: nil, width: Int32(size.width), height: Int32(size.height),
                                                codecType: kCMVideoCodecType_H264, encoderSpecification: specification,
                                                imageBufferAttributes: nil, compressedDataAllocator: nil,
                                                outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        precondition(status == noErr, "VTCompressionSessionCreate failed: \(status) at \(size)")
        for (key, value) in [
            (kVTCompressionPropertyKey_RealTime, kCFBooleanTrue!),
            (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel),
            (kVTCompressionPropertyKey_AverageBitRate, bitrate as CFNumber),
            (kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse!),
            (kVTCompressionPropertyKey_ExpectedFrameRate, fps as CFNumber),
            // Keyframes only where the helper forces them: at the start and at each tick.
            (kVTCompressionPropertyKey_MaxKeyFrameInterval, 100_000 as CFNumber),
        ] as [(CFString, CFTypeRef)] {
            let set = VTSessionSetProperty(session, key: key, value: value)
            precondition(set == noErr, "VTSessionSetProperty \(key) failed: \(set)")
        }
        var hardware: CFTypeRef?
        let read = VTSessionCopyProperty(session, key: kVTCompressionPropertyKey_UsingHardwareAcceleratedVideoEncoder,
                                         allocator: nil, valueOut: &hardware)
        usingHardware = read == noErr && (hardware as? Bool) == true
        VTCompressionSessionPrepareToEncodeFrames(session)
    }

    func encode(_ buffer: CVPixelBuffer, position: Int, time: CMTime, keyframe: Bool) {
        let options = keyframe ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil
        lock.lock(); submitted[position] = monotonic(); lock.unlock()
        let status = VTCompressionSessionEncodeFrame(session, imageBuffer: buffer, presentationTimeStamp: time,
                                                     duration: CMTime(value: 1, timescale: CMTimeScale(fps)),
                                                     frameProperties: options, infoFlagsOut: nil) { [self] status, _, sample in
            self.received(status: status, sample: sample, position: position)
        }
        if status != noErr {
            lock.lock(); failures.append("frame \(position): VTCompressionSessionEncodeFrame \(status)"); lock.unlock()
        }
    }

    /// Every frame in stream order; a failure, or a frame given and never returned, ends the run with its reason.
    func finish() throws -> [(position: Int, data: Data, keyframe: Bool, encodeMs: Double, sample: CMSampleBuffer)] {
        VTCompressionSessionCompleteFrames(session, untilPresentationTimeStamp: .invalid)
        VTCompressionSessionInvalidate(session)
        lock.lock(); defer { lock.unlock() }
        guard failures.isEmpty else { throw UsageError("encoder failures: \(failures)") }
        guard units.count == submitted.count else { throw UsageError("encoded \(units.count) of \(submitted.count) frames") }
        return units.keys.sorted().map { ($0, units[$0]!.data, units[$0]!.keyframe, units[$0]!.encodeMs, units[$0]!.sample) }
    }

    private func received(status: OSStatus, sample: CMSampleBuffer?, position: Int) {
        let done = monotonic()
        lock.lock(); defer { lock.unlock() }
        guard status == noErr, let sample else {
            failures.append("frame \(position): status \(status), sample \(sample == nil ? "missing" : "present")")
            return
        }
        let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
        let keyframe = !(attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool ?? false)
        let startCode = Data([0, 0, 0, 1])
        var unit = Data()
        if keyframe {
            let format = CMSampleBufferGetFormatDescription(sample)!
            for parameterIndex in 0..<2 {
                var pointer: UnsafePointer<UInt8>?
                var length = 0
                let found = CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: parameterIndex,
                                                                               parameterSetPointerOut: &pointer, parameterSetSizeOut: &length,
                                                                               parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil)
                guard found == noErr, let pointer else {
                    failures.append("frame \(position): parameter set \(parameterIndex) missing (\(found))")
                    return
                }
                unit.append(startCode)
                unit.append(pointer, count: length)
                if parameterIndex == 0 { sps = Data(bytes: pointer, count: length) }
            }
        }
        // VideoToolbox gives NAL units with 4-byte big-endian lengths; Annex B puts a start code before each instead.
        let block = CMSampleBufferGetDataBuffer(sample)!
        var copy = Data(count: CMBlockBufferGetDataLength(block))
        let copied = copy.withUnsafeMutableBytes { CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: $0.count, destination: $0.baseAddress!) }
        guard copied == noErr else { failures.append("frame \(position): block copy \(copied)"); return }
        var cursor = 0
        while cursor + 4 <= copy.count {
            let length = copy[cursor..<cursor + 4].reduce(0) { $0 << 8 | Int($1) }
            guard length > 0, cursor + 4 + length <= copy.count else {
                failures.append("frame \(position): NAL length \(length) at \(cursor) of \(copy.count)")
                return
            }
            unit.append(startCode)
            unit.append(copy[cursor + 4..<cursor + 4 + length])
            cursor += 4 + length
        }
        guard cursor == copy.count else { failures.append("frame \(position): \(copy.count - cursor) bytes after the last NAL"); return }
        let encodeMs = (done - submitted[position]!) * 1000
        units[position] = (unit, keyframe, encodeMs, sample)
        encoded(position, unit.count, keyframe, encodeMs)
    }
}

/// One capture's encode: the scale step, the kept buffer and the ticks of decision 3. Call it from one serial queue.
final class Pipeline {
    let size: PixelSize
    private let source: PixelSize
    private let scaler: Scaler?
    private let encoder: Encoder
    private let results: Results
    private let fps: Int
    private let bitrate: Int
    private let keyframeSeconds: Double
    /// The interval measured, on the clock of the capture's frame counts: the stream holds only what was taken in its
    /// `seconds`, each at its own time, and the helper's CPU share is taken from its start to its end.
    private var clock: StreamClock
    private var start: Double?
    private var cpuAtStart = 0.0
    private var ended: (time: Double, cpu: Double)?
    private var kept: CVPixelBuffer?
    private var changedSinceKeyframe = false
    /// Why each frame was encoded, by its position in the stream.
    private var reasons: [String] = []
    private(set) var failure: String?

    init(source: PixelSize, size: PixelSize, scaler: Scaler?, fps: Int, bitrate: Int, keyframeSeconds: Double, seconds: Int,
         results: Results) throws {
        if let problem = spikeWidthProblem(size) { throw UsageError(problem) }
        self.source = source
        self.size = size
        self.scaler = scaler
        self.fps = fps
        self.bitrate = bitrate
        self.keyframeSeconds = keyframeSeconds
        self.results = results
        clock = StreamClock(seconds: seconds)
        encoder = Encoder(size: size, fps: fps, bitrate: bitrate) { position, bytes, keyframe, encodeMs in
            results.write("encoded", ["position": position, "bytes": bytes, "keyframe": keyframe, "encodeMs": encodeMs])
        }
    }

    var usingHardware: Bool { encoder.usingHardware }

    func begin(at time: Double) {
        precondition(start == nil, "the pipeline's interval began twice")
        start = time
        cpuAtStart = processCpuSeconds()
    }

    func end(at time: Double) {
        precondition(start != nil && ended == nil, "the pipeline's interval ended before it began, or twice")
        ended = (time, processCpuSeconds())
    }

    /// A changed frame taken `elapsed` seconds into the interval: scaled, encoded, as a keyframe if it is the first,
    /// and kept for the next tick.
    func frame(_ buffer: CVPixelBuffer, at elapsed: Double) {
        guard failure == nil else { return }
        let scaled: CVPixelBuffer
        do {
            scaled = try scaler?.scale(buffer) ?? buffer
        } catch {
            failure = String(describing: error)
            return
        }
        let seen = PixelSize(width: CVPixelBufferGetWidth(scaled), height: CVPixelBufferGetHeight(scaled))
        guard seen == size else {
            failure = "a frame of \(seen) reached the encoder, which encodes \(size)"
            return
        }
        let first = kept == nil
        guard submit(scaled, reason: first ? "start" : "frame", keyframe: first, at: elapsed) else { return }
        kept = scaled
        changedSinceKeyframe = !first
    }

    /// A 2 s tick: the kept buffer as a keyframe if the pane changed since the last one, else nothing (decision 3).
    func tick() {
        guard failure == nil, let start else { return }
        guard let kept, changedSinceKeyframe else {
            results.write("tick", ["action": "skipped", "why": kept == nil ? "no frame yet" : "unchanged since the last keyframe"])
            return
        }
        guard submit(kept, reason: "tick", keyframe: true, at: monotonic() - start) else { return }
        results.write("tick", ["action": "keyframe"])
        changedSinceKeyframe = false
    }

    /// Encodes the buffer at its own time, unless that is at or after the interval's end, which the stream clock refuses
    /// for frames and ticks alike; a refusal writes a `late` line and encodes nothing.
    private func submit(_ buffer: CVPixelBuffer, reason: String, keyframe: Bool, at elapsed: Double) -> Bool {
        guard let time = clock.stamp(elapsed) else {
            results.write("late", ["reason": reason, "t": elapsed])
            return false
        }
        encoder.encode(buffer, position: reasons.count, time: time, keyframe: keyframe)
        reasons.append(reason)
        return true
    }

    /// Writes `<stream>.h264`, `<stream>.json` and `<stream>.mp4` and returns the run's summary.
    func finish(stream: String, workload: String) throws -> [String: Any] {
        if let failure { throw UsageError(failure) }
        guard let start, let ended else { preconditionFailure("the pipeline finished outside an interval") }
        // The helper's CPU over the time it ran; the stream's bitrate over the seconds it holds.
        let cpuPercent = (ended.cpu - cpuAtStart) / (ended.time - start) * 100
        let seconds = Double(clock.seconds)
        let frames = try encoder.finish()
        // A still pane can give no frame to encode, which is itself a result: the run ends ok with its counts, and no stream.
        guard !frames.isEmpty else {
            return ["frames": 0, "stream": NSNull(), "movie": NSNull(), "why": "no frame reached the encoder, so it wrote no stream",
                    "helperCpuPercent": cpuPercent, "usingHardwareEncoder": encoder.usingHardware]
        }
        var data = Data()
        var records: [FrameRecord] = []
        for frame in frames {
            records.append(FrameRecord(index: frame.position, time: CMSampleBufferGetPresentationTimeStamp(frame.sample).seconds,
                                       offset: data.count, length: frame.data.count, keyframe: frame.keyframe, encodeMs: frame.encodeMs))
            data.append(frame.data)
        }
        let sps = [UInt8](encoder.sps)
        let name = URL(fileURLWithPath: stream).lastPathComponent
        let manifest = Manifest(
            name: name, workload: workload, width: size.width, height: size.height, sourceWidth: source.width,
            sourceHeight: source.height, fps: fps, targetBitrate: bitrate, achievedBitrate: Int(Double(data.count * 8) / seconds),
            profileIdc: Int(sps[1]), levelIdc: Int(sps[3]), markerIndexBits: spikeMarker.indexBits, markerCheckBits: spikeMarker.checkBits, markerBlock: spikeMarker.block,
            frames: records, reasons: frames.map { reasons[$0.position] }, keyframeSeconds: keyframeSeconds, seconds: seconds,
            helperCpuPercent: cpuPercent, usingHardwareEncoder: encoder.usingHardware)
        try data.write(to: URL(fileURLWithPath: stream + ".h264"))
        try writeMovie(frames.map(\.sample), to: stream + ".mp4", until: clock.end)
        let writer = JSONEncoder()
        writer.outputFormatting = [.sortedKeys]
        try writer.encode(manifest).write(to: URL(fileURLWithPath: stream + ".json"))
        // The spike's plan withholds the frame at position 100 in four of its modes and requires it to be a P-frame.
        let spikePlan = records.count <= 100 ? "the spike's plan needs at least 101 frames; this stream has \(records.count)"
            : records[100].keyframe ? "frame 100 is a keyframe; the spike's plan withholds it as a P-frame" : "ok"
        return [
            "frames": records.count, "keyframeTimes": records.filter(\.keyframe).map(\.time), "bytes": data.count,
            "achievedKbps": manifest.achievedBitrate / 1000, "size": [size.width, size.height], "helperCpuPercent": cpuPercent,
            "usingHardwareEncoder": encoder.usingHardware, "spikePlan": spikePlan, "stream": stream + ".h264", "movie": stream + ".mp4",
        ]
    }
}

/// The encoded frames, unchanged, in an mp4 at the timestamps the encoder gave them, each frame's time from the start of
/// the interval; the movie starts at the first. A player then shows each picture for as long as the capture held it,
/// which a remux at a fixed rate would lose (section 6, item 8). Written after the interval, so item 4's CPU does not
/// count it.
func writeMovie(_ samples: [CMSampleBuffer], to path: String, until end: CMTime) throws {
    let writer = try AVAssetWriter(outputURL: URL(fileURLWithPath: path), fileType: .mp4)
    let input = AVAssetWriterInput(mediaType: .video, outputSettings: nil,
                                   sourceFormatHint: CMSampleBufferGetFormatDescription(samples[0]))
    input.expectsMediaDataInRealTime = false
    // The track keeps the stream clock's steps; at the writer's default of 1/600 s it moved each frame by up to 1.7 ms.
    input.mediaTimeScale = StreamClock.timescale
    guard writer.canAdd(input) else { throw UsageError("the mp4 writer refused a passthrough H.264 input") }
    writer.add(input)
    guard writer.startWriting() else { throw UsageError("the mp4 writer did not start: \(String(describing: writer.error))") }
    writer.startSession(atSourceTime: CMSampleBufferGetPresentationTimeStamp(samples[0]))
    // An mp4 ends with its last sample; that sample lasts until `end`, so the last picture stays on screen as long as the
    // capture held it.
    var timed = samples
    let last = CMSampleBufferGetPresentationTimeStamp(samples.last!)
    var timing = CMSampleTimingInfo(duration: CMTimeSubtract(end, last), presentationTimeStamp: last, decodeTimeStamp: .invalid)
    var lasting: CMSampleBuffer?
    let retimed = CMSampleBufferCreateCopyWithNewTiming(allocator: nil, sampleBuffer: samples.last!, sampleTimingEntryCount: 1,
                                                        sampleTimingArray: &timing, sampleBufferOut: &lasting)
    guard retimed == noErr, let lasting else { throw UsageError("the last frame's timing could not be set: \(retimed)") }
    timed[timed.count - 1] = lasting
    for (position, sample) in timed.enumerated() {
        let waitUntil = monotonic() + 10
        while !input.isReadyForMoreMediaData {
            guard monotonic() < waitUntil else { throw UsageError("the mp4 writer took no frame for 10 s, at frame \(position)") }
            Thread.sleep(forTimeInterval: 0.005)
        }
        guard input.append(sample) else {
            throw UsageError("the mp4 writer refused frame \(position): \(String(describing: writer.error))")
        }
    }
    input.markAsFinished()
    writer.endSession(atSourceTime: end)
    let done = DispatchSemaphore(value: 0)
    writer.finishWriting { done.signal() }
    done.wait()
    guard writer.status == .completed else { throw UsageError("the mp4 writer ended \(writer.status.rawValue): \(String(describing: writer.error))") }
}
