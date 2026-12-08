// ABOUTME: The video decode spike's screen: the display layer, a Run button, and each stream's summary.
// ABOUTME: Launched with -autorun it runs the plan at once; with -exit it quits when done, for scripted runs; -streams a,b
// ABOUTME: runs only the streams named.
import AVFoundation
import SwiftUI
import UIKit

@main
struct VideoDecodeApp: App {
    init() { setvbuf(stdout, nil, _IOLBF, 0) }

    var body: some Scene {
        WindowGroup { SpikeScreen() }
    }
}

final class LayerView: UIView {
    override class var layerClass: AnyClass { AVSampleBufferDisplayLayer.self }
    var displayLayer: AVSampleBufferDisplayLayer { layer as! AVSampleBufferDisplayLayer }
}

struct DisplayLayerView: UIViewRepresentable {
    let view: LayerView
    func makeUIView(context: Context) -> LayerView {
        view.displayLayer.videoGravity = .resizeAspect
        view.backgroundColor = .black
        return view
    }
    func updateUIView(_ uiView: LayerView, context: Context) {}
}

final class SpikeModel: ObservableObject {
    @Published var status = "Ready"
    @Published var summary: [String] = []
    @Published var running = false
    let layerView = LayerView()

    var runs: Int {
        let arguments = ProcessInfo.processInfo.arguments
        if let at = arguments.firstIndex(of: "-runs"), at + 1 < arguments.count, let value = Int(arguments[at + 1]) { return value }
        return 5
    }

    /// The streams -streams names, comma-separated, or nil to run every stream.
    var streams: [String]? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let at = arguments.firstIndex(of: "-streams") else { return nil }
        guard at + 1 < arguments.count else { return [] }
        return arguments[at + 1].split(separator: ",").map(String.init)
    }

    func run(exitWhenDone: Bool) {
        guard !running else { return }
        running = true
        // A phone that locks itself mid-plan suspends the app and stops the run; the screen stays on until it ends.
        UIApplication.shared.isIdleTimerDisabled = true
        let folder = Bundle.main.resourceURL!.appendingPathComponent("Streams")
        let runner = Runner(folder: folder, layer: layerView.displayLayer) { text in
            DispatchQueue.main.async { self.status = text }
        }
        let runs = self.runs, streams = self.streams
        Thread.detachNewThread {
            Thread.current.qualityOfService = .userInteractive
            do {
                let results = try runner.runPlan(runs: runs, only: streams)
                let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
                try Runner.json.encode(results).write(to: documents.appendingPathComponent("results.json"))
                let lines = Self.summarise(results)
                lines.forEach { print("SUMMARY \($0)") }
                print("DONE \(results.count) runs")
                DispatchQueue.main.async {
                    self.summary = lines
                    self.status = "Done: \(results.count) runs, results.json in Documents"
                    self.running = false
                    UIApplication.shared.isIdleTimerDisabled = false
                    if exitWhenDone { exit(0) }
                }
            } catch {
                print("FAILED \(error)")
                DispatchQueue.main.async {
                    self.status = "Failed: \(error)"
                    self.running = false
                    UIApplication.shared.isIdleTimerDisabled = false
                    if exitWhenDone { exit(1) }
                }
            }
        }
    }

    /// One line per stream and mode: medians over runs, with the range across runs.
    static func summarise(_ results: [RunResult]) -> [String] {
        let groups = Dictionary(grouping: results) { "\($0.stream) \($0.mode.rawValue)" }
        return groups.keys.sorted().map { key in
            let group = groups[key]!
            func range(_ values: [Double], _ format: String) -> String {
                String(format: "\(format) [\(format)–\(format)]", percentile(values, 0.5), values.min()!, values.max()!)
            }
            let issues = group.map { $0.errors + $0.decoderDropped + $0.markerWrong + $0.markerCorrupt + $0.markerUnread }.reduce(0, +)
            return "\(key): runs \(group.count), decode ms median \(range(group.map(\.decodeMsMedian), "%.2f")) p95 \(range(group.map(\.decodeMsP95), "%.2f")) p99 \(range(group.map(\.decodeMsP99), "%.2f")), late \(group.map(\.late)), cpu % \(range(group.map(\.cpuPercent), "%.1f")), footprint growth MB \(range(group.map { $0.footprintMaxMB - $0.footprintStartMB }, "%.1f")), skipped \(group.map(\.skipped)), errors \(group.map(\.errors)), marker wrong \(group.map(\.markerWrong)) corrupt \(group.map(\.markerCorrupt)) stale \(group.map(\.markerStale)), errors+drops+marker \(issues), layer failed \(group.contains { $0.layerFailed })"
        }
    }
}

struct SpikeScreen: View {
    @StateObject private var model = SpikeModel()

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            DisplayLayerView(view: model.layerView)
                .aspectRatio(1.6, contentMode: .fit)
            Text(model.status).font(.footnote.monospaced())
            Button(model.running ? "Running…" : "Run \(model.runs) rounds") { model.run(exitWhenDone: false) }
                .disabled(model.running)
            ScrollView {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(model.summary, id: \.self) { Text($0).font(.caption2.monospaced()) }
                }
            }
        }
        .padding()
        .onAppear {
            let arguments = ProcessInfo.processInfo.arguments
            if arguments.contains("-autorun") { model.run(exitWhenDone: arguments.contains("-exit")) }
        }
    }
}
