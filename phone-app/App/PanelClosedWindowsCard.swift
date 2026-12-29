// ABOUTME: The offer to open again the windows iTerm2 closed with sessions in them: Restore and Dismiss, at the head of
// ABOUTME: the list while the Mac holds them.
import PhonePairing
import SwiftUI

struct PanelClosedWindowsCard: View {
    let closed: PanelClosedWindows
    let ink: PanelInk
    let actions: PanelActions?
    @Environment(\.panelCardSettled) private var cardSettled
    @Environment(\.panelScale) private var scale
    @State private var asked: Asked?

    /// What was asked of the Mac; taken once it answered, while the card waits for the list that no longer has it.
    private enum Asked { case restore, dismiss, taken }

    var body: some View {
        VStack(alignment: .leading, spacing: 11) {
            VStack(alignment: .leading, spacing: 4) {
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Image(systemName: "arrow.counterclockwise").foregroundStyle(ink.dim).accessibilityHidden(true)
                    Text(closed.title).foregroundStyle(ink.fg)
                }
                .panelFont(12.5, .semibold)
                Text("Restore opens them again on the Mac, each in its folder, and resumes the agents. Dismiss forgets them.")
                    .panelFont(11).foregroundStyle(ink.dim)
            }
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityElement(children: .combine)
            HStack(spacing: 8) {
                button("Dismiss", fill: ink.fg.opacity(0.09), words: ink.fg) {
                    asked = .dismiss
                    actions?.send(.dismissWindows(offer: closed.offer), subject: "Closed windows", action: "Dismiss",
                                  answered: { _ in asked = .taken }, ended: { if asked != .taken { asked = nil } })
                }
                button(asked == .restore ? "Restoring…" : "Restore", fill: .blue, words: .white) {
                    asked = .restore
                    actions?.send(.restoreWindows(offer: closed.offer), subject: "Closed windows", action: "Restore",
                                  accepted: { PanelOutcome(kind: $0.complete ? .accepted : .declined, text: $0.words) },
                                  answered: { _ in asked = .taken }, ended: { if asked != .taken { asked = nil } })
                }
            }
            .disabled(actions == nil || asked != nil)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: px(8)))
        .modifier(PanelEdge(kind: .plain, ink: ink))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("panel.closedWindows")
    }

    private func button(_ title: String, fill: Color, words: Color, _ action: @escaping () -> Void) -> some View {
        Button {
            guard cardSettled() else { return }
            action()
        } label: {
            Text(title).font(.system(size: 15 * scale, weight: .medium)).foregroundStyle(words)
                .lineLimit(1).minimumScaleFactor(0.5)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(fill, in: .rect(cornerRadius: 10))
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .opacity(asked == nil ? 1 : 0.6)
        .accessibilityIdentifier("closedWindows.\(title == "Dismiss" ? "dismiss" : "restore")")
    }
}
