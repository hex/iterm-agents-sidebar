// ABOUTME: Checks the capture helper's rules that need no capture: how a frame's attachments are read (made by hand here),
// ABOUTME: which frames the encode takes, the per-second counts on one clock, and which window a capture may use.
import CoreMedia
import CoreVideo
import Foundation
import ScreenCaptureKit

/// A 64 by 64 frame whose attachments hold what a test gives, as ScreenCaptureKit's would.
func sample(_ attachments: [SCStreamFrameInfo: Any]) -> CMSampleBuffer {
    var buffer: CVPixelBuffer?
    precondition(CVPixelBufferCreate(nil, 64, 64, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, nil, &buffer) == kCVReturnSuccess)
    var format: CMVideoFormatDescription?
    precondition(CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: buffer!, formatDescriptionOut: &format) == noErr)
    var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: .zero, decodeTimeStamp: .invalid)
    var made: CMSampleBuffer?
    precondition(CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: buffer!, formatDescription: format!,
                                                          sampleTiming: &timing, sampleBufferOut: &made) == noErr)
    let array = CMSampleBufferGetSampleAttachmentsArray(made!, createIfNecessary: true)!
    let dictionary = unsafeBitCast(CFArrayGetValueAtIndex(array, 0), to: CFMutableDictionary.self)
    for (key, value) in attachments {
        CFDictionarySetValue(dictionary, Unmanaged.passUnretained(key.rawValue as CFString).toOpaque(),
                             Unmanaged.passUnretained(value as AnyObject).toOpaque())
    }
    return made!
}

var failures = 0
var checks = 0
func expect(_ what: String, _ seen: String, _ expected: String) {
    checks += 1
    if seen != expected {
        print("FAIL \(what): \(seen), expected \(expected)")
        failures += 1
    }
}
func describe(_ attachment: Attachment<[CGRect]>) -> String { String(describing: attachment.field { $0.map(json) }) }

let complete = SCFrameStatus.complete.rawValue
// The SDK's form (SCStream.h, SCStreamFrameInfoDirtyRects): an array of CGRect boxed in NSValue, in pixels.
let boxed = [NSValue(rect: CGRect(x: 10, y: 20, width: 30, height: 40)), NSValue(rect: CGRect(x: 0, y: 0, width: 2, height: 2))]
expect("dirty rects boxed in NSValue", describe(FrameInfo(sample([.status: complete, .dirtyRects: boxed])).dirtyRects),
       describe(.read([CGRect(x: 10, y: 20, width: 30, height: 40), CGRect(x: 0, y: 0, width: 2, height: 2)])))
expect("no dirty rects", describe(FrameInfo(sample([.status: complete, .dirtyRects: [NSValue]()])).dirtyRects), describe(.read([])))
expect("dirty rects missing", describe(FrameInfo(sample([.status: complete])).dirtyRects), describe(.missing))
// An NSNumber is an NSValue too; read as a rect it would be garbage, so it is unreadable.
let numbers = FrameInfo(sample([.status: complete, .dirtyRects: [NSNumber(value: 3)]])).dirtyRects
expect("dirty rects that are numbers", "\(numbers.value == nil)", "true")
// A rect as a dictionary, the form real frames on macOS 27 carry (a live capture, 2026-12-07), in pixels.
let dictionary = FrameInfo(sample([.status: complete, .dirtyRects: [CGRect(x: 1, y: 2, width: 3, height: 4).dictionaryRepresentation]])).dirtyRects
expect("dirty rects as dictionaries", describe(dictionary), describe(.read([CGRect(x: 1, y: 2, width: 3, height: 4)])))
// A dictionary rect whose field is not a finite number is unreadable, never a crash, nor a NaN for the JSON writer to
// refuse.
func readKind(_ attachment: Attachment<[CGRect]>) -> String {
    switch attachment {
    case .missing: return "missing"
    case .read: return "read"
    case .unreadable: return "unreadable"
    }
}
let notANumber: NSDictionary = ["X": Double.nan, "Y": 2, "Width": 3, "Height": 4]
expect("a dictionary rect holding NaN", readKind(FrameInfo(sample([.status: complete, .dirtyRects: [notANumber]])).dirtyRects), "unreadable")
let stringField: NSDictionary = ["X": "1", "Y": 2, "Width": 3, "Height": 4]
expect("a dictionary rect with a string field", readKind(FrameInfo(sample([.status: complete, .dirtyRects: [stringField]])).dirtyRects),
       "unreadable")

// Decision 2: only a complete frame inside the interval is encoded, and with the filter on only one whose dirty rects
// touch the pane; only a complete frame inside the interval joins the dirty-rect tally.
let pane = CGRect(x: 100, y: 100, width: 200, height: 200)
let inside = [NSValue(rect: CGRect(x: 150, y: 150, width: 10, height: 10))]
let outside = [NSValue(rect: CGRect(x: 0, y: 0, width: 50, height: 50))]
func decision(_ attachments: [SCStreamFrameInfo: Any], filterOn: Bool = true, placement: Placement = .inside(0.5)) -> String {
    let made = decide(FrameInfo(sample(attachments)), placement: placement, dirtyArea: pane, filterOn: filterOn)
    return "\(made.action.rawValue), touches \(made.touchesPane.map(String.init(describing:)) ?? "not read"), tally \(made.tally ?? "none")"
}
expect("started, with a buffer", decision([.status: SCFrameStatus.started.rawValue, .dirtyRects: inside]), "not complete, touches true, tally none")
expect("idle", decision([.status: SCFrameStatus.idle.rawValue]), "not complete, touches not read, tally none")
expect("complete, rects in the pane", decision([.status: complete, .dirtyRects: inside]), "encoded, touches true, tally touches")
expect("complete, rects outside, filter on", decision([.status: complete, .dirtyRects: outside]),
       "dirty rects miss the pane, touches false, tally misses")
expect("complete, rects outside, filter off", decision([.status: complete, .dirtyRects: outside], filterOn: false),
       "encoded, touches false, tally misses")
expect("complete, no rects, filter on", decision([.status: complete, .dirtyRects: [NSValue]()]),
       "dirty rects miss the pane, touches false, tally misses")
expect("complete, rects missing", decision([.status: complete]), "encoded, touches not read, tally notRead")
expect("complete, rects unreadable", decision([.status: complete, .dirtyRects: [NSNumber(value: 1)]]), "encoded, touches not read, tally notRead")
expect("complete, rects in the pane, before the interval", decision([.status: complete, .dirtyRects: inside], placement: .before),
       "outside the interval, touches true, tally none")
expect("complete, rects in the pane, after the interval", decision([.status: complete, .dirtyRects: inside], placement: .after(2.0)),
       "outside the interval, touches true, tally none")

// One clock: seconds from the moment startCapture returned; frames before it and after the last second counted apart.
func show(_ counts: [String: Int]) -> String { counts.sorted { $0.key < $1.key }.map { "\($0.key) \($0.value)" }.joined(separator: ", ") }
func show(_ placement: Placement) -> String {
    switch placement {
    case .before: return "before"
    case .inside(let elapsed): return String(format: "inside %.2f", elapsed)
    case .after(let elapsed): return String(format: "after %.2f", elapsed)
    }
}
let counts = SecondCounts(seconds: 2)
expect("a frame before startCapture returned", show(counts.count("complete", at: 9.9)), "before")
counts.begin(at: 10)
expect("a frame after", show(counts.count("complete", at: 10.5)), "inside 0.50")
expect("a frame in the last second", show(counts.count("complete", at: 11.2)), "inside 1.20")
counts.count("complete", at: 11.9)
expect("a frame at the interval's end", show(counts.count("complete", at: 12.0)), "after 2.00")
counts.stop(at: 12.05)
counts.count("idle", at: 12.1)
expect("rows", counts.rows.map(show).joined(separator: " | "), "complete 1 | complete 2")
expect("apart", "before: \(show(counts.beforeStart)); after: \(show(counts.afterEnd)); totals: \(show(counts.totals))",
       "before: complete 1; after: complete 1, idle 1; totals: complete 5, idle 1")

// The scratch window: named by a marker in its title, never by its frame alone, and refused once it has moved.
let scratch = CGRect(x: 100, y: 50, width: 1200, height: 800)
let listed = [ListedWindow(id: 11, title: "cm-scratch-7f3a", frame: scratch), ListedWindow(id: 12, title: "notes", frame: scratch),
              ListedWindow(id: 13, title: nil, frame: scratch)]
func scratchCheck(_ windows: [ListedWindow], id: Int = 11, frame: CGRect = scratch, marker: String = "cm-scratch-7f3a") -> String {
    scratchWindowProblem(windows, id: id, frame: frame, marker: marker) ?? "ok"
}
expect("the marked window at its frame", scratchCheck(listed), "ok")
expect("within half a point", scratchCheck(listed, frame: scratch.offsetBy(dx: 0.4, dy: -0.4)), "ok")
expect("moved", scratchCheck(listed, frame: scratch.offsetBy(dx: 0, dy: 1)),
       "window 11 is at [100.0, 50.0, 1200.0, 800.0] now, not the [100.0, 51.0, 1200.0, 800.0] given; read its frame again")
expect("another window named", scratchCheck(listed, id: 12),
       "window 12 was named, but the marker 'cm-scratch-7f3a' is in the title of window 11")
expect("two marked", scratchCheck(listed + [ListedWindow(id: 14, title: "cm-scratch-7f3a 2", frame: scratch)]),
       "2 of iTerm2's windows carry the marker 'cm-scratch-7f3a' in their title, windows [11, 14]; exactly one must")
expect("none marked", scratchCheck(Array(listed.dropFirst())),
       "0 of iTerm2's windows carry the marker 'cm-scratch-7f3a' in their title, windows []; exactly one must")
expect("a short marker", scratchCheck(listed, marker: "cm"), "the marker 'cm' is under 8 characters, too easily in another title")
// The window kept from the owner's check has lost the marker, and one of the owner's windows carries it: refused, never
// the owner's window.
expect("the kept window unmarked, another marked", scratchCheck([ListedWindow(id: 11, title: "~", frame: scratch),
                                                                ListedWindow(id: 12, title: "notes cm-scratch-7f3a", frame: scratch)]),
       "window 11 was named, but the marker 'cm-scratch-7f3a' is in the title of window 12")

// The encode's timestamps: each frame and tick at its own time from the interval's start, on a 90 kHz clock, so a tick
// that lands beside a frame moves no later frame; refused at or after the interval's end, as the counts are.
var clock = StreamClock(seconds: 10)
var stamped: [(taken: Double, stamp: Double)] = []
var taken = (0..<300).map { Double($0) / 30 + 0.002 } + [2.0005, 4.0005, 6.0005, 8.0005]
taken.sort()
for time in taken { stamped.append((time, clock.stamp(time)!.seconds)) }
let largest = stamped.map { abs($0.stamp - $0.taken) }.max()!
expect("frames every 1/30 s and ticks at 2 s, largest gap from their time under 1/90,000 s", "\(largest < 1.0 / 90_000)", "true")
expect("the tick at 4 s", String(format: "%.4f", stamped.first { $0.taken == 4.0005 }!.stamp), "4.0005")
var twice = StreamClock(seconds: 10)
expect("two at one time", "\([twice.stamp(0.5)!.value, twice.stamp(0.5)!.value])", "[45000, 45001]")
var last = StreamClock(seconds: 10)
expect("just inside the interval", "\(last.stamp(9.9999)?.value ?? -1)", "899991")
expect("at the interval's end", "\(last.stamp(10.0)?.value ?? -1)", "-1")

// Decision 13's pause: the stream stopped at --pause-at and started again at --resume-at, in order, inside the interval.
func pauseCheck(_ pauseAt: Double?, _ resumeAt: Double?, seconds: Int = 30) -> String {
    do {
        return try PauseSchedule.parse(pauseAt: pauseAt, resumeAt: resumeAt, seconds: seconds)
            .map { "pause at \($0.pauseAt) s, resume at \($0.resumeAt) s" } ?? "no pause"
    } catch {
        return "\(error)"
    }
}
expect("no pause", pauseCheck(nil, nil), "no pause")
expect("a pause and a resume inside the interval", pauseCheck(5, 20), "pause at 5.0 s, resume at 20.0 s")
expect("a pause without a resume", pauseCheck(5, nil), "--pause-at and --resume-at go together")
expect("a resume without a pause", pauseCheck(nil, 20), "--pause-at and --resume-at go together")
expect("a resume before the pause", pauseCheck(20, 5), "--resume-at 5.0 must come after --pause-at 20.0")
expect("a resume at the pause", pauseCheck(5, 5), "--resume-at 5.0 must come after --pause-at 5.0")
expect("a resume at the interval's end", pauseCheck(5, 30), "--resume-at 30.0 must fall inside the 30 s interval")

if failures > 0 { exit(1) }
print("OK \(checks) checks")
