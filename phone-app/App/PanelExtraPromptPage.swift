// ABOUTME: The page for the owner's own words to the taskmaster: a box to type in, how long they are, and Cancel and Save.
// ABOUTME: Only Save sends them; one the Mac refuses or does not answer leaves the words in the box.
import PhonePairing
import SwiftUI

struct PanelExtraPromptPage: View {
    let store: PanelSettingsStore
    let actions: PanelActions
    let ink: PanelInk
    @State private var saving = false
    @FocusState private var focused: Bool
    @Environment(\.dismiss) private var dismiss
    @ScaledMetric(relativeTo: .body) private var boxHeight = 190

    private var saved: String { store.extraPrompt ?? "" }
    private var draft: PanelExtraPrompt { actions.promptDraft ?? PanelExtraPrompt(saved) }

    var body: some View {
        PanelSettingsPage(title: "Extra prompt", store: store, ink: ink) {} cards: {
            PanelSettingCard(ink: ink) {
                VStack(spacing: 10) {
                    box
                    foot
                }
                .padding(14)
            }
            PanelSettingFoot(words: "Your own words, read before every answer. To allow a push, a deletion or spending, "
                                 + "write a sentence that begins with “You may” and names it.", ink: ink)
        }
        .onAppear { focused = true }
    }

    private var box: some View {
        TextEditor(text: Binding(get: { draft.typed }, set: { typed in
            guard typed != draft.typed else { return }
            actions.promptDraft = typed == saved ? nil : PanelExtraPrompt(typed)
        }))
        .focused($focused)
        .disabled(saving)
        .panelFont(14)
        .foregroundStyle(ink.fg)
        .scrollContentBackground(.hidden)
        .padding(.horizontal, 7)
        .padding(.vertical, 4)
        .frame(height: min(boxHeight, 300))
        .background(ink.bg, in: .rect(cornerRadius: 10))
        .overlay { RoundedRectangle(cornerRadius: 10).stroke(ink.dim.opacity(0.6), lineWidth: 1) }
        .accessibilityLabel("Extra prompt")
        .accessibilityIdentifier("extraPrompt.box")
    }

    private var foot: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 8) {
                count
                Spacer(minLength: 8)
                buttons
            }
            VStack(alignment: .trailing, spacing: 8) {
                count.frame(maxWidth: .infinity, alignment: .leading)
                buttons
            }
        }
    }

    private var count: some View {
        Text(draft.count).panelFont(12).monospacedDigit().foregroundStyle(draft.isTooLong ? ink.failed : ink.dim)
            .fixedSize()
            .accessibilityIdentifier("extraPrompt.count")
    }

    private var buttons: some View {
        let ready = !saving && draft.isSavable(over: saved)
        return HStack(spacing: 8) {
            pill("Cancel", ink.fg, on: ink.fg.opacity(0.09)) {
                actions.promptDraft = nil
                dismiss()
            }
            .disabled(saving)
            .accessibilityIdentifier("extraPrompt.cancel")
            pill(saving ? "Saving…" : "Save", ready ? ink.accentInk : ink.dim,
                 on: ready ? Color.panelOrange : ink.fg.opacity(0.09), action: save)
                .disabled(!ready)
                .accessibilityIdentifier("extraPrompt.save")
        }
    }

    private func pill(_ title: String, _ words: Color, on fill: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).panelFont(13, .semibold).foregroundStyle(words).fixedSize()
                .padding(.horizontal, 16)
                .frame(minWidth: panelSheetTarget, minHeight: panelSheetTarget)
                .background(fill, in: .capsule)
                .contentShape(.capsule)
        }
        .buttonStyle(.plain)
    }

    private func save() {
        let sent = draft
        saving = true
        store.save(.taskmasterPrompt(sent.words), label: "Extra prompt") { answered in
            saving = false
            // Words typed since, on a save sent again from its toast, are not these.
            guard answered, actions.promptDraft == sent else { return }
            actions.promptDraft = nil
            dismiss()
        }
    }
}
