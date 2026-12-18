// ABOUTME: The modes that read ScreenCaptureKit's window list: iTerm2's windows with the displays, and the cost of a read.
// ABOUTME: Also the grant watch, which reads the grant once a second without asking for it, for section 6, item 3.
import CoreGraphics
import Foundation
import ScreenCaptureKit

let itermBundleID = "com.googlecode.iterm2"

func readContent() async throws -> SCShareableContent {
    // Off-screen windows too: a minimised window or one on another Space is what item 5 looks for.
    try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
}

func itermWindows(in content: SCShareableContent) -> [SCWindow] {
    content.windows.filter { $0.owningApplication?.bundleIdentifier == itermBundleID }
}

func describe(_ window: SCWindow) -> [String: Any] {
    [
        "windowID": Int(window.windowID), "frame": json(window.frame), "title": window.title ?? NSNull(),
        "isOnScreen": window.isOnScreen, "isActive": window.isActive, "layer": window.windowLayer,
        "pid": window.owningApplication.map { Int($0.processID) } ?? NSNull(),
    ]
}

func describe(_ display: SCDisplay) -> [String: Any] {
    [
        "displayID": Int(display.displayID), "frame": json(display.frame), "width": display.width, "height": display.height,
        "cgBounds": json(CGDisplayBounds(display.displayID)), "isMain": CGDisplayIsMain(display.displayID) != 0,
    ]
}

func sleep(until due: Double) async throws {
    let wait = due - monotonic()
    if wait > 0 { try await Task.sleep(nanoseconds: UInt64(wait * 1e9)) }
}

/// One read, or a read every `--every` seconds for `--seconds`: the second form pairs SCWindow.title in time with the
/// title variables the iTerm2 script reads (section 6, item 1).
func runWindows(_ options: Options, _ results: Results) async throws -> Outcome {
    let repeated = options.optionalString("every") != nil || options.optionalString("seconds") != nil
    let every = repeated ? try options.number("every") : 1
    let reads = repeated ? max(1, Int((try options.number("seconds")) / every)) : 1
    let start = monotonic()
    var slowest = 0.0
    for read in 0..<reads {
        try await sleep(until: start + Double(read) * every)
        let began = monotonic()
        let content = try await readContent()
        let readMs = (monotonic() - began) * 1000
        slowest = max(slowest, readMs)
        results.write("windows", [
            "read": read, "readMs": readMs, "displays": content.displays.map(describe),
            "windows": itermWindows(in: content).map(describe),
        ])
    }
    return .ok(["reads": reads, "slowestReadMs": slowest])
}

/// Section 6, item 4: an SCShareableContent read once a second, its wall time and this process's CPU for it.
func runContentCost(_ options: Options, _ results: Results) async throws -> Outcome {
    let seconds = try options.integer("seconds")
    let start = monotonic()
    results.write("interval_start", ["seconds": seconds])
    var readMs: [Double] = []
    var cpuMs: [Double] = []
    for read in 0..<seconds {
        try await sleep(until: start + Double(read))
        let cpu = processCpuSeconds()
        let began = monotonic()
        let content = try await readContent()
        readMs.append((monotonic() - began) * 1000)
        cpuMs.append((processCpuSeconds() - cpu) * 1000)
        results.write("content_read", [
            "read": read, "readMs": readMs.last!, "cpuMs": cpuMs.last!, "windows": content.windows.count,
            "itermWindows": itermWindows(in: content).count,
        ])
    }
    results.write("interval_end", ["seconds": monotonic() - start])
    let sorted = readMs.sorted()
    return .ok(["reads": seconds, "readMsMedian": sorted[sorted.count / 2], "readMsMax": sorted.last!,
                "cpuMsMean": cpuMs.reduce(0, +) / Double(cpuMs.count)])
}

/// Section 6, item 3: whether a running helper sees a grant made in System Settings without a relaunch.
func runGrantWatch(_ options: Options, _ results: Results) async throws -> Outcome {
    let seconds = try options.integer("seconds")
    let start = monotonic()
    var last: Bool?
    var changes = 0
    for read in 0...seconds {
        try await sleep(until: start + Double(read))
        let granted = CGPreflightScreenCaptureAccess()
        let changed = last.map { $0 != granted } ?? false
        if changed { changes += 1 }
        results.write("grant", ["read": read, "granted": granted, "changed": changed])
        last = granted
    }
    return .ok(["reads": seconds + 1, "changes": changes, "lastGranted": last!])
}
