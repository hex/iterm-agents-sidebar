// ABOUTME: The Mac's settings on the phone: a first page with the panel's offers, the settings' topics, each with what it
// ABOUTME: is set to and a page of its own, this device's own setting, and the pages for History, activity and setup. It
// ABOUTME: can also open on the taskmaster's page alone.
import PhonePairing
import SwiftUI

struct PanelSettingsSheet: View {
    /// The page the sheet opens on: the list's gear opens the settings, its hood the taskmaster.
    enum Start: String, Identifiable {
        case settings, taskmaster

        var id: String { rawValue }
    }

    /// `captured` and `capturedWeek` are a capture's own answers from the Mac, which the sheet then does not read, and
    /// `capturedVoice` stands in for the voice switch.
    init(start: Start, actions: PanelActions, notices: NoticeSwitch, voice: VoiceSwitch, frame: PanelFrame?, preview: PanelCardRows?,
         context: PanelContext, captured: PanelSettings?, capturedWeek: PanelTaskmasterWeek?, capturedVoice: VoiceSwitch.State?,
         onDone: @escaping () -> Void) {
        self.start = start
        self.capturedWeek = capturedWeek
        self.actions = actions
        self.notices = notices
        self.voice = voice
        self.capturedVoice = capturedVoice
        self.frame = frame
        self.preview = preview
        self.context = context
        self.onDone = onDone
        _store = State(initialValue: PanelSettingsStore(actions: actions, captured: captured))
    }

    let start: Start
    private let capturedWeek: PanelTaskmasterWeek?
    private let capturedVoice: VoiceSwitch.State?
    let actions: PanelActions
    let notices: NoticeSwitch
    let voice: VoiceSwitch
    /// The frame the offers come from: the update, the statusline bridge and the tab status hand-over.
    let frame: PanelFrame?
    /// The card On a card's page draws as its switches would.
    let preview: PanelCardRows?
    let context: PanelContext
    let onDone: () -> Void
    @State private var store: PanelSettingsStore

    /// The pages the first page opens, and the two the taskmaster's opens.
    enum Page: Hashable {
        case topic(PanelSettingsTopic), howItDecides, extraPrompt, history, activity, panel
    }

    /// The topics as the first page's cards group them.
    private static let topics: [[PanelSettingsTopic]] = [[.alerts, .waiting, .finished, .taskmaster],
                                                         [.look, .onACard, .rows, .experimental]]

    private var ink: PanelInk { context.ink }

    var body: some View {
        NavigationStack {
            withDone(startPage)
                .navigationDestination(for: Page.self) { page in withDone(destination(page)) }
        }
        .presentationBackground(ink.bg)
        .task(id: Reading(rev: frame?.settingsRev, unanswered: store.unanswered)) {
            if store.read == .read { await store.follow() } else { store.load() }
        }
    }

    /// What a reading of the settings covers: it is due again once the frame says one was saved, here or elsewhere, and
    /// once the Mac did not answer a save.
    private struct Reading: Equatable {
        let rev: Int?
        let unanswered: Int
    }

    private func withDone(_ page: some View) -> some View {
        page.toolbar {
            ToolbarItem(placement: .confirmationAction) {
                Button("Done", action: onDone).accessibilityIdentifier("settings.done")
            }
        }
    }

    @ViewBuilder private var startPage: some View {
        switch start {
        case .settings: firstPage
        case .taskmaster: taskmasterPage
        }
    }

    private var taskmasterPage: some View {
        PanelTaskmasterPage(store: store, actions: actions, frame: frame, context: context, captured: capturedWeek)
    }

    @ViewBuilder private func destination(_ page: Page) -> some View {
        switch page {
        case .topic(.taskmaster): taskmasterPage
        case .howItDecides:
            PanelSettingsTopicPage(topic: .taskmaster, store: store, preview: nil, context: context)
        case .extraPrompt: PanelExtraPromptPage(store: store, actions: actions, ink: ink)
        case let .topic(topic):
            PanelSettingsTopicPage(topic: topic, store: store, preview: topic == .onACard ? preview : nil,
                                   frame: frame, context: context)
        case .history: PanelHistoryView(actions: actions)
        case .activity: PanelActivityView(actions: actions, store: store)
        case .panel: panelPage
        }
    }

    private var firstPage: some View {
        PanelSettingsPage(title: "Settings", list: "settings.list", store: store, ink: ink) {} cards: {
            offersCard
            ForEach(Self.topics, id: \.self) { group in topicsCard(group) }
            deviceCard
            if #available(iOS 26.4, *) {
                VoiceSettingCard(state: capturedVoice ?? voice.state, isOn: capturedVoice.map { $0 == .on } ?? voice.isOn, ink: ink,
                                 turn: voice.turn)
            }
            macCard
            if !store.unread.isEmpty {
                PanelSettingFoot(words: "The phone can't read these settings of this Mac: "
                                     + "\(store.unread.joined(separator: ", ")).", ink: ink)
            }
        }
    }

    // MARK: The first page's cards

    /// A card of topics: each one the Mac's answer holds a row of.
    @ViewBuilder private func topicsCard(_ group: [PanelSettingsTopic]) -> some View {
        let shown = group.filter { $0.rows.contains(where: store.shows) }
        if !shown.isEmpty {
            PanelSettingCard(ink: ink) {
                ForEach(shown, id: \.self) { topic in
                    opens(.topic(topic), as: topic.rawValue, topic.icon, topic.head,
                          summary: topic.summary(of: store.values), first: topic == shown.first)
                }
            }
        }
    }

    /// A row that opens `page`, which the UI tests know as `settings.<id>`.
    private func opens(_ page: Page, as id: String, _ icon: PanelSettingIcon, _ name: String, summary: String? = nil,
                       first: Bool = false) -> some View {
        NavigationLink(value: page) {
            PanelSettingPageRow(icon: icon, name: name, summary: summary, first: first, ink: ink)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(name)
        .accessibilityValue(summary ?? "")
        .accessibilityIdentifier("settings.\(id)")
    }

    /// What page.html's foot offers to change in the panel's own setup, each while the frame says so: the release to
    /// update to, held to confirm, and, until declined with Not now, the statusline bridge and the tab status hand-over.
    @ViewBuilder private var offersCard: some View {
        let update = frame?.update
        let statusline = frame?.offersStatusline == true && store.isOn(.offerStatusline)
        let tabStatus = frame?.tabStatus == .contested
        if update != nil || statusline || tabStatus {
            PanelSettingCard(title: "Offers", ink: ink) {
                if let update {
                    PanelSettingLine(ink: ink) {
                        Text("\(update) is available: pull it into this checkout, run install.sh and restart the panel.")
                            .panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
                            .padding(.vertical, 8)
                    }
                    let tile = PanelTileAction(kind: .update, title: "Update to \(update)", symbol: "arrow.down.circle",
                                               hint: "pull \(update), run install.sh and restart the panel",
                                               destructive: true)
                    PanelHoldTile(tile: tile, ink: ink, look: .row) {
                        actions.send(.update, subject: "Panel", action: tile.title, heldToConfirm: true)
                    }
                    .overlay(alignment: .top) { PanelDottedRule(ink: ink) }
                }
                if statusline {
                    PanelSettingLine(ink: ink) {
                        offer(title: "No context figures",
                              why: "Cards miss their context %, model and effort because the statusline bridge is not in "
                                  + "~/.claude/settings.json. Install points statusLine at it, after a backup; your own "
                                  + "statusline keeps running inside it.",
                              go: "Install", action: "Install the statusline bridge", request: .installStatusline,
                              later: .offerStatusline)
                    }
                }
                if tabStatus {
                    PanelSettingLine(ink: ink) {
                        VStack(alignment: .leading, spacing: px(4)) {
                            offerText(title: "iTerm2 writes the Claude tabs",
                                      why: "iTerm2's cc-status hooks in ~/.claude/settings.json write the status under "
                                          + "Claude tabs, so the panel leaves those tabs alone. Removing them lets the panel "
                                          + "write every agent's tab; the file is copied first.")
                            offerButtons(go: "Remove iTerm2 hooks", later: .offerTabStatus) {
                                actions.send(.handOverTabStatus, subject: "Panel", action: "Remove iTerm2 hooks")
                            }
                        }
                    }
                }
            }
        }
    }

    private func offer(title: String, why: String, go: String, action: String, request: PanelRequest<PanelDone>,
                       later: PanelToggle) -> some View {
        VStack(alignment: .leading, spacing: px(4)) {
            offerText(title: title, why: why)
            offerButtons(go: go, later: later) { actions.send(request, subject: "Panel", action: action) }
        }
    }

    private func offerText(title: String, why: String) -> some View {
        VStack(alignment: .leading, spacing: px(3)) {
            Text(title).panelFont(12, .semibold).foregroundStyle(ink.fg)
            Text(why).panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 10)
        .accessibilityElement(children: .combine)
    }

    /// The offer's own button and Not now, which stops the offer as page.html's does.
    private func offerButtons(go: String, later: PanelToggle, _ take: @escaping () -> Void) -> some View {
        HStack(spacing: 20) {
            panelSheetButton(go, action: take).buttonStyle(.borderless)
            panelSheetButton("Not now") { store.save(.toggle(later, false), label: "Not now") }.buttonStyle(.borderless)
        }
        .panelFont(12, .semibold)
    }

    /// What this device keeps for itself, not a setting of the Mac's: whether notifications ask here and take answers.
    @ViewBuilder private var deviceCard: some View {
        let label = "Answer from notifications"
        PanelSettingCard(ink: ink) {
            PanelSettingLine(first: true, ink: ink) {
                PanelSettingControlRow(label: label, ink: ink) {
                    HStack(spacing: px(6)) {
                        if notices.isWorking { ProgressView().controlSize(.small) }
                        PanelSettingSwitch(isOn: notices.isOn, ink: ink)
                    }
                }
            }
            .panelSwitchRow(label, isOn: Binding(get: { notices.isOn }, set: { notices.turn($0) }),
                            note: notices.isWorking ? "In progress" : nil)
            .disabled(notices.isWorking)
            .accessibilityIdentifier("settings.notices")
            if let refusal = notices.refusal {
                Text(refusal).panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 14)
                    .padding(.bottom, 10)
                    .accessibilityIdentifier("settings.notices.refusal")
            }
        }
        PanelSettingFoot(words: "On this device: while you're away from the Mac, a session's question comes here with its "
                             + "answers as buttons, and a finished turn does when the Mac notifies you of it too. A device that scans another Mac's code stays registered at the first "
                             + "Mac until that Mac forgets it.", ink: ink)
    }

    /// What the Mac keeps that the panel's foot opens, its History sessions and its activity, and the panel's own setup.
    private var macCard: some View {
        PanelSettingCard(ink: ink) {
            opens(.history, as: "history", .symbol("clock.arrow.circlepath"), "History", first: true)
            opens(.activity, as: "activity", .symbol("chart.bar"), "Activity")
            opens(.panel, as: "panel", .symbol("macwindow"), "The panel",
                  summary: frame?.repository == nil ? "Rebuild" : "Rebuild, repository, releases")
        }
    }

    // MARK: The panel's page

    /// The panel's own setup on the Mac, as page.html's foot and reload button offer it.
    private var panelPage: some View {
        PanelSettingsPage(title: "The panel", store: store, ink: ink) {} cards: {
            PanelSettingCard(ink: ink) {
                PanelSettingLine(first: true, ink: ink) {
                    panelSheetButton("Rebuild the panel") {
                        actions.send(.rebuild, subject: "Panel", action: "Rebuild")
                    }
                }
                if frame?.repository != nil {
                    PanelSettingLine(ink: ink) {
                        panelSheetButton("Open the repository on the Mac") {
                            actions.send(.github(.repository), subject: "GitHub", action: "Open the repository")
                        }
                    }
                    PanelSettingLine(ink: ink) {
                        panelSheetButton("Open the releases on the Mac") {
                            actions.send(.github(.releases), subject: "GitHub", action: "Open the releases")
                        }
                    }
                }
            }
            .panelFont(12)
            PanelSettingFoot(words: "The Mac runs \(frame?.version.map { "release \($0)" } ?? "an unreleased checkout").", ink: ink)
                .accessibilityIdentifier("panel.version")
            PanelSettingFoot(words: "Rebuild registers the panel again, so iTerm2 draws it anew in every window.", ink: ink)
        }
    }
}
