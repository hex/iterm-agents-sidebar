// ABOUTME: A project's own slash commands: the chips under a resting card, and the list that holds them all, which a
// ABOUTME: card's +N and its menu's Commands open. A tap types the command into the session with Return.
import PhonePairing
import SwiftUI

private extension PanelActions? {
    /// Whether a command can go to `session` now: never in a capture, nor while another is out to it.
    @MainActor func takesCommand(for session: PanelSessionID) -> Bool {
        self.map { !$0.typingCommand.contains(session.text) } ?? false
    }
}

/// A resting card's first commands, as many as fit its width up to three, and a count that opens the rest.
struct PanelCommandChips: View {
    let commands: [PanelCommand]
    let row: PanelRow
    let session: PanelSessionID
    let ink: PanelInk
    let actions: PanelActions?
    @Environment(\.panelCardSettled) private var cardSettled
    @Environment(\.panelButtonsHidden) private var buttonsHidden
    @Environment(\.panelScale) private var scale
    @State private var listed = false

    private static let most = 3

    var body: some View {
        ViewThatFits(in: .horizontal) {
            ForEach((0...min(Self.most, commands.count)).reversed(), id: \.self) { chips(showing: $0) }
        }
        .padding(.horizontal, px(10))
        .padding(.bottom, px(4))
        .accessibilityHidden(buttonsHidden)
        .sheet(isPresented: $listed) {
            PanelCommandList(commands: commands, row: row, session: session, ink: ink, actions: actions)
        }
    }

    private func chips(showing count: Int) -> some View {
        HStack(spacing: 6) {
            ForEach(commands.prefix(count), id: \.name) { command in
                chip(Text(command.typed).font(.system(size: 12.5 * scale, weight: .medium, design: .monospaced))
                    .foregroundStyle(ink.fg)) {
                    actions?.type(command, into: session, subject: row.label)
                }
                .disabled(!actions.takesCommand(for: session))
                .accessibilityLabel(command.typed)
                .accessibilityHint(command.hint(typedInto: row.label))
                .accessibilityIdentifier("panel.command")
            }
            if commands.count > count {
                chip(Text("+\(commands.count - count)").font(.system(size: 12.5 * scale, weight: .medium)).foregroundStyle(ink.dim)) {
                    listed = true
                }
                .accessibilityLabel("All \(commands.count) commands")
                .accessibilityIdentifier("panel.commands")
            }
        }
    }

    /// Drawn 32 pt tall, more around larger words, and taking a tap over 44.
    private func chip(_ words: some View, _ action: @escaping () -> Void) -> some View {
        Button {
            guard cardSettled() else { return }
            action()
        } label: {
            words
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 10)
                .frame(minWidth: 44, minHeight: 32)
                .background(ink.fg.opacity(0.09), in: .rect(cornerRadius: 8))
                .frame(minHeight: 44)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }
}

/// Every command of a session's project, with a field that filters them.
struct PanelCommandList: View {
    let commands: [PanelCommand]
    let row: PanelRow
    let session: PanelSessionID
    let ink: PanelInk
    let actions: PanelActions?
    @Environment(\.dismiss) private var dismiss
    @State private var words = ""

    var body: some View {
        let found = commands.matching(words)
        NavigationStack {
            List {
                ForEach(found, id: \.name) { command in
                    Button {
                        actions?.type(command, into: session, subject: row.label)
                        dismiss()
                    } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(command.typed).font(.callout.monospaced().weight(.medium)).foregroundStyle(ink.fg)
                            if let description = command.description {
                                Text(description).font(.footnote).foregroundStyle(ink.dim).lineLimit(3)
                            }
                        }
                        .frame(maxWidth: .infinity, minHeight: panelSheetTarget, alignment: .leading)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .disabled(!actions.takesCommand(for: session))
                    .accessibilityHint("Types it into \(row.label)")
                    .accessibilityIdentifier("commands.command")
                }
                .listRowBackground(ink.card)
            }
            .scrollContentBackground(.hidden)
            .overlay {
                if found.isEmpty { Text("No command matches.").foregroundStyle(ink.dim) }
            }
            .searchable(text: $words, placement: .navigationBarDrawer(displayMode: .always), prompt: "Filter commands")
            .autocorrectionDisabled()
            .textInputAutocapitalization(.never)
            .navigationTitle(row.label)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close", systemImage: "xmark") { dismiss() }.accessibilityIdentifier("commands.close")
                }
            }
        }
        .tint(ink.fg)
        .presentationDetents([.medium, .large])
        .glassSheet()
    }
}
