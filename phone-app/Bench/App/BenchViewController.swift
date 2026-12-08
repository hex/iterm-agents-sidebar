// ABOUTME: The bench's one screen: a stage for the engine under test, the key bar, and what the engine sent.
// ABOUTME: Reads its mode from the launch arguments and hands the automatic suite its stage.
import TermBenchKit
import UIKit

final class BenchViewController: UIViewController {
    let stage = UIView()
    let status = UILabel()
    let sent = UILabel()
    /// Hardware keys that reached the screen because the engine's view did not take them.
    let unhandled = UILabel()
    private(set) var engine: TerminalEngine?
    private var sentBytes: [UInt8] = []
    lazy var recordings: URL = Bundle.main.resourceURL!

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        status.textColor = .white
        status.font = .preferredFont(forTextStyle: .footnote)
        status.numberOfLines = 2
        status.accessibilityIdentifier = "status"
        sent.textColor = .systemGreen
        sent.font = .monospacedSystemFont(ofSize: 13, weight: .regular)
        sent.accessibilityIdentifier = "sent"
        sent.text = "-"
        unhandled.textColor = .systemOrange
        unhandled.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        unhandled.accessibilityIdentifier = "unhandled"
        unhandled.text = "-"
        stage.clipsToBounds = true

        let keyBar = UIStackView(arrangedSubviews: BenchKey.allCases.map(keyButton) + [clearButton()])
        keyBar.axis = .horizontal
        keyBar.distribution = .fillEqually
        keyBar.spacing = 2
        for subview in [status, stage, keyBar, sent, unhandled] {
            subview.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(subview)
        }
        let guide = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            status.topAnchor.constraint(equalTo: guide.topAnchor, constant: 4),
            status.leadingAnchor.constraint(equalTo: guide.leadingAnchor, constant: 8),
            status.trailingAnchor.constraint(equalTo: guide.trailingAnchor, constant: -8),
            stage.topAnchor.constraint(equalTo: status.bottomAnchor, constant: 4),
            stage.leadingAnchor.constraint(equalTo: guide.leadingAnchor, constant: 2),
            stage.trailingAnchor.constraint(equalTo: guide.trailingAnchor, constant: -2),
            keyBar.topAnchor.constraint(equalTo: stage.bottomAnchor, constant: 4),
            keyBar.leadingAnchor.constraint(equalTo: guide.leadingAnchor, constant: 2),
            keyBar.trailingAnchor.constraint(equalTo: guide.trailingAnchor, constant: -2),
            keyBar.heightAnchor.constraint(equalToConstant: 44),
            sent.topAnchor.constraint(equalTo: keyBar.bottomAnchor, constant: 4),
            sent.leadingAnchor.constraint(equalTo: guide.leadingAnchor, constant: 8),
            unhandled.firstBaselineAnchor.constraint(equalTo: sent.firstBaselineAnchor),
            unhandled.leadingAnchor.constraint(equalTo: sent.trailingAnchor, constant: 8),
            unhandled.trailingAnchor.constraint(equalTo: guide.trailingAnchor, constant: -8),
            // Above the software keyboard while it shows, so the key bar stays reachable as on a phone.
            sent.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor, constant: -4),
        ])
    }

    private var started = false

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        guard !started else { return }
        started = true
        let arguments = ProcessInfo.processInfo.arguments
        Task { @MainActor in
            if arguments.contains("-suite") {
                await BenchSuite(host: self).run()
            } else if let index = arguments.firstIndex(of: "-memory") {
                await MemoryRun.run(EngineKind(rawValue: arguments[index + 1])!, host: self)
            } else if let index = arguments.firstIndex(of: "-keys") {
                await keyMode(EngineKind(rawValue: arguments[index + 1])!, preamble: arguments.contains("-preamble"))
            } else if let index = arguments.firstIndex(of: "-show") {
                await show(EngineKind(rawValue: arguments[index + 1])!, recording: arguments[index + 2],
                           mark: arguments[index + 3])
            } else {
                await show(.ghostty, recording: "claude", mark: "streaming")
            }
        }
    }

    override func pressesBegan(_ presses: Set<UIPress>, with event: UIPressesEvent?) {
        let codes = presses.compactMap { $0.key.map { String($0.keyCode.rawValue, radix: 16) } }
        if !codes.isEmpty { unhandled.text = codes.joined(separator: " ") }
        super.pressesBegan(presses, with: event)
    }

    private func keyButton(_ key: BenchKey) -> UIButton {
        let titles: [BenchKey: String] = [.escape: "Esc", .ctrlC: "^C", .tab: "Tab", .shiftTab: "⇧Tab", .enter: "⏎",
                                          .up: "↑", .down: "↓", .left: "←", .right: "→"]
        let button = UIButton(type: .system, primaryAction: UIAction(title: titles[key]!) { [weak self] _ in
            self?.engine?.press(key)
        })
        button.accessibilityIdentifier = "key-\(key.rawValue)"
        button.backgroundColor = .darkGray
        button.tintColor = .white
        return button
    }

    private func clearButton() -> UIButton {
        let button = UIButton(type: .system, primaryAction: UIAction(title: "⌫") { [weak self] _ in
            self?.sentBytes = []
            self?.sent.text = "-"
            self?.unhandled.text = "-"
        })
        button.accessibilityIdentifier = "clear"
        button.backgroundColor = .darkGray
        button.tintColor = .white
        return button
    }

    /// Replaces the engine on the stage with a fresh one on `recording`'s grid, sized and ready to draw.
    func mount(_ kind: EngineKind, grid recording: Recording, probe: DisplayProbe) async -> TerminalEngine {
        engine?.view.removeFromSuperview()
        engine = nil
        let font = EngineFactory.font(fittingColumns: recording.cols, into: stage.bounds.width)
        let engine = EngineFactory.make(kind, cols: recording.cols, rows: recording.rows, font: font)
        engine.view.frame = stage.bounds
        engine.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        stage.addSubview(engine.view)
        engine.onSend = { [weak self] bytes in
            guard let self else { return }
            sentBytes += bytes
            sent.text = hex(sentBytes)
        }
        self.engine = engine
        stage.layoutIfNeeded()
        _ = await probe.nextFrame()
        _ = await probe.nextFrame()
        (engine as? SwiftTermEngine)?.fitGrid()
        _ = await probe.nextFrame()
        let grid = engine.gridSize()
        guard grid == (recording.cols, recording.rows) else {
            fatalError("\(kind.label) has a \(grid.cols)x\(grid.rows) grid; the recording is \(recording.cols)x\(recording.rows)")
        }
        return engine
    }

    private func keyMode(_ kind: EngineKind, preamble: Bool) async {
        let probe = DisplayProbe()
        probe.start()
        let claude = try! Recording.load("claude", from: recordings)
        let engine = await mount(kind, grid: claude, probe: probe)
        if preamble {
            engine.feed(claude.bytes[0..<claude.mark("prompt").offset])
            _ = await probe.nextFrame()
            try? await Task.sleep(for: .milliseconds(300))
        }
        engine.view.becomeFirstResponder()
        sentBytes = []
        sent.text = "-"
        status.text = "keys \(kind.rawValue)\(preamble ? " after the attach preamble" : "")"
    }

    private func show(_ kind: EngineKind, recording name: String, mark: String) async {
        let probe = DisplayProbe()
        probe.start()
        let recording = try! Recording.load(name, from: recordings)
        let engine = await mount(kind, grid: recording, probe: probe)
        engine.feed(recording.bytes[0..<recording.mark(mark).offset])
        try? await Task.sleep(for: .milliseconds(800))
        let comparison = ScreenComparison(expected: recording.mark(mark).screen,
                                          actual: Array(engine.screenRows().prefix(recording.rows - 1)))
        status.text = "\(kind.label) · \(name) \(mark) · \(comparison.matches ? "matches tmux" : "\(comparison.differences.count) rows differ from tmux")"
    }
}
