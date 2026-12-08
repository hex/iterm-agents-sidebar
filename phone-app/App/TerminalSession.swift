// ABOUTME: One terminal on the phone: opens it on a row's pane, carries its socket, and draws the pane in SwiftTerm's
// ABOUTME: view, fitted to the phone and typed into from the key bar, the composer and the view's own keyboard.
import Foundation
import Observation
import PhonePairing
import SwiftTerm
import UIKit

@MainActor
@Observable
final class TerminalSession: Identifiable {
    enum Phase: Equatable {
        case opening
        case open
        case ended(TerminalEnd)
    }

    /// SwiftTerm draws with Metal (picked 2026-12-05, §6 of the phone access spec); false draws with Core Graphics.
    static let drawsWithMetal = true

    let id = UUID()
    let pane: PanelPane
    /// The card's name, which heads the view.
    let label: String
    private(set) var phase: Phase = .opening
    /// The view's size in cells, as SwiftTerm last laid it out.
    private(set) var grid: TerminalDimensions?

    /// The pane as SwiftTerm draws it; it outlives an end, so the last screen stays under the end's line.
    @ObservationIgnored let view: TerminalView
    @ObservationIgnored private let panel: PanelSession
    @ObservationIgnored private let relay = TerminalRelay()
    /// Each open's conversation with its own connection: the task that reads a connection changes only its own run.
    @ObservationIgnored private var runs = TerminalRuns<MacConnection>()
    @ObservationIgnored private var task: Task<Void, Never>?

    init(pane: PanelPane, label: String, panel: PanelSession) {
        self.pane = pane
        self.label = label
        self.panel = panel
        view = TerminalView(frame: .zero, font: .monospacedSystemFont(ofSize: 12, weight: .regular))
        // The key bar and the composer stand in for SwiftTerm's own accessory row.
        view.inputAccessoryView = nil
        if Self.drawsWithMetal {
            do { try view.setUseMetal(true) } catch {
                fatalError("SwiftTerm's Metal renderer did not start: \(error)")
            }
        }
        relay.session = self
        view.terminalDelegate = relay
        view.accessibilityIdentifier = "terminal.screen"
        view.accessibilityLabel = "Terminal"
    }

    /// Opens the terminal with a new `POST /term`, since a terminal id opens once: at first, and on Open again.
    func open() {
        let (run, left) = runs.begin()
        // A terminal still open is left first, and its reading task ends with its connection, as in leave.
        if left.connection == nil { task?.cancel() }
        carry(left)
        phase = .opening
        task = Task { [weak self] in await self?.open(run) }
    }

    /// The owner left the view, or the app left the foreground: an open terminal closes with 1000 at once.
    func leave(foregroundLost: Bool) {
        let left = runs.leave()
        // Once the socket is dialled, its reading task ends when the close has gone and the connection closes;
        // cancelling it here would end the connection first and drop the close. Before that, the open is cancelled.
        if left.connection == nil { task?.cancel() }
        task = nil
        carry(left)
        if foregroundLost && !ended { phase = .ended(.leftForeground) }
    }

    private var ended: Bool {
        if case .ended = phase { true } else { false }
    }

    func press(_ key: TerminalKey) {
        let applicationCursor = view.terminalInputStateSnapshot()?.applicationCursor ?? false
        typed(key.bytes(applicationCursor: applicationCursor))
    }

    /// Sends the composer's text into the pane at once, then Enter -> whether there was text to send.
    func send(_ text: String) -> Bool {
        let bracketedPaste = view.terminalInputStateSnapshot()?.bracketedPasteMode ?? false
        guard let bytes = TerminalComposer.bytes(text, bracketedPaste: bracketedPaste) else { return false }
        typed(bytes)
        return true
    }

    fileprivate func typed(_ bytes: [UInt8]) {
        carry(runs.act { $0.type(bytes) })
    }

    fileprivate func resized(columns: Int, rows: Int) {
        grid = TerminalDimensions(cols: columns, rows: rows)
        // The size the phone asked for, which the Mac's window takes while the phone is attached.
        view.accessibilityValue = "\(columns) columns by \(rows) rows"
        carry(runs.act { $0.fit(columns: columns, rows: rows) })
    }

    /// One run of the terminal, from its `POST /term` to the end of its own connection's read. Everything it learns
    /// goes to `runs` under `run`, which takes it only while `run` is the current one.
    private func open(_ run: TerminalRuns<MacConnection>.Run) async {
        let (opened, place): (TerminalOpened, PanelSession.TerminalPlace?)
        do { (opened, place) = try await panel.openTerminal(pane) } catch { return }
        guard case let .opened(id) = opened, let place else {
            if case let .ended(end) = opened { fail(run, end) }
            return
        }
        var talk = TerminalConversation(id: id, key: Self.random(16), mask: { Self.random(4) })
        if let grid { _ = talk.fit(columns: grid.cols, rows: grid.rows) }
        guard runs.opened(talk, for: run) else { return }
        let connection: MacConnection
        do {
            guard let ready = try await panel.terminalConnection(at: place) else {
                fail(run, .notOpened(PanelSession.notLooking))
                return
            }
            connection = ready
        } catch {
            if Task.isCancelled { return }
            fail(run, TerminalEnd(openingFailure: error))
            return
        }
        guard runs.dialled(connection, for: run) else {
            connection.close()
            return
        }
        let bytes = connection.bytes()
        connection.write(talk.upgradeRequest(to: place.candidate, port: place.port))
        do {
            for try await chunk in bytes {
                carry(runs.read(run) { $0.received(chunk) })
            }
        } catch {
            // A connection that failed under the terminal ends it as one that closed with no close does.
        }
        carry(runs.read(run) { $0.connectionEnded() })
    }

    /// Carries out what a change to a run left to do, in order: its sends on its own connection, which closes behind
    /// them when the run is over, and what the view shows. Only the current run's changes leave anything.
    private func carry(_ turn: TerminalRuns<MacConnection>.Turn) {
        for step in turn.steps {
            switch step {
            case let .send(frame): turn.connection?.write(frame)
            case let .show(output): view.feed(byteArray: output[...])
            case let .end(end): phase = .ended(end)
            }
        }
        if turn.over { turn.connection?.closeAfterWrites() }
        if turn.opened, phase == .opening { phase = .open }
    }

    /// Ends `run` with `end` when it could not open, unless the owner has left it or opened again since.
    private func fail(_ run: TerminalRuns<MacConnection>.Run, _ end: TerminalEnd) {
        if runs.end(run) { phase = .ended(end) }
    }

    private static func random(_ count: Int) -> [UInt8] {
        (0..<count).map { _ in UInt8.random(in: .min ... .max) }
    }
}

/// SwiftTerm's delegate: what the owner types into the view itself, and the view's size in cells.
@MainActor
private final class TerminalRelay: NSObject, TerminalViewDelegate {
    weak var session: TerminalSession?

    func send(source: TerminalView, data: ArraySlice<UInt8>) { session?.typed(Array(data)) }
    func sizeChanged(source: TerminalView, newCols: Int, newRows: Int) {
        session?.resized(columns: newCols, rows: newRows)
    }
    func setTerminalTitle(source: TerminalView, title: String) {}
    func hostCurrentDirectoryUpdate(source: TerminalView, directory: String?) {}
    func scrolled(source: TerminalView, position: Double) {}
    func requestOpenLink(source: TerminalView, link: String, params: [String: String]) {}
    func bell(source: TerminalView) {}
    func clipboardCopy(source: TerminalView, content: Data) {}
    func iTermContent(source: TerminalView, content: ArraySlice<UInt8>) {}
    func rangeChanged(source: TerminalView, startY: Int, endY: Int) {}
}
