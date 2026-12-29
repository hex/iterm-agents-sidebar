// ABOUTME: The Mac's order by hand after a card is dragged on the phone: its cards' names, top first, as page.html's
// ABOUTME: dropOrder saves them.
import Foundation

public enum PanelHandOrder {
    /// How many names the Mac keeps.
    static let most = 200

    /// The cards of the frame that a drag can move and be dropped on.
    public static func movable(in frame: PanelFrame) -> Set<String> { Set(resting(frame).map(\.sessionID)) }

    /// The names once `moved` stands where `target` does, the two by session id: past it when it came from above. A card
    /// leaves the one it is linked with, and passes two linked cards at once, since the Mac keeps those together.
    /// Behind the names stay the `remembered` ones of cards not shown, so a closed session keeps its place for its return,
    /// and a card the Mac lifts keeps the place it was remembered at. `byHand` says the Mac orders by the remembered
    /// names already, which the frame may not show yet. Nil when nothing would move: the Mac keeps one place for a name,
    /// so two cards of one name have no order of their own.
    public static func names(moving moved: String, to target: String, in frame: PanelFrame, remembered: [String],
                             byHand: Bool) -> [String]? {
        var blocks = blocks(resting(frame))
        if byHand {
            // The Mac places two linked cards by the lower one's name.
            func place(_ block: [PanelRow]) -> Int { block.last.flatMap { remembered.firstIndex(of: $0.label) } ?? remembered.count }
            blocks = blocks.enumerated().sorted { (place($0.element), $0.offset) < (place($1.element), $1.offset) }.map(\.element)
        }
        // The dragged card leaves the one it is linked with where the Mac showed the two.
        blocks = blocks.flatMap { block in block.contains { $0.sessionID == moved } ? block.map { [$0] } : [block] }
        let before = unique(blocks.joined().map(\.label))
        guard let start = blocks.firstIndex(where: { $0.contains { $0.sessionID == moved } }),
              let end = blocks.firstIndex(where: { $0.contains { $0.sessionID == target } }) else { return nil }
        blocks.insert(blocks.remove(at: start), at: end)
        var names = unique(blocks.joined().map(\.label))
        guard names != before else { return nil }
        for name in unique(cards(frame).filter(\.isLifted).map(\.label)) where !names.contains(name) {
            // Before the first card shown that was remembered after it; one never remembered goes last.
            let place = remembered.firstIndex(of: name)
            let before = place.flatMap { place in
                names.firstIndex { other in remembered.firstIndex(of: other).map { $0 > place } ?? false }
            }
            names.insert(name, at: before ?? names.count)
        }
        return Array(unique(names + remembered).prefix(most))
    }

    /// The top-level cards under Agents. A worktree's is not one: the Mac keeps it under its main checkout's card.
    private static func cards(_ frame: PanelFrame) -> [PanelRow] {
        (frame.groups.first { $0.name == "AGENTS" }?.rows ?? []).filter { $0.depth == 0 && $0.work.worktreeOf == nil }
    }

    /// Those the Mac does not lift for their state.
    private static func resting(_ frame: PanelFrame) -> [PanelRow] { cards(frame).filter { !$0.isLifted } }

    /// The cards one by one, two linked ones together.
    private static func blocks(_ cards: [PanelRow]) -> [[PanelRow]] {
        cards.reduce(into: []) { blocks, card in
            if let upper = blocks.last?.last, upper.partner == card.sessionID {
                blocks[blocks.count - 1].append(card)
            } else {
                blocks.append([card])
            }
        }
    }

    private static func unique(_ names: [String]) -> [String] {
        var seen: Set<String> = []
        return names.filter { seen.insert($0).inserted }
    }
}
