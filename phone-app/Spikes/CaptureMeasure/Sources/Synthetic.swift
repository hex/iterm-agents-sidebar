// ABOUTME: The encode path without a capture: drawn 420v frames through the same scale step, encoder and ticks as encode.
// ABOUTME: Magenta outside the pane, green inside, a moving white bar, so a crop taken from the wrong place shows in the colours.
import CoreGraphics
import CoreVideo
import Foundation
import VideoToolbox

/// Draws frame n at the source size, 420v as ScreenCaptureKit delivers. Only the pane, `region`, changes from frame
/// to frame; its conversion from BGRA is this source's own and not part of the path measured.
final class SyntheticSource {
    let size: PixelSize
    private let region: CGRect
    private let drawing: CVPixelBufferPool
    private let output: CVPixelBufferPool
    private let convert: VTPixelTransferSession

    init(size: PixelSize, region: CGRect) {
        self.size = size
        self.region = region
        drawing = makePool(size, format: kCVPixelFormatType_32BGRA)
        output = makePool(size, format: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange)
        var session: VTPixelTransferSession?
        precondition(VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &session) == noErr)
        convert = session!
    }

    func frame(_ n: Int) -> CVPixelBuffer {
        var canvas: CVPixelBuffer?
        precondition(CVPixelBufferPoolCreatePixelBuffer(nil, drawing, &canvas) == kCVReturnSuccess)
        CVPixelBufferLockBaseAddress(canvas!, [])
        let context = CGContext(data: CVPixelBufferGetBaseAddress(canvas!), width: size.width, height: size.height,
                                bitsPerComponent: 8, bytesPerRow: CVPixelBufferGetBytesPerRow(canvas!),
                                space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        // CoreGraphics puts its origin at the bottom left; region is from the top left, as a pixel buffer's rows are.
        let flipped = CGRect(x: region.minX, y: Double(size.height) - region.maxY, width: region.width, height: region.height)
        context.setFillColor(red: 1, green: 0, blue: 1, alpha: 1)
        context.fill(CGRect(x: 0, y: 0, width: size.width, height: size.height))
        context.setFillColor(red: 0, green: 0.8, blue: 0, alpha: 1)
        context.fill(flipped)
        // A bar across the pane's middle third, moved every frame, so no two frames are alike and no corner is touched.
        let bar = max(8, flipped.width / 16)
        let x = flipped.minX + Double((n * 8) % max(1, Int(flipped.width - bar)))
        context.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
        context.fill(CGRect(x: x, y: flipped.minY + flipped.height / 3, width: bar, height: flipped.height / 3))
        CVPixelBufferUnlockBaseAddress(canvas!, [])
        var target: CVPixelBuffer?
        precondition(CVPixelBufferPoolCreatePixelBuffer(nil, output, &target) == kCVReturnSuccess)
        let status = VTPixelTransferSessionTransferImage(convert, from: canvas!, to: target!)
        precondition(status == noErr, "BGRA to 420v failed: \(status)")
        return target!
    }
}

/// The encoder path checked without the grant: `--source` is the window's size in pixels, `--rect` the pane in it, and
/// frames change at `--fps` until `--still-after` seconds, then stop, as a pane that goes still.
func runSynthetic(_ options: Options, _ results: Results) async throws -> Outcome {
    let seconds = try options.integer("seconds"), fps = try options.integer("fps", default: 30)
    let bitrate = try options.integer("bitrate", default: 342_000)
    let keyframeSeconds = try options.number("keyframe-seconds", default: 2)
    let stillAfter = try options.number("still-after", default: Double(seconds))
    let source = try options.size("source", within: 64...8192)
    let box = try options.size("box", within: 320...4096)
    let streamPath = try options.streamPath()
    let whole = CGRect(x: 0, y: 0, width: source.width, height: source.height)
    let rect = try options.rect("rect")
    if let rect, !whole.contains(rect) { throw UsageError("rect \(json(rect)) is outside the \(source) source") }
    let region = rect ?? whole
    let pane = PixelSize(width: Int(region.width), height: Int(region.height))
    let size = encodeSize(pane: pane, box: box)
    let scaler = Scaler(output: size, crop: rect)
    let pipeline = try Pipeline(source: pane, size: size, scaler: scaler, fps: fps, bitrate: bitrate, keyframeSeconds: keyframeSeconds,
                                seconds: seconds, results: results)
    guard pipeline.usingHardware else { throw UsageError("VideoToolbox did not report its hardware encoder in use") }
    results.write("encode_start", [
        "source": [source.width, source.height], "rect": rect.map(json) ?? NSNull(), "pane": [pane.width, pane.height],
        "box": [box.width, box.height], "size": [size.width, size.height], "scaler": "helper", "fps": fps, "bitrate": bitrate,
        "keyframeSeconds": keyframeSeconds, "stillAfter": stillAfter,
    ])
    let painter = SyntheticSource(size: source, region: region)
    let queue = DispatchQueue(label: "synthetic")
    let start = monotonic()
    queue.sync { pipeline.begin(at: start) }
    results.write("interval_start", ["seconds": seconds])
    var drawn = 0
    let frames = DispatchSource.makeTimerSource(queue: queue)
    frames.schedule(deadline: .now(), repeating: 1.0 / Double(fps))
    frames.setEventHandler {
        let elapsed = monotonic() - start
        guard elapsed < stillAfter else { return }
        pipeline.frame(painter.frame(drawn), at: elapsed)
        drawn += 1
    }
    let ticks = DispatchSource.makeTimerSource(queue: queue)
    ticks.schedule(deadline: .now() + keyframeSeconds, repeating: keyframeSeconds)
    ticks.setEventHandler { pipeline.tick() }
    frames.resume()
    ticks.resume()
    try await Task.sleep(nanoseconds: UInt64(Double(seconds) * 1e9))
    let end = monotonic()
    queue.sync {
        frames.cancel()
        ticks.cancel()
        pipeline.end(at: end)
    }
    results.write("interval_end", ["seconds": end - start])
    return try queue.sync {
        var summary = try pipeline.finish(stream: streamPath, workload: "synthetic")
        summary["drawn"] = drawn
        return .ok(summary)
    }
}
