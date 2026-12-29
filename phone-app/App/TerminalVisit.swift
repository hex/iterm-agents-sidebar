// ABOUTME: A single presentation of the terminal, from the first pane until Done.
// ABOUTME: The visit keeps the Mac's pane order and each pane's draft while sessions come and go.
import Foundation
import Observation
import PhonePairing

@MainActor
@Observable
final class TerminalVisit: Identifiable {
    let id = UUID()
    let actions: PanelActions
    private(set) var session: TerminalSession
    private var round: TerminalRound
    private var started = false
    var drafts: [String: String] = [:]
    var photoToast: (pane: PanelPane, id: Int)?

    init(on pane: PanelPane, label: String, actions: PanelActions) {
        self.actions = actions
        session = actions.terminal(on: pane, label: label)
        round = TerminalRound(frame: actions.terminalFrame)
    }

    var canStep: Bool {
        var preview = round
        return preview.next(after: session.pane, in: actions.terminalFrame) != nil
    }

    func step() -> String? {
        let frame = actions.terminalFrame
        guard let pane = round.next(after: session.pane, in: frame),
              let row = frame.groups.lazy.flatMap(\.rows).first(where: { $0.tmuxPane == pane }) else { return nil }
        leave(foregroundLost: false)
        session = actions.terminal(on: pane, label: row.label)
        open()
        return row.label
    }

    func appear() {
        guard !started else { return }
        if case .ended = session.phase { return }
        open()
    }

    func open() {
        started = true
        session.open()
    }

    func leave(foregroundLost: Bool) {
        guard started else { return }
        started = false
        session.leave(foregroundLost: foregroundLost)
    }
}
