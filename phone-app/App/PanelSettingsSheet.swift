// ABOUTME: The Mac's settings on the phone: the panel's offers first, then every row page.html's settings sheet has but
// ABOUTME: Mobile access, each saved at once, under a pinned card that redraws with them; History, activity and setup below.
import PhonePairing
import SwiftUI

/// A choice setting: its key, its options as page.html words them, and how a pick becomes a setting to save.
enum PanelChoice: CaseIterable {
    case cardStyle, cardAnatomy, shellFont, providerMark, order

    var options: [(value: String, label: String)] {
        switch self {
        case .cardStyle: [("cards", "Cards"), ("hairlines", "Hairlines"), ("air", "Air"), ("inset", "Inset rules"),
                          ("outlines", "Outlines"), ("serenity", "Serenity")]
        case .cardAnatomy: [("task", "Task first"), ("name", "Name first")]
        case .shellFont: [("system", "System"), ("mono", "SF Mono"), ("terminal", "Terminal font")]
        case .providerMark: [("tag", "Tag by the name"), ("corner", "Icon in the corner"), ("groups", "Group by provider"),
                             ("off", "Off")]
        case .order: [("terminal", "Follow the terminals"), ("name", "By name"), ("attention", "By attention"),
                      ("hand", "By hand")]
        }
    }

    var key: String {
        switch self {
        case .cardStyle: "card_style"
        case .cardAnatomy: "card_anatomy"
        case .shellFont: "shell_font"
        case .providerMark: "provider_mark"
        case .order: "order"
        }
    }

    func setting(_ value: String) -> PanelSetting? {
        switch self {
        case .cardStyle: PanelCardStyle(rawValue: value).map(PanelSetting.cardStyle)
        case .cardAnatomy: PanelCardAnatomy(rawValue: value).map(PanelSetting.cardAnatomy)
        case .shellFont: PanelShellFont(rawValue: value).map(PanelSetting.shellFont)
        case .providerMark: PanelProviderMarkStyle(rawValue: value).map(PanelSetting.providerMark)
        case .order: PanelOrder(rawValue: value).map(PanelSetting.order)
        }
    }

    func value(_ setting: PanelSetting?) -> String? {
        switch setting {
        case let .cardStyle(style)?: style.rawValue
        case let .cardAnatomy(anatomy)?: anatomy.rawValue
        case let .shellFont(font)?: font.rawValue
        case let .providerMark(mark)?: mark.rawValue
        case let .order(order)?: order.rawValue
        default: nil
        }
    }
}

/// One row of page.html's SETTING_ROWS.
enum PanelSettingRow: Identifiable {
    case toggle(PanelToggle, String, needs: PanelToggle? = nil, note: String? = nil)
    /// A number with a fraction, from its range in steps; `percent` shows 0 to 1 as 0% to 100%.
    case fraction(PanelNumber, String, step: Double, unit: String, needs: PanelToggle? = nil)
    case whole(PanelWholeNumber, String, low: Int, high: Int, step: Int, unit: String)
    case choice(PanelChoice, String)
    /// page.html's offers row: both offers on the foot again.
    case offersAgain

    var id: String {
        switch self {
        case let .toggle(toggle, _, _, _): toggle.rawValue
        case let .fraction(number, _, _, _, _): number.rawValue
        case let .whole(number, _, _, _, _, _): number.rawValue
        case let .choice(choice, _): choice.key
        case .offersAgain: "offers"
        }
    }

    var needs: PanelToggle? {
        switch self {
        case let .toggle(_, _, needs, _), let .fraction(_, _, _, _, needs): needs
        default: nil
        }
    }
}

struct PanelSettingSection: Identifiable {
    let head: String
    let rows: [PanelSettingRow]
    var id: String { head }

    /// page.html's SETTING_ROWS but Mobile access, which only the Mac's own page changes.
    static let all: [PanelSettingSection] = [
        PanelSettingSection(head: "Alerts", rows: [
            .toggle(.sound, "Play sounds"),
            .fraction(.volume, "Volume", step: 0.05, unit: "%", needs: .sound),
            .toggle(.notify, "Show macOS notifications"),
        ]),
        PanelSettingSection(head: "When a session waits for you", rows: [
            .toggle(.soundBlocked, "Sound", needs: .sound),
            .toggle(.notifyBlocked, "Notification", needs: .notify),
            .toggle(.focusBlocked, "Bring it forward"),
            .toggle(.returnAfterBlocked, "Go back once it resumes", needs: .focusBlocked),
        ]),
        PanelSettingSection(head: "When one finishes", rows: [
            .toggle(.soundDone, "Sound", needs: .sound),
            .toggle(.notifyDone, "Notification", needs: .notify),
            .toggle(.finishedFirst, "Lift its card first"),
            .toggle(.finishedWash, "Green wash"),
            .toggle(.markBadge, "Done as the pane's badge"),
            .toggle(.tabStatus, "Status under the tab title"),
        ]),
        PanelSettingSection(head: "Look", rows: [
            .choice(.cardStyle, "Card style"),
            .choice(.cardAnatomy, "Card anatomy"),
            .toggle(.followTerminal, "Follow the terminal's background"),
            .toggle(.tabColour, "Session colour on the tab"),
            .fraction(.uiScale, "Text size", step: 0.1, unit: "%"),
            .choice(.shellFont, "Shell names"),
            .choice(.providerMark, "Provider badge"),
        ]),
        PanelSettingSection(head: "On a card", rows: [
            .toggle(.showBranch, "Branch"),
            .toggle(.showTask, "Task"),
            .toggle(.showTaskActivity, "What it is doing", needs: .showTask),
            .toggle(.showTaskAge, "How old the report is", needs: .showTask),
            .toggle(.showTaskBar, "Progress bar", needs: .showTask),
            .toggle(.showTaskList, "Task list", needs: .showTask),
            .toggle(.showModel, "Model"),
            .toggle(.showAgents, "Subagents"),
            .toggle(.showShells, "Background shells"),
            .toggle(.expandShells, "Start expanded", needs: .showShells),
        ]),
        PanelSettingSection(head: "Rows", rows: [
            .whole(.contextThreshold, "Warn above", low: 0, high: 100, step: 5, unit: "%"),
            .whole(.cpuThreshold, "CPU heavy at", low: 25, high: 400, step: 25, unit: "%"),
            .fraction(.memoryThreshold, "Memory heavy at", step: 0.5, unit: " GB"),
            .choice(.order, "Order"),
            .offersAgain,
        ]),
        PanelSettingSection(head: "Experimental", rows: [
            .toggle(.links, "Link cards", note: "Hold a dragged card over another to link them. Two Claude Code "
                    + "sessions become partners that hand each other tasks; with Codex or omp, one hands the other its "
                    + "latest result."),
            .toggle(.commitHeatmap, "Commit heatmap", note: "An agent card's Details shows its project's commits per "
                    + "day for the last twelve weeks, every branch and author, as GitHub draws them."),
            .toggle(.codexMemoryNote, "Hand Codex Claude's memory index", note: "Each new Codex session is sent the "
                    + "project's Claude Code memory index, up to 10 KB of MEMORY.md, so OpenAI receives it too. Codex "
                    + "can read the rest of the file and the notes it lists."),
        ]),
    ]
}

/// The range page.html's sheet gives a fraction setting: narrower than the Mac's clamp for memory, as the page draws it.
extension PanelNumber {
    var sheetRange: ClosedRange<Double> {
        switch self {
        case .volume: 0...1
        case .memoryThreshold: 0.5...8
        case .uiScale: 0.8...1.6
        }
    }
}

struct PanelSettingsSheet: View {
    init(actions: PanelActions, frame: PanelFrame?, preview: PanelCardRows?, context: PanelContext,
         onDone: @escaping () -> Void) {
        self.actions = actions
        self.frame = frame
        self.preview = preview
        self.context = context
        self.onDone = onDone
    }

    let actions: PanelActions
    /// The frame the offers come from: the update, the statusline bridge and the tab status hand-over.
    let frame: PanelFrame?
    /// The card drawn at the top, as the sheet's switches would draw it.
    let preview: PanelCardRows?
    let context: PanelContext
    let onDone: () -> Void
    /// Whether the sheet reads the Mac's settings when it opens; a capture brings its own.
    private var readsTheMac = true
    /// What the Mac answered last: every setting the phone may save, read with its type.
    @State private var values: [String: PanelSetting] = [:]
    @State private var unread: [String] = []
    @State private var read = PanelSettingsRead.reading

    enum PanelSettingsRead: Equatable {
        case reading, read, failed
    }

    private var ink: PanelInk { context.ink }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                if let preview { previewCard(preview) }
                List {
                    switch read {
                    case .reading:
                        HStack(spacing: 10) {
                            ProgressView()
                            Text("Reading the Mac's settings…").foregroundStyle(.secondary)
                        }
                        .frame(minHeight: 44)
                    case .failed:
                        Section {
                            Text("The phone could not read the Mac's settings.").foregroundStyle(.secondary)
                            Button("Read them again", action: load).frame(minHeight: 44)
                                .accessibilityIdentifier("settings.readAgain")
                        }
                    case .read:
                        offersSection
                        ForEach(PanelSettingSection.all) { section in
                            Section(section.head) {
                                ForEach(section.rows) { row in self.row(row) }
                            }
                        }
                        macSection
                        panelSection
                        if !unread.isEmpty {
                            Section {
                                Text("The phone can't read these settings of this Mac: \(unread.joined(separator: ", ")).")
                                    .font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                .listStyle(.insetGrouped)
                .scrollContentBackground(.hidden)
                .background(ink.bg)
            }
            .background(ink.bg)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", action: onDone).accessibilityIdentifier("settings.done")
                }
            }
        }
        .task { if readsTheMac { load() } }
    }

    // MARK: The preview

    private var cardSettings: PanelCardSettings {
        let base = context.settings
        func on(_ toggle: PanelToggle, _ fallback: Bool) -> Bool {
            if case let .toggle(_, value)? = values[toggle.rawValue] { return value }
            return fallback
        }
        var threshold = base.contextThreshold
        if case let .wholeNumber(_, value)? = values[PanelWholeNumber.contextThreshold.rawValue] { threshold = Double(value) }
        return PanelCardSettings(contextThreshold: threshold, showBranch: on(.showBranch, base.showBranch),
                                 showModel: on(.showModel, base.showModel), showTask: on(.showTask, base.showTask),
                                 showTaskActivity: on(.showTaskActivity, base.showTaskActivity),
                                 showTaskAge: on(.showTaskAge, base.showTaskAge),
                                 showTaskBar: on(.showTaskBar, base.showTaskBar),
                                 showAgents: on(.showAgents, base.showAgents),
                                 finishedWash: on(.finishedWash, base.finishedWash))
    }

    private func previewCard(_ card: PanelCardRows) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("PREVIEW").panelFont(10, .bold).tracking(px(0.5)).foregroundStyle(ink.dim)
                .accessibilityAddTraits(.isHeader)
            PanelCard(rows: card, context: PanelContext(ink: ink, settings: cardSettings, now: context.now))
                .allowsHitTesting(false)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(ink.bg)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("settings.preview")
    }

    // MARK: Rows

    @ViewBuilder private func row(_ row: PanelSettingRow) -> some View {
        let dimmed = row.needs.map { !isOn($0) } ?? false
        Group {
            switch row {
            case let .toggle(toggle, label, _, note):
                if case let .toggle(_, on)? = values[toggle.rawValue] {
                    VStack(alignment: .leading, spacing: 4) {
                        Toggle(label, isOn: Binding(get: { on }, set: { save(.toggle(toggle, $0), label) }))
                            .frame(minHeight: 44)
                        if let note { Text(note).font(.footnote).foregroundStyle(.secondary).padding(.bottom, 6) }
                    }
                }
            case let .fraction(number, label, step, unit, _):
                if case let .number(_, value)? = values[number.rawValue] {
                    PanelSettingSlider(label: label, value: value, range: number.sheetRange, step: step, unit: unit) {
                        save(.number(number, $0), label)
                    }
                }
            case let .whole(number, label, low, high, step, unit):
                if case let .wholeNumber(_, value)? = values[number.rawValue] {
                    PanelSettingSlider(label: label, value: Double(value), range: Double(low)...Double(high),
                                       step: Double(step), unit: unit) {
                        save(.wholeNumber(number, Int($0.rounded())), label)
                    }
                }
            case let .choice(choice, label):
                if let current = choice.value(values[choice.key]) {
                    choicePicker(choice, label: label, current: current)
                }
            case .offersAgain:
                if !(isOn(.offerStatusline) && isOn(.offerTabStatus)) {
                    Button("Show the foot's offers again") {
                        saveAll([.toggle(.offerStatusline, true), .toggle(.offerTabStatus, true)],
                                "Show the foot's offers again")
                    }
                    .frame(minHeight: 44)
                }
            }
        }
        .disabled(dimmed)
    }

    private func choicePicker(_ choice: PanelChoice, label: String, current: String) -> some View {
        let binding = Binding(get: { current }, set: { picked in
            if let setting = choice.setting(picked) { save(setting, label) }
        })
        return Picker(label, selection: binding) {
            ForEach(choice.options, id: \.value) { option in Text(option.label).tag(option.value) }
        }
        .pickerStyle(.menu)
        .frame(minHeight: 44)
    }

    /// What page.html's foot offers to change in the panel's own setup, each while the frame says so: the release to
    /// update to, held to confirm, and, until declined with Not now, the statusline bridge and the tab status hand-over.
    @ViewBuilder private var offersSection: some View {
        let update = frame?.update
        let statusline = frame?.offersStatusline == true && isOn(.offerStatusline)
        let tabStatus = frame?.tabStatusContested == true
        if update != nil || statusline || tabStatus {
            Section("Offers") {
                if let update {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("\(update) is available: pull it into this checkout, run install.sh and restart the panel.")
                            .font(.footnote).foregroundStyle(.secondary)
                        let tile = PanelTileAction(kind: .update, title: "Update to \(update)",
                                                   symbol: "arrow.down.circle",
                                                   hint: "pull \(update), run install.sh and restart the panel",
                                                   destructive: true)
                        PanelHoldTile(tile: tile, ink: ink) {
                            actions.send(.update, subject: "Panel", action: tile.title, heldToConfirm: true)
                        }
                    }
                    .padding(.vertical, 6)
                }
                if statusline {
                    offer(title: "No context figures",
                          why: "Cards miss their context %, model and effort because the statusline bridge is not in "
                              + "~/.claude/settings.json. Install points statusLine at it, after a backup; your own "
                              + "statusline keeps running inside it.",
                          go: "Install", action: "Install the statusline bridge", request: .installStatusline,
                          later: .offerStatusline)
                }
                if tabStatus {
                    VStack(alignment: .leading, spacing: 6) {
                        offerText(title: "iTerm2 writes the Claude tabs",
                                  why: "iTerm2's cc-status hooks in ~/.claude/settings.json write the status under "
                                      + "Claude tabs, so the panel leaves those tabs alone. Removing them lets the panel "
                                      + "write every agent's tab; the file is copied first.")
                        offerButtons(go: "Remove iTerm2 hooks", later: .offerTabStatus) {
                            actions.send(.handOverTabStatus, subject: "Panel", action: "Remove iTerm2 hooks")
                        }
                    }
                    .padding(.vertical, 6)
                }
            }
        }
    }

    private func offer(title: String, why: String, go: String, action: String, request: PanelRequest<PanelDone>,
                       later: PanelToggle) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            offerText(title: title, why: why)
            offerButtons(go: go, later: later) { actions.send(request, subject: "Panel", action: action) }
        }
        .padding(.vertical, 6)
    }

    private func offerText(title: String, why: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.body.weight(.semibold))
            Text(why).font(.footnote).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }

    /// The offer's own button and Not now, which stops the offer as page.html's does.
    private func offerButtons(go: String, later: PanelToggle, _ take: @escaping () -> Void) -> some View {
        HStack(spacing: 20) {
            Button(go, action: take).buttonStyle(.borderless).frame(minHeight: 44)
            Button("Not now") { save(.toggle(later, false), "Not now") }.buttonStyle(.borderless).frame(minHeight: 44)
        }
        .font(.subheadline.weight(.semibold))
    }

    /// What the Mac keeps that the panel's foot opens: its History sessions and its activity.
    private var macSection: some View {
        Section {
            NavigationLink("History") { PanelHistoryView(actions: actions) }
                .frame(minHeight: 44)
                .accessibilityIdentifier("settings.history")
            NavigationLink("Activity") { PanelActivityView(actions: actions) }
                .frame(minHeight: 44)
                .accessibilityIdentifier("settings.activity")
        } header: {
            Text("On the Mac")
        } footer: {
            Text("History lists conversations written to lately that have no card; a tap opens one again on the Mac.")
        }
    }

    /// The panel's own setup on the Mac, as page.html's foot and reload button offer it.
    private var panelSection: some View {
        Section {
            Button("Rebuild the panel") {
                actions.send(.rebuild, subject: "Panel", action: "Rebuild")
            }
            .frame(minHeight: 44)
            Button("Open the repository on the Mac") {
                actions.send(.github(.repository), subject: "GitHub", action: "Open the repository")
            }
            .frame(minHeight: 44)
            Button("Open the releases on the Mac") {
                actions.send(.github(.releases), subject: "GitHub", action: "Open the releases")
            }
            .frame(minHeight: 44)
        } header: {
            Text("The panel")
        } footer: {
            Text("Rebuild registers the panel again, so iTerm2 draws it anew in every window.")
        }
    }

    private func isOn(_ toggle: PanelToggle) -> Bool {
        if case let .toggle(_, on)? = values[toggle.rawValue] { return on }
        return false
    }

    // MARK: Reading and saving

    private func load() {
        read = .reading
        var answered = false
        actions.send(.settings, subject: "Settings", action: "Reading the settings", quietWhenAccepted: true,
                     answered: { sheet in
            answered = true
            values = sheet.values
            unread = sheet.unread
            read = .read
        }, ended: {
            if !answered { read = .failed }
        })
    }

    private func save(_ setting: PanelSetting, _ label: String) {
        saveAll([setting], label)
    }

    /// Shows the change at once and saves it; the Mac's answer is the sheet as it keeps it, and a save it did not
    /// answer reads the sheet again, so no switch shows a value the Mac does not hold.
    private func saveAll(_ settings: [PanelSetting], _ label: String) {
        guard let change = PanelSettingsChange(settings) else { return }
        for setting in settings { values[setting.key] = setting }
        var answered = false
        actions.send(.save(change), subject: "Settings", action: label, quietWhenAccepted: true,
                     answered: { sheet in
            answered = true
            values = sheet.values
            unread = sheet.unread
        }, ended: {
            if !answered { load() }
        })
    }

    #if targetEnvironment(simulator)
    /// A capture's sheet, as the Mac would answer it.
    init(actions: PanelActions, frame: PanelFrame?, preview: PanelCardRows?, context: PanelContext,
         captured: PanelSettings) {
        self.actions = actions
        self.frame = frame
        self.preview = preview
        self.context = context
        self.onDone = {}
        _values = State(initialValue: captured.values)
        _unread = State(initialValue: captured.unread)
        _read = State(initialValue: .read)
        readsTheMac = false
    }
    #endif
}

/// A number setting: its label and value over a slider that saves once the thumb is let go.
private struct PanelSettingSlider: View {
    let label: String
    let value: Double
    let range: ClosedRange<Double>
    let step: Double
    let unit: String
    let save: (Double) -> Void
    @State private var dragged: Double?

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(label)
                Spacer(minLength: 8)
                Text(figure(dragged ?? value)).monospacedDigit().foregroundStyle(.secondary)
            }
            Slider(value: Binding(get: { dragged ?? value }, set: { dragged = $0 }), in: range, step: step) { editing in
                if !editing, let dragged {
                    save(dragged)
                    self.dragged = nil
                }
            }
            .accessibilityLabel(label)
            .accessibilityValue(figure(dragged ?? value))
        }
        .frame(minHeight: 60)
    }

    /// page.html's figures: a 0 to 1 fraction as a percentage, a whole number as it is.
    private func figure(_ value: Double) -> String {
        if unit == "%" && range.upperBound <= 1.6 { return "\(Int((value * 100).rounded()))%" }
        return value == value.rounded() ? "\(Int(value))\(unit)" : String(format: "%.1f", value) + unit
    }
}
