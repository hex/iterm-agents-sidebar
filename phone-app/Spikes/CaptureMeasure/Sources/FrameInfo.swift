// ABOUTME: What one captured frame carries, read from its ScreenCaptureKit attachments, and the counts of frames by second.
// ABOUTME: Pure of any capture, so HelperCheck can feed it sample buffers made by hand.
import CoreMedia
import Foundation
import ScreenCaptureKit

/// An attachment as the frame carried it: missing, read, or present in a shape this helper does not read, which the
/// results keep as its description rather than as missing.
enum Attachment<Value> {
    case missing
    case read(Value)
    case unreadable(String)

    init(_ raw: Any?, _ parse: (Any) -> Value?) {
        guard let raw else { self = .missing; return }
        self = parse(raw).map { .read($0) } ?? .unreadable(String(describing: raw))
    }

    var value: Value? {
        if case .read(let value) = self { return value }
        return nil
    }

    func field(_ write: (Value) -> Any) -> Any {
        switch self {
        case .missing: return NSNull()
        case .read(let value): return write(value)
        case .unreadable(let text): return "unreadable: \(text)"
        }
    }
}

/// The content rect: a CGRect's dictionary representation (X, Y, Width, Height), as Apple's capture sample code reads
/// it. Each field must be a finite number, or the rect is unreadable: CGRect(dictionaryRepresentation:) raises an
/// uncaught exception on a field that is not a number, and passes a NaN the results file cannot hold.
func parseRect(_ raw: Any) -> CGRect? {
    guard let dictionary = raw as? NSDictionary else { return nil }
    let fields = ["X", "Y", "Width", "Height"].compactMap { (dictionary[$0] as? NSNumber)?.doubleValue }.filter(\.isFinite)
    guard fields.count == 4 else { return nil }
    return CGRect(x: fields[0], y: fields[1], width: fields[2], height: fields[3])
}

/// One dirty rect as SCStream.h documents it: a CGRect boxed in NSValue, in pixels. An NSNumber is an NSValue too, so
/// the boxed type is checked before the rect is read.
func parseBoxedRect(_ raw: Any) -> CGRect? {
    guard let value = raw as? NSValue, String(cString: value.objCType).hasPrefix("{CGRect=") else { return nil }
    return value.rectValue
}

struct FrameInfo {
    let status: Attachment<SCFrameStatus>
    /// Missing is not the same as an empty list; with the filter on, a frame whose dirty rects are missing or
    /// unreadable is encoded, so no change is lost to a shape this helper cannot read.
    let dirtyRects: Attachment<[CGRect]>
    let contentRect: Attachment<CGRect>
    let contentScale: Double?
    let scaleFactor: Double?
    let displayTime: UInt64?
    let pixelBuffer: CVPixelBuffer?

    init(_ sample: CMSampleBuffer) {
        let attachments = (CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first ?? [:]
        status = Attachment(attachments[.status]) { ($0 as? Int).flatMap(SCFrameStatus.init(rawValue:)) }
        dirtyRects = Attachment(attachments[.dirtyRects]) { raw in
            guard let list = raw as? [Any] else { return nil }
            // SCStream.h documents CGRects boxed in NSValue; frames on macOS 27 carry CGRect dictionaries (X, Y,
            // Width, Height) in the buffer's pixels instead, so both forms are read.
            let rects = list.compactMap { parseBoxedRect($0) ?? parseRect($0) }
            return rects.count == list.count ? rects : nil
        }
        contentRect = Attachment(attachments[.contentRect], parseRect)
        contentScale = attachments[.contentScale] as? Double
        scaleFactor = attachments[.scaleFactor] as? Double
        displayTime = attachments[.displayTime] as? UInt64
        pixelBuffer = CMSampleBufferGetImageBuffer(sample)
    }

    var statusName: String {
        let status: SCFrameStatus
        switch self.status {
        case .missing: return "none"
        case .unreadable(let text): return "unreadable: \(text)"
        case .read(let value): status = value
        }
        switch status {
        case .complete: return "complete"
        case .idle: return "idle"
        case .blank: return "blank"
        case .suspended: return "suspended"
        case .started: return "started"
        case .stopped: return "stopped"
        @unknown default: return "raw \(status.rawValue)"
        }
    }

    var fields: [String: Any] {
        [
            "status": statusName, "dirtyRects": dirtyRects.field { $0.map(json) },
            "contentRect": contentRect.field(json), "contentScale": contentScale ?? NSNull(),
            "scaleFactor": scaleFactor ?? NSNull(), "displayTime": displayTime.map { Int($0) } ?? NSNull(),
            "buffer": pixelBuffer.map { [CVPixelBufferGetWidth($0), CVPixelBufferGetHeight($0)] } ?? NSNull(),
        ]
    }
}

enum EncodeAction: String {
    case outsideInterval = "outside the interval"
    case notComplete = "not complete"
    case noBuffer = "complete without a buffer"
    case missesPane = "dirty rects miss the pane"
    case encoded
}

/// What the encode does with a frame, and whether its dirty rects touch the pane: nil when they were missing or
/// unreadable, so a frame the filter could not judge never counts as one it judged. Recorded with the filter off too,
/// so a filter-off run shows which frames the filter would drop. `tally` is the end line's dirty-rect count the frame
/// joins, "touches", "misses" or "notRead", for a complete frame inside the interval, and nil for any other.
struct EncodeDecision {
    let action: EncodeAction
    let touchesPane: Bool?
    let tally: String?
}

/// Decision 2: only a `complete` frame inside the interval is encoded (ScreenCaptureKit marks an unchanged one `idle`,
/// and the design takes no `started` frame either), and with the filter on only one whose dirty rects touch
/// `dirtyArea`, in the frame's pixels. A frame whose rects could not be read is encoded, so no change is lost to a
/// shape not read. A frame outside the interval reaches neither the encoder nor the tally, so the stream, its bitrate
/// and the tally cover the counted seconds alone.
func decide(_ info: FrameInfo, placement: Placement, dirtyArea: CGRect, filterOn: Bool) -> EncodeDecision {
    let touches = info.dirtyRects.value.map { $0.contains { $0.intersects(dirtyArea) } }
    guard case .inside = placement else { return EncodeDecision(action: .outsideInterval, touchesPane: touches, tally: nil) }
    guard info.status.value == .complete else { return EncodeDecision(action: .notComplete, touchesPane: touches, tally: nil) }
    let tally = touches.map { $0 ? "touches" : "misses" } ?? "notRead"
    guard info.pixelBuffer != nil else { return EncodeDecision(action: .noBuffer, touchesPane: touches, tally: tally) }
    if filterOn && touches == false { return EncodeDecision(action: .missesPane, touchesPane: false, tally: tally) }
    return EncodeDecision(action: .encoded, touchesPane: touches, tally: tally)
}

/// Where a frame fell against the interval: before startCapture returned, in one of its seconds, or at or after its
/// last second or its stop; with its seconds since startCapture returned once there is an origin.
enum Placement {
    case before
    case inside(Double)
    case after(Double)

    var elapsed: Double? {
        switch self {
        case .before: return nil
        case .inside(let elapsed), .after(let elapsed): return elapsed
        }
    }
}

/// Frames by status for each whole second from the moment startCapture returned, the clock the run's length is
/// measured on. A frame before that moment, or at or after the run's last second or its stop, is counted apart, so the
/// totals are the rows plus the two. Call it from the capture queue.
final class SecondCounts {
    let seconds: Int
    private var origin: Double?
    private var stopped: Double?
    private(set) var rows: [[String: Int]]
    private(set) var beforeStart: [String: Int] = [:]
    private(set) var afterEnd: [String: Int] = [:]
    private(set) var totals: [String: Int] = [:]

    init(seconds: Int) {
        self.seconds = seconds
        rows = Array(repeating: [:], count: seconds)
    }

    func begin(at time: Double) {
        precondition(origin == nil, "the count began twice")
        origin = time
    }

    func stop(at time: Double) {
        precondition(origin != nil && stopped == nil, "the count stopped before it began, or twice")
        stopped = time
    }

    /// Counts the frame where it fell, and says where.
    @discardableResult
    func count(_ status: String, at time: Double) -> Placement {
        totals[status, default: 0] += 1
        guard let origin else {
            beforeStart[status, default: 0] += 1
            return .before
        }
        let elapsed = time - origin
        if elapsed >= Double(seconds) || stopped.map({ time >= $0 }) == true {
            afterEnd[status, default: 0] += 1
            return .after(elapsed)
        }
        rows[Int(elapsed)][status, default: 0] += 1
        return .inside(elapsed)
    }

    /// One line for every second of the run, a second with no frame included.
    func write(to results: Results) {
        for (second, counts) in rows.enumerated() { results.write("second", ["second": second, "counts": counts]) }
    }

    var summary: [String: Any] { ["totals": totals, "beforeStart": beforeStart, "afterEnd": afterEnd] }
}
