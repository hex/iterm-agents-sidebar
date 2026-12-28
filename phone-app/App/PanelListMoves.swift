// ABOUTME: How the list of cards moves: it brings the card of a new question into view, and a held card dragged onto
// ABOUTME: another of its section takes that one's place, which the Mac keeps as its order by hand.
import PhonePairing
import SwiftUI
import UniformTypeIdentifiers

/// Scrolls the list to the card whose session asks something new, as the Mac's panel does; one already in view stays.
struct PanelNewQuestions: ViewModifier {
    let frame: PanelFrame?
    let buckets: PanelBuckets?
    @Environment(\.accessibilityReduceMotion) private var still

    func body(content: Content) -> some View {
        ScrollViewReader { list in
            content.onChange(of: frame) { before, after in
                guard let before, let after, let session = after.asksAnew(since: before).last,
                      let card = buckets?.card(holding: session)?.id else { return }
                // After the update that places the card among those that wait.
                Task { withAnimation(still ? nil : .default) { list.scrollTo(PanelListLine.ID.card(card)) } }
            }
        }
    }
}

/// The card a drag holds.
@MainActor
final class PanelCardDrag {
    private weak var item: NSItemProvider?
    /// The card lifted last. A drop reads it here: the system lets go of the drag's item before it says where it fell.
    private(set) var card = ""

    /// The card while it is up. It lasts as long as the system keeps the drag's item, so a drag let go anywhere leaves none.
    var held: String? { item == nil ? nil : card }

    /// The item carries nothing another app could take.
    func begin(_ card: String) -> NSItemProvider {
        let item = NSItemProvider()
        item.registerDataRepresentation(forTypeIdentifier: UTType.plainText.identifier, visibility: .ownProcess) { done in
            done(Data(), nil)
            return nil
        }
        self.card = card
        self.item = item
        return item
    }
}

/// A card that can be dragged onto the others of its section, and takes them in its place.
struct PanelCardMoves: ViewModifier {
    let card: String
    /// The cards that may change places with it; without it among them it does not move.
    let section: Set<String>
    let drag: PanelCardDrag
    let ink: PanelInk
    /// The dragged card, and the one whose place it takes.
    let move: (String, String) -> Void
    @State private var isTarget = false

    func body(content: Content) -> some View {
        if section.contains(card) {
            content
                .overlay {
                    if isTarget {
                        RoundedRectangle(cornerRadius: px(8)).strokeBorder(ink.hot, lineWidth: px(2)).allowsHitTesting(false)
                    }
                }
                .contentShape(.dragPreview, .rect(cornerRadius: px(8)))
                .onDrag { drag.begin(card) }
                .onDrop(of: [.plainText], delegate: Place(card: card, section: section, drag: drag, isTarget: $isTarget,
                                                          move: move))
        } else {
            content
        }
    }

    private struct Place: DropDelegate {
        let card: String
        let section: Set<String>
        let drag: PanelCardDrag
        @Binding var isTarget: Bool
        let move: (String, String) -> Void

        func validateDrop(info: DropInfo) -> Bool { drag.held.map { $0 != card && section.contains($0) } ?? false }
        func dropEntered(info: DropInfo) { isTarget = true }
        func dropExited(info: DropInfo) { isTarget = false }
        func dropUpdated(info: DropInfo) -> DropProposal? { DropProposal(operation: .move) }

        func performDrop(info: DropInfo) -> Bool {
            isTarget = false
            move(drag.card, card)
            return true
        }
    }
}
