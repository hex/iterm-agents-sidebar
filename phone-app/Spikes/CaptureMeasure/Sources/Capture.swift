// ABOUTME: The two capture modes: one iTerm2 window's frames as ScreenCaptureKit gives them, and the same through the encoder.
// ABOUTME: Logs each frame's status, dirty rects, content rect and scale, and each second's counts by status.
import CoreMedia
import Foundation
import ScreenCaptureKit

final class StreamTap: NSObject, SCStreamOutput, SCStreamDelegate {
    private let handler: (CMSampleBuffer) -> Void
    private let lock = NSLock()
    private var error: Error?

    init(handler: @escaping (CMSampleBuffer) -> Void) { self.handler = handler }

    var stopError: Error? { lock.lock(); defer { lock.unlock() }; return error }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen else { return }
        handler(sampleBuffer)
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        lock.lock(); self.error = error; lock.unlock()
    }
}

/// The scratch window, read now: `--window`, the id the owner confirmed once, which must be the one iTerm2 window whose
/// title holds `--marker` and still at `--frame` (scratchWindowProblem), so a window that moved, lost the marker, or
/// shares the marker with another window is refused.
func scratchWindow(_ options: Options) async throws -> SCWindow {
    let id = try options.integer("window")
    guard let frame = try options.rect("frame") else { throw UsageError("\(options.mode.rawValue) needs --frame x,y,w,h") }
    let marker = try options.string("marker")
    let windows = itermWindows(in: try await readContent())
    let listed = windows.map { ListedWindow(id: Int($0.windowID), title: $0.title, frame: $0.frame) }
    if let problem = scratchWindowProblem(listed, id: id, frame: frame, marker: marker) { throw Refusal(why: problem) }
    return windows.first { Int($0.windowID) == id }!
}

/// A rect in the window's own points, origin at its top left, inside the window: the helper's own crop needs it there.
/// ScreenCaptureKit's sourceRect is not checked, since in which space it is read is what section 6, item 1 measures.
func checkRect(_ rect: CGRect?, in window: SCWindow) throws {
    guard let rect else { return }
    let bounds = CGRect(origin: .zero, size: window.frame.size)
    guard bounds.contains(rect) else {
        throw UsageError("rect \(json(rect)) is outside window \(window.windowID)'s \(json(bounds)) in its own points")
    }
}

func pixels(_ size: CGSize, scale: Double) -> PixelSize {
    PixelSize(width: Int((Double(size.width) * scale).rounded()), height: Int((Double(size.height) * scale).rounded()))
}

func streamConfiguration(output: PixelSize, fps: Int, sourceRect: CGRect?) -> SCStreamConfiguration {
    let configuration = SCStreamConfiguration()
    configuration.width = output.width
    configuration.height = output.height
    configuration.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
    configuration.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
    configuration.showsCursor = false
    // The encode keeps the last buffer for the next tick and VideoToolbox holds some in flight; room for both.
    configuration.queueDepth = 6
    if let sourceRect { configuration.sourceRect = sourceRect }
    return configuration
}

/// Runs a stream for the counts' seconds, ending early if ScreenCaptureKit stops it; with `watchOnScreen`, reads the
/// window's `isOnScreen` and frame once a second (section 6, items 5 and 13). The interval it measures starts when
/// startCapture returns and ends after its last second, on one clock for the frame counts, `began` and `ended` (the
/// encoder's frame slots and CPU), the pause's lines, and the `interval_start` and `interval_end` lines the CPU
/// sampler reads. With `pause`, the stream stops at its `pauseAt` and the same stream starts again at its
/// `resumeAt` (section 6, item 14); a start that throws there is written as `resume_failed` and the run counts on.
func run(_ stream: SCStream, tap: StreamTap, queue: DispatchQueue, counts: SecondCounts, window: SCWindow, watchOnScreen: Bool,
         results: Results, pause: PauseSchedule? = nil, began: (Double) -> Void = { _ in }, ended: (Double) -> Void = { _ in },
         failure: () -> String?) async throws {
    try await stream.startCapture()
    let start = monotonic()
    var capturing = true
    var paused = false, resumeTried = false
    queue.sync {
        counts.begin(at: start)
        began(start)
    }
    results.write("interval_start", ["seconds": counts.seconds])
    var nextWatch = start
    while monotonic() - start < Double(counts.seconds), tap.stopError == nil, failure() == nil {
        if watchOnScreen && monotonic() >= nextWatch {
            nextWatch += 1
            let readBegan = monotonic()
            let match = itermWindows(in: try await readContent()).first { $0.windowID == window.windowID }
            results.write("window_state", [
                "readMs": (monotonic() - readBegan) * 1000,
                "window": match.map(describe) ?? NSNull(),
            ])
        }
        if let pause, !paused, monotonic() - start >= pause.pauseAt {
            let called = monotonic() - start
            try await stream.stopCapture()
            capturing = false
            paused = true
            results.write("paused", ["calledAt": called, "returnedAt": monotonic() - start])
        }
        if let pause, paused, !resumeTried, monotonic() - start >= pause.resumeAt {
            resumeTried = true
            let called = monotonic() - start
            // Written before the call, so a frame that arrives while startCapture is awaited lands after it.
            results.write("resume_called", ["calledAt": called])
            do {
                try await stream.startCapture()
                capturing = true
                results.write("resumed", ["calledAt": called, "returnedAt": monotonic() - start])
            } catch {
                results.write("resume_failed", ["calledAt": called, "returnedAt": monotonic() - start, "error": String(describing: error)])
            }
        }
        try await Task.sleep(nanoseconds: 50_000_000)
    }
    let end = monotonic()
    queue.sync {
        counts.stop(at: end)
        ended(end)
    }
    results.write("interval_end", ["seconds": end - start])
    if let error = tap.stopError { throw UsageError("ScreenCaptureKit stopped the stream: \(error)") }
    if capturing { try await stream.stopCapture() }
}

/// Section 6, items 1, 2 and 5: what ScreenCaptureKit delivers for one window, with or without a sourceRect.
func runCapture(_ options: Options, _ results: Results) async throws -> Outcome {
    let seconds = try options.integer("seconds"), fps = try options.integer("fps", default: 30)
    let rect = try options.rect("rect")
    let pause = try PauseSchedule.parse(pauseAt: options.optionalString("pause-at") == nil ? nil : try options.number("pause-at"),
                                        resumeAt: options.optionalString("resume-at") == nil ? nil : try options.number("resume-at"),
                                        seconds: seconds)
    let window = try await scratchWindow(options)
    let filter = SCContentFilter(desktopIndependentWindow: window)
    let scale = Double(filter.pointPixelScale)
    let output = pixels(rect?.size ?? window.frame.size, scale: scale)
    results.write("capture_start", [
        "window": describe(window), "filterContentRect": json(filter.contentRect), "pointPixelScale": scale,
        "rect": rect.map(json) ?? NSNull(), "output": [output.width, output.height], "fps": fps,
        "pause": pause.map { ["pauseAt": $0.pauseAt, "resumeAt": $0.resumeAt] } ?? NSNull(),
    ])
    let queue = DispatchQueue(label: "capture")
    let counts = SecondCounts(seconds: seconds)
    let tap = StreamTap { sample in
        let info = FrameInfo(sample)
        var fields = info.fields
        fields["t"] = counts.count(info.statusName, at: monotonic()).elapsed ?? NSNull()
        results.write("frame", fields)
    }
    let stream = SCStream(filter: filter, configuration: streamConfiguration(output: output, fps: fps, sourceRect: rect), delegate: tap)
    try stream.addStreamOutput(tap, type: .screen, sampleHandlerQueue: queue)
    try await run(stream, tap: tap, queue: queue, counts: counts, window: window, watchOnScreen: options.flag("watch-onscreen"),
                  results: results, pause: pause) { nil }
    return queue.sync {
        counts.write(to: results)
        return .ok(counts.summary)
    }
}

/// Section 6, items 4 and 8: a capture through the scale step and the encoder, written as a stream the spike can play.
/// `--scaler sck` has ScreenCaptureKit crop with sourceRect and scale; `--scaler helper` captures the whole window and
/// crops and scales in this process, the design's fallback if sourceRect does not apply to a window (item 1).
func runEncode(_ options: Options, _ results: Results) async throws -> Outcome {
    let seconds = try options.integer("seconds"), fps = try options.integer("fps", default: 30)
    let bitrate = try options.integer("bitrate", default: 342_000)
    let keyframeSeconds = try options.number("keyframe-seconds", default: 2)
    let box = try options.size("box", within: 320...4096)
    let streamPath = try options.streamPath()
    let scalerName = options.optionalString("scaler") ?? "sck"
    let dirtyFilter = options.optionalString("dirty-filter") ?? "on"
    guard ["sck", "helper"].contains(scalerName) else { throw UsageError("--scaler must be sck or helper, not '\(scalerName)'") }
    guard ["on", "off"].contains(dirtyFilter) else { throw UsageError("--dirty-filter must be on or off, not '\(dirtyFilter)'") }
    let rect = try options.rect("rect")
    let window = try await scratchWindow(options)
    if scalerName == "helper" { try checkRect(rect, in: window) }
    let filter = SCContentFilter(desktopIndependentWindow: window)
    let scale = Double(filter.pointPixelScale)
    let pane = pixels(rect?.size ?? window.frame.size, scale: scale)
    let size = encodeSize(pane: pane, box: box)
    let windowPixels = pixels(window.frame.size, scale: scale)
    // The pane in the window's pixels: where the helper crops, and what the dirty rects are tested against.
    let crop = rect.map { CGRect(x: $0.minX * scale, y: $0.minY * scale, width: $0.width * scale, height: $0.height * scale) }
    let configuration = scalerName == "sck"
        ? streamConfiguration(output: size, fps: fps, sourceRect: rect)
        : streamConfiguration(output: windowPixels, fps: fps, sourceRect: nil)
    let scaler = scalerName == "sck" ? nil : Scaler(output: size, crop: crop)
    let pipeline = try Pipeline(source: pane, size: size, scaler: scaler, fps: fps, bitrate: bitrate, keyframeSeconds: keyframeSeconds,
                                seconds: seconds, results: results)
    guard pipeline.usingHardware else { throw UsageError("VideoToolbox did not report its hardware encoder in use") }
    // --dirty-area, in the frame's pixels, once item 2 has shown in which space the dirty rects come.
    let dirtyArea = try options.rect("dirty-area")
        ?? crop ?? CGRect(origin: .zero, size: CGSize(width: windowPixels.width, height: windowPixels.height))
    results.write("encode_start", [
        "window": describe(window), "pointPixelScale": scale, "rect": rect.map(json) ?? NSNull(), "pane": [pane.width, pane.height],
        "box": [box.width, box.height], "size": [size.width, size.height], "scaler": scalerName, "dirtyFilter": dirtyFilter,
        "dirtyArea": json(dirtyArea), "fps": fps, "bitrate": bitrate, "keyframeSeconds": keyframeSeconds,
    ])
    let queue = DispatchQueue(label: "capture")
    let counts = SecondCounts(seconds: seconds)
    // Complete frames inside the interval by what their dirty rects say of the pane; "notRead" frames the filter could
    // not judge, so a filter-on run with many of them compares nothing against filter-off.
    var judged = ["touches": 0, "misses": 0, "notRead": 0]
    let tap = StreamTap { sample in
        let info = FrameInfo(sample)
        var fields = info.fields
        // One clock reading a frame: where it falls in the interval and its time in the stream cannot disagree.
        let placement = counts.count(info.statusName, at: monotonic())
        fields["t"] = placement.elapsed ?? NSNull()
        let decision = decide(info, placement: placement, dirtyArea: dirtyArea, filterOn: dirtyFilter == "on")
        if let tally = decision.tally { judged[tally, default: 0] += 1 }
        fields["action"] = decision.action.rawValue
        fields["touchesPane"] = decision.touchesPane ?? NSNull()
        results.write("frame", fields)
        if decision.action == .encoded, case .inside(let elapsed) = placement { pipeline.frame(info.pixelBuffer!, at: elapsed) }
    }
    let stream = SCStream(filter: filter, configuration: configuration, delegate: tap)
    try stream.addStreamOutput(tap, type: .screen, sampleHandlerQueue: queue)
    // Unscheduled until the interval begins; resumed now so a run that fails before then releases it cleanly.
    let ticks = DispatchSource.makeTimerSource(queue: queue)
    ticks.setEventHandler { pipeline.tick() }
    ticks.resume()
    defer { ticks.cancel() }
    try await run(stream, tap: tap, queue: queue, counts: counts, window: window, watchOnScreen: options.flag("watch-onscreen"),
                  results: results,
                  began: { time in
                      pipeline.begin(at: time)
                      ticks.schedule(deadline: .now() + keyframeSeconds, repeating: keyframeSeconds)
                  },
                  ended: { time in
                      ticks.cancel()
                      pipeline.end(at: time)
                  }) {
        queue.sync { pipeline.failure }
    }
    return try queue.sync {
        counts.write(to: results)
        var summary = try pipeline.finish(stream: streamPath, workload: "capture")
        summary.merge(counts.summary) { _, counted in counted }
        summary["dirtyRects"] = judged
        return .ok(summary)
    }
}
