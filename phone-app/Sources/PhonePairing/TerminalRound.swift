// ABOUTME: The order in which a terminal visit steps through the Mac's panes.
// ABOUTME: Each pane keeps its place from its first appearance, even while absent from the live frame.

public struct TerminalRound: Sendable {
    private var order: [PanelPane] = []
    private var known: Set<String> = []

    public init(frame: PanelFrame) {
        _ = include(frame)
    }

    /// Append newly seen panes in frame order and return the ids still on the Mac.
    private mutating func include(_ frame: PanelFrame) -> Set<String> {
        var live: Set<String> = []
        for group in frame.groups {
            for row in group.rows {
                guard let pane = row.tmuxPane else { continue }
                live.insert(pane.id)
                if known.insert(pane.id).inserted { order.append(pane) }
            }
        }
        return live
    }

    public mutating func next(after pane: PanelPane, in frame: PanelFrame) -> PanelPane? {
        let live = include(frame)
        guard let index = order.firstIndex(of: pane) else {
            return order.first { live.contains($0.id) }
        }
        return order[(index + 1)...].first { live.contains($0.id) }
            ?? order[..<index].first { live.contains($0.id) }
    }
}
