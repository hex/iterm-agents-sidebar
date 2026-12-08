// ABOUTME: The automatic benchmark: every engine through the same replays, rounds interleaved, numbers to JSON.
// ABOUTME: Writes Documents/termbench-results.json, where run-bench.sh copies it from, and exits.
// ABOUTME: Also holds what every run shares: where it ran, the paced Claude Code replay, and the report's write and exit.
import Foundation
import QuartzCore
import TermBenchKit
import UIKit

struct Metric: Codable {
    let name: String
    let engine: String
    let unit: String
    var samples: [Double]
}

struct Correctness: Codable {
    let engine: String
    let recording: String
    let mark: String
    let comparison: ScreenComparison
    let screenshot: String
}

struct KeyBytes: Codable {
    let engine: String
    let state: String
    let key: String
    let sent: String
    let xterm: String
    /// `engine` when the engine's encoder or terminal picked the bytes; `app` when the bench sends fixed bytes,
    /// which compare with xterm's by construction and check nothing.
    let chosenBy: KeyBytesSource
}

/// Where a run happened and what it ran.
struct RunInfo: Codable {
    let device: String
    let system: String
    let simulator: Bool
    let configuration: String

    @MainActor
    static func current() -> RunInfo {
        var system = utsname()
        uname(&system)
        let machine = withUnsafeBytes(of: &system.machine) { String(decoding: $0.prefix(while: { $0 != 0 }), as: UTF8.self) }
        #if targetEnvironment(simulator)
        let simulator = true
        let device = "Simulator (\(machine) host)"
        #else
        let simulator = false
        let device = machine
        #endif
        #if DEBUG
        let configuration = "Debug"
        #else
        let configuration = "Release"
        #endif
        return RunInfo(device: device, system: "\(UIDevice.current.systemName) \(UIDevice.current.systemVersion)",
                       simulator: simulator, configuration: configuration)
    }
}

struct Report: Codable {
    let device: String
    let system: String
    let simulator: Bool
    let configuration: String
    let rounds: Int
    var metrics: [Metric] = []
    var correctness: [Correctness] = []
    var keys: [KeyBytes] = []
}

@MainActor
final class BenchSuite {
    static let rounds = 5
    nonisolated static let chunkSize = 16 * 1024
    static let pacedSeconds = 6.0

    private let host: BenchViewController
    private let probe = DisplayProbe()
    private var report: Report
    private var sentinelCount = 0
    private let claude: Recording
    private let codex: Recording
    private let shell: Recording
    private let heavyRaw: Recording
    /// The heavy replays: tmux's stream stops at its "heavy" mark, before the exit that clears the screen.
    private let seqStreams: [(name: String, recording: Recording, bytes: ArraySlice<UInt8>)]
    private let screens: URL

    init(host: BenchViewController) {
        self.host = host
        let directory = host.recordings
        do {
            claude = try Recording.load("claude", from: directory)
            codex = try Recording.load("codex", from: directory)
            shell = try Recording.load("shell", from: directory)
            heavyRaw = try Recording.loadRaw("heavy-raw", from: directory, grid: shell)
        } catch {
            fatalError("recordings did not load: \(error)")
        }
        seqStreams = [
            ("seq 1 200000 through tmux", shell, shell.bytes[0..<shell.mark("heavy").offset]),
            ("seq 1 200000 raw", heavyRaw, heavyRaw.bytes[...]),
        ]
        let run = RunInfo.current()
        report = Report(device: run.device, system: run.system, simulator: run.simulator,
                        configuration: run.configuration, rounds: Self.rounds)
        screens = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("screens")
        try? FileManager.default.removeItem(at: screens)
        try! FileManager.default.createDirectory(at: screens, withIntermediateDirectories: true)
    }

    func run() async {
        probe.start()
        UIApplication.shared.isIdleTimerDisabled = true
        say("correctness")
        for kind in EngineKind.allCases { await correctness(kind) }
        say("keys")
        for kind in EngineKind.allCases { await keys(kind) }
        for round in 0..<Self.rounds {
            let order = (0..<EngineKind.allCases.count).map { EngineKind.allCases[($0 + round) % EngineKind.allCases.count] }
            for kind in order {
                say("round \(round + 1)/\(Self.rounds) · \(kind.label)")
                await firstFrame(kind, claude, mark: "prompt", name: "first frame, Claude Code prompt")
                await firstFrame(kind, codex, mark: "prompt", name: "first frame, Codex prompt")
                for stream in seqStreams { await throughput(kind, stream.recording, stream.bytes, name: stream.name) }
                await streamingAndIdle(kind)
            }
            await headless(round: round)
        }
        finish()
    }

    // MARK: Workloads

    private func correctness(_ kind: EngineKind) async {
        for recording in [claude, codex, shell] {
            for mark in recording.marks {
                let engine = await host.mount(kind, grid: recording, probe: probe)
                _ = await feedUntilParsed(engine, recording.bytes[0..<mark.offset], chunked: false)
                _ = await probe.nextFrame()
                _ = await probe.nextFrame()
                let comparison = ScreenComparison(expected: mark.screen,
                                                  actual: Array(engine.screenRows().prefix(recording.rows - 1)))
                let file = "\(kind.rawValue)-\(recording.scenario)-\(mark.name).png"
                let image = UIGraphicsImageRenderer(bounds: host.stage.bounds).image { _ in
                    host.stage.drawHierarchy(in: host.stage.bounds, afterScreenUpdates: true)
                }
                try! image.pngData()!.write(to: screens.appendingPathComponent(file))
                report.correctness.append(Correctness(engine: kind.rawValue, recording: recording.scenario,
                                                      mark: mark.name, comparison: comparison, screenshot: file))
            }
        }
    }

    private func keys(_ kind: EngineKind) async {
        let engine = await host.mount(kind, grid: claude, probe: probe)
        for (state, applicationCursor) in [("fresh", false), ("after tmux attach", true)] {
            if applicationCursor {
                _ = await feedUntilParsed(engine, claude.bytes[0..<claude.mark("prompt").offset], chunked: false)
                try? await Task.sleep(for: .milliseconds(200))
            }
            for key in BenchKey.allCases {
                var captured: [UInt8] = []
                engine.onSend = { captured += $0 }
                engine.press(key)
                report.keys.append(KeyBytes(engine: kind.rawValue, state: state, key: key.rawValue, sent: hex(captured),
                                            xterm: hex(key.xtermBytes(applicationCursor: applicationCursor)),
                                            chosenBy: engine.source(of: key)))
            }
        }
    }

    private func firstFrame(_ kind: EngineKind, _ recording: Recording, mark: String, name: String) async {
        let engine = await host.mount(kind, grid: recording, probe: probe)
        let start = CACurrentMediaTime()
        _ = await feedUntilParsed(engine, recording.bytes[0..<recording.mark(mark).offset], chunked: false)
        let presented = await probe.nextFrame()
        record(name, kind, "ms", (presented - start) * 1000)
    }

    private func throughput(_ kind: EngineKind, _ recording: Recording, _ bytes: ArraySlice<UInt8>, name: String) async {
        let engine = await host.mount(kind, grid: recording, probe: probe)
        probe.resetCounts()
        let cpu = ProcessMeter.cpuSeconds()
        let start = CACurrentMediaTime()
        let parsed = await feedUntilParsed(engine, bytes, chunked: true)
        let presented = await probe.nextFrame()
        let wall = presented - start
        record("\(name): until parsed", kind, "ms", (parsed - start) * 1000)
        record("\(name): until the next frame is due", kind, "ms", wall * 1000)
        record("\(name): missed frames", kind, "frames", Double(probe.missedFrames))
        record("\(name): CPU", kind, "% of one core", (ProcessMeter.cpuSeconds() - cpu) / wall * 100)
        record("\(name): footprint at end", kind, "MB", footprintMegabytes())
        let rows = engine.screenRows()
        guard rows.contains("200000") else { fatalError("\(kind.label) does not show 200000 after \(name): \(rows.suffix(6))") }
    }

    private func streamingAndIdle(_ kind: EngineKind) async {
        let engine = await host.mount(kind, grid: claude, probe: probe)
        let cleared = claude.mark("cleared").offset
        _ = await feedUntilParsed(engine, claude.bytes[0..<cleared], chunked: false)
        probe.resetCounts()
        var cpu = ProcessMeter.cpuSeconds()
        var start = CACurrentMediaTime()
        await replayClaudeStreaming(into: engine, recording: claude, for: Self.pacedSeconds)
        var wall = CACurrentMediaTime() - start
        record("Claude Code streaming, paced: CPU", kind, "% of one core", (ProcessMeter.cpuSeconds() - cpu) / wall * 100)
        record("Claude Code streaming, paced: missed frames", kind, "frames", Double(probe.missedFrames))
        record("Claude Code streaming, paced: footprint at end", kind, "MB", footprintMegabytes())
        try? await Task.sleep(for: .seconds(1))
        cpu = ProcessMeter.cpuSeconds()
        start = CACurrentMediaTime()
        probe.resetCounts()
        try? await Task.sleep(for: .seconds(Self.pacedSeconds))
        wall = CACurrentMediaTime() - start
        record("idle at the Claude Code prompt: CPU", kind, "% of one core", (ProcessMeter.cpuSeconds() - cpu) / wall * 100)
        record("idle at the Claude Code prompt: footprint", kind, "MB", footprintMegabytes())
    }

    /// Parse-only speed: each engine's core with no view, on one background thread. The first parse of a round runs
    /// slower whatever the engine, so the engine that opens alternates by round, and each sample's name carries its
    /// place in the round: only samples from the same place compare.
    private func headless(round: Int) async {
        say("round \(round + 1)/\(Self.rounds) · headless parse")
        let engines = round % 2 == 0 ? ["swiftterm", "ghostty"] : ["ghostty", "swiftterm"]
        var place = 0
        for (name, recording, streamBytes) in seqStreams {
            let bytes = Array(streamBytes)
            for engine in engines {
                place += 1
                let seconds = await Task.detached(priority: .userInitiated) { () -> Double in
                    let feed: (ArraySlice<UInt8>) -> Void
                    let screen: () -> [String]
                    if engine == "ghostty" {
                        let core = try! GhosttyCore(cols: recording.cols, rows: recording.rows, scrollbackLines: 500)
                        feed = core.write
                        screen = core.screenRows
                    } else {
                        let core = SwiftTermCore(cols: recording.cols, rows: recording.rows, scrollbackLines: 500)
                        feed = core.write
                        screen = core.screenRows
                    }
                    let start = CACurrentMediaTime()
                    var offset = 0
                    while offset < bytes.count {
                        let end = min(offset + BenchSuite.chunkSize, bytes.count)
                        feed(bytes[offset..<end])
                        offset = end
                    }
                    let seconds = CACurrentMediaTime() - start
                    guard screen().contains("200000") else { fatalError("\(engine) headless did not reach 200000: \(screen().suffix(6))") }
                    return seconds
                }.value
                record("\(name): parse only, parse \(place) of the round", EngineKind(rawValue: engine)!, "MB/s",
                       Double(bytes.count) / seconds / 1_000_000)
            }
        }
    }

    // MARK: Plumbing

    /// Feeds `bytes` then a title no recording sets, and returns the time the engine reported that title:
    /// the moment every byte before it was parsed. Chunked feeds come from a background thread in 16 KiB pieces,
    /// as a WebSocket's messages would.
    private func feedUntilParsed(_ engine: TerminalEngine, _ bytes: ArraySlice<UInt8>, chunked: Bool) async -> CFTimeInterval {
        sentinelCount += 1
        let sentinel = "termbench-\(sentinelCount)"
        let marker = Array("\u{1b}]2;\(sentinel)\u{07}".utf8)
        return await withCheckedContinuation { continuation in
            var resumed = false
            engine.onTitle = { title in
                guard title == sentinel, !resumed else { return }
                resumed = true
                continuation.resume(returning: CACurrentMediaTime())
            }
            if chunked {
                // TerminalEngine.feed is safe from any thread and keeps byte order; nothing else of the engine is used here.
                nonisolated(unsafe) let engine = engine
                DispatchQueue.global(qos: .userInitiated).async {
                    var offset = bytes.startIndex
                    while offset < bytes.endIndex {
                        let end = min(offset + Self.chunkSize, bytes.endIndex)
                        engine.feed(bytes[offset..<end])
                        offset = end
                    }
                    engine.feed(marker[...])
                }
            } else {
                engine.feed(bytes)
                engine.feed(marker[...])
            }
        }
    }

    private func record(_ name: String, _ kind: EngineKind, _ unit: String, _ value: Double) {
        if let index = report.metrics.firstIndex(where: { $0.name == name && $0.engine == kind.rawValue }) {
            report.metrics[index].samples.append(value)
        } else {
            report.metrics.append(Metric(name: name, engine: kind.rawValue, unit: unit, samples: [value]))
        }
    }

    private func say(_ text: String) {
        host.status.text = text
        print("TERMBENCH-STEP \(text)")
        fflush(stdout)
    }

    private func finish() {
        finishRun(writing: report, to: "termbench-results.json")
    }
}

// MARK: Shared by every run

func footprintMegabytes() -> Double {
    Double(ProcessMeter.footprintBytes()) / 1_048_576
}

/// Replays Claude Code's streaming reply, from its cleared mark to its streaming mark, at its recorded pace and in a
/// loop, until `seconds` have passed. `eachSecond` runs after the first feed past each whole second, with the seconds
/// since the replay began.
@MainActor
func replayClaudeStreaming(into engine: TerminalEngine, recording claude: Recording, for seconds: Double,
                           eachSecond: (Double) -> Void = { _ in }) async {
    let segment = claude.pacedChunks(from: claude.mark("cleared").offset, to: claude.mark("streaming").offset)
    let first = segment[0].atMilliseconds
    let start = CACurrentMediaTime()
    var nextSecond = 1.0
    while CACurrentMediaTime() - start < seconds {
        let loopStart = CACurrentMediaTime()
        for chunk in segment {
            let due = loopStart + (chunk.atMilliseconds - first) / 1000
            let wait = due - CACurrentMediaTime()
            if wait > 0 { try? await Task.sleep(for: .milliseconds(Int(wait * 1000))) }
            engine.feed(chunk.bytes)
            let elapsed = CACurrentMediaTime() - start
            if elapsed >= nextSecond {
                eachSecond(elapsed)
                nextSecond = elapsed.rounded(.down) + 1
            }
        }
    }
}

/// Writes `report` to Documents/`name`, says so on the console, and ends the app.
@MainActor
func finishRun(writing report: some Encodable, to name: String) -> Never {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    let data = try! encoder.encode(report)
    let url = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent(name)
    try! data.write(to: url)
    // The report stays out of the console: under `simctl launch --console`, writing it blocked in __write_nocancel.
    print("TERMBENCH-DONE \(url.path)")
    fflush(stdout)
    // run-bench.sh waits for the app's process to end.
    exit(0)
}
