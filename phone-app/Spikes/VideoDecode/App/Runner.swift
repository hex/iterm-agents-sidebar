// ABOUTME: Runs the decode plan over every bundled stream and measures decode time, late and dropped frames, CPU and memory.
// ABOUTME: Interleaves runs so drift favours no stream, and writes the results as JSON in Documents.
import AVFoundation
import CoreMedia
import Foundation
import QuartzCore

enum Mode: String, CaseIterable, Codable {
    /// VideoToolbox at the stream's frame rate, each frame shown on an AVSampleBufferDisplayLayer as it decodes.
    case vtPaced
    /// VideoToolbox back to back, nothing shown: what one frame costs the decoder alone.
    case vtFast
    /// The display layer given the compressed frames at the stream's rate, decoding them itself.
    case layerPaced
    /// VideoToolbox back to back with one P-frame withheld and every later frame fed: what the decoder reports
    /// when a frame's reference is lost.
    case vtLost
    /// As vtLost, under the rule for a gap in the access units' numbering: nothing is fed until the next keyframe.
    case vtResync
    /// The display layer at the stream's rate with one P-frame withheld: whether the layer reports the lost reference.
    case layerLost
    /// As layerLost, under the rule for a gap in the numbering: nothing is given to the layer until the next keyframe.
    case layerResync

    var paced: Bool { self == .vtPaced || usesLayer }
    var withholds: Bool { [.vtLost, .vtResync, .layerLost, .layerResync].contains(self) }
    var usesLayer: Bool { [.layerPaced, .layerLost, .layerResync].contains(self) }
}

struct RunResult: Codable {
    let stream: String
    let mode: Mode
    let run: Int
    let frames: Int
    /// The frame not fed to the decoder, in the modes that withhold one.
    let withheld: Int?
    /// Frames not fed while waiting for a keyframe after the withheld one (vtResync).
    let skipped: Int
    let decoded: Int
    let errors: Int
    let decoderDropped: Int
    let late: Int
    /// Markers whose check matched but named another frame than the one expected.
    let markerWrong: Int
    /// Markers whose blocks all read but whose check did not match: a picture mixing two frames' blocks.
    let markerCorrupt: Int
    let markerUnread: Int
    /// Layer modes: pictures read back from the layer, one frame period after each enqueue
    /// (displayedPixelBuffer); a read that shows an earlier frame than the last given is stale.
    let layerReads: Int
    let markerStale: Int
    /// Layer modes: frames that had to wait for isReadyForMoreMediaData.
    let layerNotReady: Int
    /// Layer modes: where a read found a frame not given in this run, and which.
    let wrongReads: [String]
    let decodeMsMedian: Double
    let decodeMsP95: Double
    let decodeMsP99: Double
    let decodeMsMax: Double
    let wallSeconds: Double
    let cpuPercent: Double
    /// The footprint when the run began and the largest during it: the run's own memory is the difference, since
    /// what earlier runs left allocated is in both.
    let footprintStartMB: Double
    let footprintMaxMB: Double
    let layerFailed: Bool
    let sessionsMade: Int
    let firstError: String?
    /// Each picture size seen and the frame where it first appeared: a decoded image's in the VideoToolbox modes,
    /// the layer's shown picture in the layer modes, named by the last frame given before the read.
    let pictureSizes: [String]
    /// A stream whose size changes: corrupt markers read from the change on.
    let markerCorruptFromChange: Int?
    /// A stream whose size changes: wrong markers read from the change on; in the layer modes a read of a frame never
    /// given, a stale read not counted.
    let markerWrongFromChange: Int?
    /// Layer modes on a stream whose size changes: "rendering" when every read after the change found the renderer
    /// neither failed nor asking for a flush, or the frame after which it first did.
    let layerAfterChange: String?
    /// A stream whose size changes: markers unread and errors from the change on, and in the layer modes the reads
    /// after it that found no picture shown.
    let markerUnreadFromChange: Int?
    let errorsFromChange: Int?
    let picturesMissingFromChange: Int?
    /// A stream whose size changes: the pictures seen from the change on whose marker read as an index, up to the first
    /// whose marker names a frame at or after the change, each as the frame given, the frame shown and its size.
    let picturesAtChange: [String]?
    /// A stream whose size changes: "clean", or "not clean: " and each reason (sizeChangeVerdict).
    let sizeChangeVerdict: String?
    /// VideoToolbox modes: the time each decompression session took to make, in ms, kept out of the decode times; a
    /// second entry is the session a size change needed.
    let sessionCreateMs: [Double]
}

/// Each change of picture size, with the frame where the new size first appeared.
struct SizeLog {
    private(set) var sizes: [PictureSize] = []
    var entries: [String] { sizes.map { "\($0.width)x\($0.height) from \($0.from)" } }

    mutating func note(_ image: CVImageBuffer, at frame: Int) {
        let width = CVPixelBufferGetWidth(image), height = CVPixelBufferGetHeight(image)
        guard sizes.last.map({ $0.width != width || $0.height != height }) ?? true else { return }
        sizes.append(PictureSize(width: width, height: height, from: frame))
    }
}

enum ProcessStats {
    static func cpuSeconds() -> Double {
        var usage = rusage()
        getrusage(RUSAGE_SELF, &usage)
        return Double(usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) + Double(usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1e6
    }

    /// The process's physical footprint, the figure iOS's memory limit is judged on, in MB.
    static func footprintMB() -> Double {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        let status = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
        }
        precondition(status == KERN_SUCCESS, "task_info failed: \(status)")
        return Double(info.phys_footprint) / 1_048_576
    }
}

/// The pictures seen from the change on, up to the first whose marker names a frame at or after the change.
func picturesAtChange(_ pictures: [MarkedPicture], change: SizeChange) -> [String] {
    let through = pictures.firstIndex { $0.marker >= change.frame }.map { $0 + 1 } ?? pictures.count
    return pictures.prefix(through).map { "given \($0.given): frame \($0.marker) at \($0.width)x\($0.height)" }
}

func percentile(_ values: [Double], _ fraction: Double) -> Double {
    guard !values.isEmpty else { return .nan }
    let sorted = values.sorted()
    return sorted[min(sorted.count - 1, Int(Double(sorted.count - 1) * fraction))]
}

/// A plan the app cannot run as asked.
struct PlanError: Error, CustomStringConvertible {
    let description: String
}

final class Runner {
    /// A P-frame between the first keyframe and the one the generator forces at frame 300.
    static let withheldFrame = 100

    /// Writes a NaN (a mode that measures no decode time) as the string "nan", which JSON has no number for.
    static let json: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        encoder.nonConformingFloatEncodingStrategy = .convertToString(positiveInfinity: "inf", negativeInfinity: "-inf", nan: "nan")
        return encoder
    }()

    let folder: URL
    let layer: AVSampleBufferDisplayLayer
    let progress: (String) -> Void

    init(folder: URL, layer: AVSampleBufferDisplayLayer, progress: @escaping (String) -> Void) {
        self.folder = folder
        self.layer = layer
        self.progress = progress
    }

    func streamNames() throws -> [String] {
        try JSONDecoder().decode([String].self, from: Data(contentsOf: folder.appendingPathComponent("streams.json")))
    }

    /// Every stream in every mode, `runs` times, round by round; with `only`, just the streams it names, each of
    /// which streams.json must list.
    func runPlan(runs: Int, only: [String]?) throws -> [RunResult] {
        var names = try streamNames()
        if let only {
            let unlisted = only.filter { !names.contains($0) }
            guard !only.isEmpty else { throw PlanError(description: "-streams names no stream") }
            guard unlisted.isEmpty else {
                throw PlanError(description: "-streams names \(unlisted), which streams.json does not list")
            }
            names = names.filter(only.contains)
        }
        let streams = try names.map { try StreamFile(name: $0, folder: folder) }
        var results: [RunResult] = []
        for run in 1...runs {
            for stream in streams {
                for mode in Mode.allCases {
                    progress("run \(run)/\(runs) · \(stream.manifest.name) · \(mode.rawValue)")
                    let result = mode.usesLayer ? runLayer(stream, mode: mode, run: run) : runDecoder(stream, mode: mode, run: run)
                    print("RUN \(String(data: try Runner.json.encode(result), encoding: .utf8)!)")
                    results.append(result)
                }
            }
        }
        return results
    }

    private func withheld(_ stream: StreamFile, mode: Mode) -> Int? {
        guard mode.withholds else { return nil }
        precondition(!stream.manifest.frames[Runner.withheldFrame].keyframe,
                     "\(stream.manifest.name): frame \(Runner.withheldFrame) is a keyframe, not a P-frame")
        return Runner.withheldFrame
    }

    private func runDecoder(_ stream: StreamFile, mode: Mode, run: Int) -> RunResult {
        let manifest = stream.manifest
        let decoder = Decoder()
        let period = 1.0 / Double(manifest.fps)
        let lost = withheld(stream, mode: mode)
        var decodeMs: [Double] = []
        var errors = 0, dropped = 0, late = 0, wrong = 0, corrupt = 0, unread = 0, decoded = 0, skipped = 0
        var waitingForKeyframe = false
        var firstError: String?
        var sizes = SizeLog()
        var pictures: [MarkedPicture] = []
        var corruptFromChange = 0, unreadFromChange = 0, wrongFromChange = 0, errorsFromChange = 0
        let pastChange = { (index: Int) in manifest.sizeChange.map { index >= $0.frame } ?? false }
        layer.sampleBufferRenderer.flush()
        let footprintStart = ProcessStats.footprintMB()
        var footprint = footprintStart
        let startCpu = ProcessStats.cpuSeconds()
        let start = CACurrentMediaTime()
        for (position, units) in stream.frames.enumerated() {
            // The frame's own index, which its marker carries; a stream whose encoder dropped frames skips some.
            let index = manifest.frames[position].index
            if position == lost {
                waitingForKeyframe = mode == .vtResync
                continue
            }
            if waitingForKeyframe {
                guard manifest.frames[position].keyframe else { skipped += 1; continue }
                waitingForKeyframe = false
            }
            let due = start + Double(position) * period
            if mode.paced {
                let wait = due - CACurrentMediaTime()
                if wait > 0 { Thread.sleep(forTimeInterval: wait) }
            }
            do {
                let frame = try decoder.decode(units, index: index, fps: manifest.fps)
                decodeMs.append((frame.output - frame.submitted) * 1000)
                if frame.dropped { dropped += 1 }
                guard frame.status == noErr, let image = frame.image else {
                    errors += 1
                    if pastChange(index) { errorsFromChange += 1 }
                    firstError = firstError ?? "frame \(index): status \(frame.status)"
                    continue
                }
                decoded += 1
                sizes.note(image, at: index)
                let marker = readMarker(image, manifest: manifest)
                if pastChange(index), case .index(let value) = marker {
                    pictures.append(MarkedPicture(given: index, marker: value, width: CVPixelBufferGetWidth(image),
                                                  height: CVPixelBufferGetHeight(image)))
                }
                switch marker {
                case .index(let value) where value == index: break
                case .index:
                    wrong += 1
                    if pastChange(index) { wrongFromChange += 1 }
                case .corrupt:
                    corrupt += 1
                    if pastChange(index) { corruptFromChange += 1 }
                case .unread:
                    unread += 1
                    if pastChange(index) { unreadFromChange += 1 }
                }
                if mode == .vtPaced {
                    // Late: ready after the display slot following its due time, so a 60 Hz screen skipped it.
                    if frame.output > due + period { late += 1 }
                    show(image, index: index, fps: manifest.fps)
                }
            } catch {
                errors += 1
                if pastChange(index) { errorsFromChange += 1 }
                firstError = firstError ?? "\(error)"
            }
            if position % 30 == 0 { footprint = max(footprint, ProcessStats.footprintMB()) }
        }
        let wall = CACurrentMediaTime() - start
        let cpu = (ProcessStats.cpuSeconds() - startCpu) / wall * 100
        footprint = max(footprint, ProcessStats.footprintMB())
        let made = decoder.sessionsMade
        let sessionCreateMs = decoder.sessionCreateMs
        let verdict = manifest.sizeChange.map {
            sizeChangeVerdict(AfterChange(change: $0, sizes: sizes.sizes, pictures: pictures, unread: unreadFromChange,
                                          corrupt: corruptFromChange, wrong: wrongFromChange, errors: errorsFromChange,
                                          missing: 0, layerState: nil))
        }
        decoder.invalidate()
        let failed = layer.sampleBufferRenderer.status == .failed
        layer.sampleBufferRenderer.flush(removingDisplayedImage: true, completionHandler: nil)
        return RunResult(stream: manifest.name, mode: mode, run: run, frames: stream.frames.count, withheld: lost,
                         skipped: skipped, decoded: decoded,
                         errors: errors, decoderDropped: dropped, late: late, markerWrong: wrong,
                         markerCorrupt: corrupt, markerUnread: unread, layerReads: 0, markerStale: 0, layerNotReady: 0,
                         wrongReads: [],
                         decodeMsMedian: percentile(decodeMs, 0.5), decodeMsP95: percentile(decodeMs, 0.95),
                         decodeMsP99: percentile(decodeMs, 0.99),
                         decodeMsMax: decodeMs.max() ?? .nan, wallSeconds: wall, cpuPercent: cpu,
                         footprintStartMB: footprintStart, footprintMaxMB: footprint, layerFailed: failed,
                         sessionsMade: made, firstError: firstError, pictureSizes: sizes.entries,
                         markerCorruptFromChange: manifest.sizeChange.map { _ in corruptFromChange },
                         markerWrongFromChange: manifest.sizeChange.map { _ in wrongFromChange }, layerAfterChange: nil,
                         markerUnreadFromChange: manifest.sizeChange.map { _ in unreadFromChange },
                         errorsFromChange: manifest.sizeChange.map { _ in errorsFromChange },
                         picturesMissingFromChange: manifest.sizeChange.map { _ in 0 },
                         picturesAtChange: manifest.sizeChange.map { picturesAtChange(pictures, change: $0) },
                         sizeChangeVerdict: verdict, sessionCreateMs: sessionCreateMs)
    }

    private func show(_ image: CVImageBuffer, index: Int, fps: Int) {
        var format: CMVideoFormatDescription?
        CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: image, formatDescriptionOut: &format)
        var timing = CMSampleTimingInfo(duration: CMTime(value: 1, timescale: CMTimeScale(fps)),
                                        presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: CMTimeScale(fps)),
                                        decodeTimeStamp: .invalid)
        var sample: CMSampleBuffer?
        let status = CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: image, formatDescription: format!,
                                                              sampleTiming: &timing, sampleBufferOut: &sample)
        precondition(status == noErr, "CMSampleBufferCreateReadyWithImageBuffer failed: \(status)")
        displayImmediately(sample!)
        layer.sampleBufferRenderer.enqueue(sample!)
    }

    private func displayImmediately(_ sample: CMSampleBuffer) {
        let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: true)! as NSArray
        (attachments[0] as! NSMutableDictionary)[kCMSampleAttachmentKey_DisplayImmediately] = true
    }

    private func runLayer(_ stream: StreamFile, mode: Mode, run: Int) -> RunResult {
        let manifest = stream.manifest
        let maker = SampleMaker()
        let renderer = layer.sampleBufferRenderer
        let period = 1.0 / Double(manifest.fps)
        let lost = withheld(stream, mode: mode)
        var errors = 0, skipped = 0, notReady = 0, reads = 0, wrong = 0, corrupt = 0, stale = 0, unread = 0
        var wrongReads: [String] = []
        var waitingForKeyframe = false
        var enqueued: [Int] = []
        var firstError: String?
        var sizes = SizeLog()
        var pictures: [MarkedPicture] = []
        var corruptFromChange = 0, unreadFromChange = 0, wrongFromChange = 0, errorsFromChange = 0, missingFromChange = 0
        var afterChange = manifest.sizeChange.map { _ in "rendering" }
        renderer.flush()
        let footprintStart = ProcessStats.footprintMB()
        var footprint = footprintStart
        let startCpu = ProcessStats.cpuSeconds()
        let start = CACurrentMediaTime()

        /// What the layer shows one frame period after the last enqueue: right when it is that frame, stale when
        /// it is an earlier one, wrong when its marker names no frame given to the layer in this run, corrupt when
        /// its marker mixes frames.
        func readShown(at position: Int) {
            guard let last = enqueued.last else { return }
            let pastChange = manifest.sizeChange.map { last >= $0.frame } ?? false
            if pastChange, afterChange == "rendering" {
                if renderer.status == .failed {
                    afterChange = "failed after frame \(last)"
                } else if renderer.requiresFlushToResumeDecoding {
                    afterChange = "asked for a flush after frame \(last)"
                }
            }
            guard let image = displayedImage() else {
                if pastChange { missingFromChange += 1 }
                return
            }
            reads += 1
            sizes.note(image, at: last)
            let marker = readMarker(image, manifest: manifest)
            if pastChange, case .index(let value) = marker {
                pictures.append(MarkedPicture(given: last, marker: value, width: CVPixelBufferGetWidth(image),
                                              height: CVPixelBufferGetHeight(image)))
            }
            switch marker {
            case .index(let value) where value == last: break
            case .index(let value) where enqueued.contains(value): stale += 1
            case .index(let value):
                wrong += 1
                if pastChange { wrongFromChange += 1 }
                wrongReads.append("frame \(position): shows \(value) with \(enqueued.count) given, the last \(last)")
            case .corrupt:
                corrupt += 1
                if pastChange { corruptFromChange += 1 }
            case .unread:
                unread += 1
                if pastChange { unreadFromChange += 1 }
            }
        }

        for (position, units) in stream.frames.enumerated() {
            let record = manifest.frames[position]
            let wait = start + Double(position) * period - CACurrentMediaTime()
            if wait > 0 { Thread.sleep(forTimeInterval: wait) }
            readShown(at: position)
            if position == lost {
                waitingForKeyframe = mode == .layerResync
                continue
            }
            if waitingForKeyframe {
                guard record.keyframe else { skipped += 1; continue }
                waitingForKeyframe = false
            }
            // The renderer asks the caller to wait while its queue is full; a frame given anyway may be lost.
            let readyBy = CACurrentMediaTime() + 1
            var counted = false
            while !renderer.isReadyForMoreMediaData && CACurrentMediaTime() < readyBy {
                if !counted { notReady += 1; counted = true }
                Thread.sleep(forTimeInterval: 0.001)
            }
            let recordPastChange = manifest.sizeChange.map { record.index >= $0.frame } ?? false
            guard renderer.isReadyForMoreMediaData else {
                errors += 1
                if recordPastChange { errorsFromChange += 1 }
                firstError = firstError ?? "frame \(record.index): the layer was not ready for 1 s"
                continue
            }
            do {
                let sample = try maker.sample(for: units, index: record.index, fps: manifest.fps)
                displayImmediately(sample)
                renderer.enqueue(sample)
                enqueued.append(record.index)
            } catch {
                errors += 1
                if recordPastChange { errorsFromChange += 1 }
                firstError = firstError ?? "\(error)"
            }
            if position % 30 == 0 { footprint = max(footprint, ProcessStats.footprintMB()) }
        }
        Thread.sleep(forTimeInterval: period)
        readShown(at: stream.frames.count)
        let wall = CACurrentMediaTime() - start
        let cpu = (ProcessStats.cpuSeconds() - startCpu) / wall * 100
        let failed = renderer.status == .failed
        if failed { firstError = firstError ?? "layer failed: \(String(describing: renderer.error))" }
        footprint = max(footprint, ProcessStats.footprintMB())
        renderer.flush(removingDisplayedImage: true, completionHandler: nil)
        let verdict = manifest.sizeChange.map {
            sizeChangeVerdict(AfterChange(change: $0, sizes: sizes.sizes, pictures: pictures, unread: unreadFromChange,
                                          corrupt: corruptFromChange, wrong: wrongFromChange, errors: errorsFromChange,
                                          missing: missingFromChange, layerState: afterChange))
        }
        return RunResult(stream: manifest.name, mode: mode, run: run, frames: stream.frames.count, withheld: lost,
                         skipped: skipped, decoded: 0,
                         errors: errors, decoderDropped: 0, late: 0, markerWrong: wrong,
                         markerCorrupt: corrupt, markerUnread: unread, layerReads: reads, markerStale: stale,
                         layerNotReady: notReady, wrongReads: wrongReads,
                         decodeMsMedian: .nan, decodeMsP95: .nan, decodeMsP99: .nan, decodeMsMax: .nan, wallSeconds: wall,
                         cpuPercent: cpu, footprintStartMB: footprintStart, footprintMaxMB: footprint, layerFailed: failed,
                         sessionsMade: 0, firstError: firstError, pictureSizes: sizes.entries,
                         markerCorruptFromChange: manifest.sizeChange.map { _ in corruptFromChange },
                         markerWrongFromChange: manifest.sizeChange.map { _ in wrongFromChange },
                         layerAfterChange: afterChange,
                         markerUnreadFromChange: manifest.sizeChange.map { _ in unreadFromChange },
                         errorsFromChange: manifest.sizeChange.map { _ in errorsFromChange },
                         picturesMissingFromChange: manifest.sizeChange.map { _ in missingFromChange },
                         picturesAtChange: manifest.sizeChange.map { picturesAtChange(pictures, change: $0) },
                         sizeChangeVerdict: verdict, sessionCreateMs: [])
    }

    /// The picture the layer shows now, or nil where the OS cannot give it (before iOS 17.4) or nothing is shown.
    private func displayedImage() -> CVPixelBuffer? {
        if #available(iOS 17.4, *) { return layer.sampleBufferRenderer.displayedPixelBuffer() }
        return nil
    }
}
