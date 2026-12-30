// ABOUTME: Answer by voice in the settings sheet: the switch, the speech model's download, and why it did not turn on.
import SwiftUI
import UIKit

struct VoiceSettingCard: View {
    let state: VoiceSwitch.State
    let isOn: Bool
    let ink: PanelInk
    let turn: @MainActor (Bool) -> Void
    @Environment(\.openURL) private var openURL

    private let label = "Answer by voice"

    private var isWorking: Bool {
        switch state {
        case .working, .downloading: true
        case .off, .on, .refused: false
        }
    }

    var body: some View {
        PanelSettingCard(ink: ink) {
            PanelSettingLine(first: true, ink: ink) {
                PanelSettingControlRow(label: label, ink: ink) {
                    HStack(spacing: px(6)) {
                        if isWorking { ProgressView().controlSize(.small) }
                        PanelSettingSwitch(isOn: isOn, ink: ink)
                    }
                }
            }
            .panelSwitchRow(label, isOn: Binding(get: { isOn }, set: turn), note: isWorking ? "In progress" : nil)
            .disabled(isWorking)
            .accessibilityIdentifier("settings.voice")
            switch state {
            case .off, .working, .on: EmptyView()
            case .downloading(let done): download(done)
            case .refused(let words, _, let opensSettings): refusal(words, opensSettings)
            }
        }
        PanelSettingFoot(words: "Questions are read out loud. An answer can go out while this device is locked.", ink: ink)
    }

    private func download(_ done: Double) -> some View {
        VStack(alignment: .leading, spacing: 11) {
            Text("Downloading the speech model, \(Int(done * 100))%. You can leave this page.")
                .panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
            Capsule().fill(ink.fg.opacity(0.14)).frame(height: 4)
                .overlay {
                    GeometryReader { track in
                        Capsule().fill(ink.lit).frame(width: track.size.width * done)
                    }
                }
                .accessibilityHidden(true)
        }
        .padding(.horizontal, 14)
        .padding(.bottom, 14)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("settings.voice.download")
    }

    @ViewBuilder private func refusal(_ words: String, _ opensSettings: Bool) -> some View {
        Text(verbatim: words).panelFont(11).foregroundStyle(ink.failed).fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 14)
            .padding(.bottom, opensSettings ? 7 : 11)
            .accessibilityIdentifier("settings.voice.refusal")
        if opensSettings {
            Button {
                guard let page = URL(string: UIApplication.openSettingsURLString) else { return }
                openURL(page)
            } label: {
                Text("Open iOS Settings").panelFont(12, .medium).foregroundStyle(ink.fg)
                    .padding(.horizontal, 14)
                    .frame(minHeight: 36)
                    .background(ink.fg.opacity(0.08), in: .capsule)
                    .frame(minHeight: panelSheetTarget)
                    .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .padding(.horizontal, 14)
            .padding(.bottom, 7)
            .accessibilityIdentifier("settings.voice.openSettings")
        }
    }
}
