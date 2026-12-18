// ABOUTME: One engine's memory alone in its process: a launch mounts one view once and streams Claude Code into it.
// ABOUTME: Samples the footprint every second through 60 s of streaming and after 6 s idle; writes termbench-memory-<engine>.json.
import QuartzCore
import TermBenchKit
import UIKit

struct MemoryReport: Codable {
    let run: RunInfo
    let engine: String
    let streamingSeconds: Double
    /// Footprint with the recordings loaded and no engine yet, in MB.
    let beforeMount: Double
    /// Footprint with the view mounted and Claude Code's stream drawn up to its cleared mark, in MB.
    let mounted: Double
    /// About one sample a second while Claude Code streams at its recorded pace: [seconds since streaming began, MB].
    let streaming: [[Double]]
    /// Footprint after the last streamed byte, in MB.
    let streamingEnd: Double
    let streamingCPUPercentOfOneCore: Double
    let streamingMissedFrames: Int
    /// Footprint after 6 s with nothing arriving, in MB.
    let idle: Double
}

enum MemoryRun {
    static let streamingSeconds = 60.0
    static let idleSeconds = 6.0

    @MainActor
    static func run(_ kind: EngineKind, host: BenchViewController) async {
        UIApplication.shared.isIdleTimerDisabled = true
        host.status.text = "memory · \(kind.label)"
        print("TERMBENCH-STEP memory \(kind.rawValue)")
        fflush(stdout)
        let probe = DisplayProbe()
        probe.start()
        let claude: Recording
        do { claude = try Recording.load("claude", from: host.recordings) } catch {
            fatalError("the claude recording did not load: \(error)")
        }
        try? await Task.sleep(for: .seconds(1))
        let beforeMount = footprintMegabytes()
        let engine = await host.mount(kind, grid: claude, probe: probe)
        engine.feed(claude.bytes[0..<claude.mark("cleared").offset])
        try? await Task.sleep(for: .seconds(1))
        let mounted = footprintMegabytes()

        var streaming: [[Double]] = []
        probe.resetCounts()
        let cpu = ProcessMeter.cpuSeconds()
        let start = CACurrentMediaTime()
        await replayClaudeStreaming(into: engine, recording: claude, for: streamingSeconds) { elapsed in
            streaming.append([elapsed, footprintMegabytes()])
        }
        let wall = CACurrentMediaTime() - start
        let cpuPercent = (ProcessMeter.cpuSeconds() - cpu) / wall * 100
        let streamingEnd = footprintMegabytes()
        let missed = probe.missedFrames
        try? await Task.sleep(for: .seconds(idleSeconds))
        let idle = footprintMegabytes()

        finishRun(writing: MemoryReport(run: RunInfo.current(), engine: kind.rawValue, streamingSeconds: wall,
                                        beforeMount: beforeMount, mounted: mounted, streaming: streaming,
                                        streamingEnd: streamingEnd, streamingCPUPercentOfOneCore: cpuPercent,
                                        streamingMissedFrames: missed, idle: idle),
                  to: "termbench-memory-\(kind.rawValue).json")
    }
}
