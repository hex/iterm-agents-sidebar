// ABOUTME: How the Mac changes Claude accounts, over the accounts on Limits: the Auto-switch switch, the change it sees
// ABOUTME: coming and why, the last one made, and the models no account has left.
import PhonePairing
import SwiftUI

struct PanelAccountSwitching: View {
    let switching: PanelSwitching?
    /// What the Mac has Auto-switch set to; nil offers none, with one account or card settings the phone cannot read.
    let auto: Bool?
    /// Counts the Mac's saved settings: a frame with another has whatever was saved here.
    let settingsRev: Int?
    let now: Double
    let ink: PanelInk
    let actions: PanelActions
    /// The change made here, shown until the Mac's frame has it.
    @State private var asked: Bool?
    @State private var sending = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let auto {
                PanelSettingLine(first: true, ink: ink) {
                    HStack(spacing: 8) {
                        VStack(alignment: .leading, spacing: 1) {
                            Text("Auto-switch").panelFont(12.5, .medium).foregroundStyle(ink.fg)
                            Text("Leaves the active account before a limit stops your sessions.")
                                .panelFont(11).foregroundStyle(ink.dim)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                        PanelSettingSwitch(isOn: asked ?? auto, ink: ink)
                    }
                    .padding(.vertical, 8)
                }
                .panelSwitchRow("Auto-switch", isOn: Binding(get: { asked ?? auto }, set: turn),
                                note: "Leaves the active account before a limit stops your sessions.")
                .disabled(sending)
                .accessibilityIdentifier("limits.autoSwitch")
            }
            if auto == true, let coming = switching?.coming {
                line(coming.words, under: switching?.why, ink.warn).accessibilityIdentifier("limits.coming")
            }
            if let last = switching?.lastWords(now: now) { line(last, under: nil, ink.dim) }
            ForEach(switching?.exhausted ?? [], id: \.model) { line($0.said(now: now), under: nil, ink.dim) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: px(8)))
        .modifier(PanelEdge(kind: .plain, ink: ink))
        .onChange(of: settingsRev) { asked = nil }
    }

    private func line(_ words: String, under: String?, _ colour: Color) -> some View {
        PanelSettingLine(ink: ink) {
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: words).panelFont(11, colour == ink.warn ? .semibold : .regular).foregroundStyle(colour)
                if let under { Text(verbatim: under).panelFont(11).foregroundStyle(ink.dim) }
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(.vertical, 8)
        }
        .accessibilityElement(children: .combine)
    }

    private func turn(_ on: Bool) {
        guard let change = PanelSettingsChange([.toggle(.autoSwitch, on)]) else { return }
        asked = on
        sending = true
        var saved = false
        actions.send(.save(change), subject: "Accounts", action: "Auto-switch \(on ? "on" : "off")", quietWhenAccepted: true,
                     answered: { _ in saved = true }, ended: {
                         sending = false
                         if !saved { asked = nil }
                     })
    }
}
