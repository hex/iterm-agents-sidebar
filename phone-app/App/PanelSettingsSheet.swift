// ABOUTME: The Mac's settings on the phone: the panel's offers first, then every row page.html's settings sheet has but
// ABOUTME: Mobile access, each saved at once, under a pinned card that redraws with them; below them this device's own
// ABOUTME: setting, History, activity and setup.
import PhonePairing
import SwiftUI

/// A choice setting: its key, its options as page.html words them, and how a pick becomes a setting to save.
enum PanelChoice: CaseIterable {
    case cardStyle, cardAnatomy, shellFont, providerMark, order, projectCommands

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
        case .projectCommands: [("off", "Off"), ("menu", "In the card's menu"), ("card", "On the card"),
                                ("both", "Menu and card")]
        }
    }

    var key: String {
        switch self {
        case .cardStyle: "card_style"
        case .cardAnatomy: "card_anatomy"
        case .shellFont: "shell_font"
        case .providerMark: "provider_mark"
        case .order: "order"
        case .projectCommands: "project_commands"
        }
    }

    func setting(_ value: String) -> PanelSetting? {
        switch self {
        case .cardStyle: PanelCardStyle(rawValue: value).map(PanelSetting.cardStyle)
        case .cardAnatomy: PanelCardAnatomy(rawValue: value).map(PanelSetting.cardAnatomy)
        case .shellFont: PanelShellFont(rawValue: value).map(PanelSetting.shellFont)
        case .providerMark: PanelProviderMarkStyle(rawValue: value).map(PanelSetting.providerMark)
        case .order: PanelOrder(rawValue: value).map(PanelSetting.order)
        case .projectCommands: PanelProjectCommandsPlace(rawValue: value).map(PanelSetting.projectCommands)
        }
    }

    func value(_ setting: PanelSetting?) -> String? {
        switch setting {
        case let .cardStyle(style)?: style.rawValue
        case let .cardAnatomy(anatomy)?: anatomy.rawValue
        case let .shellFont(font)?: font.rawValue
        case let .providerMark(mark)?: mark.rawValue
        case let .order(order)?: order.rawValue
        case let .projectCommands(place)?: place.rawValue
        default: nil
        }
    }
}

/// One row of page.html's SETTING_ROWS.
enum PanelSettingRow: Identifiable {
    case toggle(PanelToggle, String, needs: PanelSettingNeed? = nil, note: String? = nil)
    /// A number with a fraction, from its range in steps; `percent` shows 0 to 1 as 0% to 100%.
    case fraction(PanelNumber, String, step: Double, unit: String, needs: PanelSettingNeed? = nil)
    case whole(PanelWholeNumber, String, low: Int, high: Int, step: Int, unit: String)
    case choice(PanelChoice, String, note: String? = nil)
    /// page.html's Text size stepper, over ui_scale.
    case textSize
    /// page.html's offers row: both offers on the foot again.
    case offersAgain

    var id: String {
        switch self {
        case let .toggle(toggle, _, _, _): toggle.rawValue
        case let .fraction(number, _, _, _, _): number.rawValue
        case let .whole(number, _, _, _, _, _): number.rawValue
        case let .choice(choice, _, _): choice.key
        case .textSize: PanelNumber.uiScale.rawValue
        case .offersAgain: "offers"
        }
    }

    var needs: PanelSettingNeed? {
        switch self {
        case let .toggle(_, _, needs, _), let .fraction(_, _, _, _, needs): needs
        default: nil
        }
    }
}

struct PanelSettingSection: Identifiable {
    let head: String
    let rows: [PanelSettingRow]
    /// The id sheet_folds keeps this card under while it is folded; nil for a card that never folds.
    var fold: String?
    var id: String { head }

    /// page.html's SETTING_ROWS but Mobile access, which only the Mac's own page changes.
    static let all: [PanelSettingSection] = [
        PanelSettingSection(head: "Alerts", rows: [
            .toggle(.sound, "Play sounds"),
            .fraction(.volume, "Volume", step: 0.05, unit: "%", needs: .switchOn(.sound)),
            .toggle(.notify, "Show macOS notifications"),
        ]),
        PanelSettingSection(head: "When a session waits for you", rows: [
            .toggle(.soundBlocked, "Sound", needs: .switchOn(.sound)),
            .toggle(.notifyBlocked, "Notification", needs: .switchOn(.notify)),
            .toggle(.focusBlocked, "Bring it forward"),
            .toggle(.returnAfterBlocked, "Go back once it resumes", needs: .switchOn(.focusBlocked)),
        ]),
        PanelSettingSection(head: "When one finishes", rows: [
            .toggle(.soundDone, "Sound", needs: .switchOn(.sound)),
            .toggle(.notifyDone, "Notification", needs: .switchOn(.notify)),
            .toggle(.finishedFirst, "Lift its card first"),
            .toggle(.finishedWash, "Green wash"),
            .toggle(.markBadge, "Done as the pane's badge"),
            .toggle(.tabStatus, "Status under the tab title"),
        ]),
        PanelSettingSection(head: "Look", rows: [
            .choice(.cardStyle, "Card style"),
            .choice(.cardAnatomy, "Card anatomy"),
            .toggle(.followTerminal, "Match the Mac panel to the terminal's background"),
            .toggle(.tabColour, "Session colour on the tab"),
            .textSize,
            .choice(.shellFont, "Shell names"),
            .choice(.providerMark, "Provider badge"),
        ]),
        PanelSettingSection(head: "On a card", rows: [
            .toggle(.showBranch, "Branch"),
            .toggle(.showTask, "Task"),
            .toggle(.showTaskActivity, "What it is doing", needs: .switchOn(.showTask)),
            .toggle(.showTaskAge, "How old the report is", needs: .switchOn(.showTask)),
            .toggle(.showTaskBar, "Progress bar", needs: .switchOn(.showTask)),
            .toggle(.showTaskList, "Task list", needs: .switchOn(.showTask)),
            .toggle(.showModel, "Model"),
            .toggle(.showAgents, "Subagents"),
            .toggle(.showShells, "Background shells"),
            .toggle(.expandShells, "Start expanded", needs: .switchOn(.showShells)),
        ], fold: "on_card"),
        PanelSettingSection(head: "Rows", rows: [
            .whole(.contextThreshold, "Warn above", low: 0, high: 100, step: 5, unit: "%"),
            .whole(.cpuThreshold, "CPU heavy at", low: 25, high: 400, step: 25, unit: "%"),
            .fraction(.memoryThreshold, "Memory heavy at", step: 0.5, unit: " GB"),
            .fraction(.diskThreshold, "Disk heavy at", step: 1, unit: " GB"),
            .fraction(.lowDiskThreshold, "Low disk under", step: 10, unit: " GB"),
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
            .choice(.projectCommands, "Project commands", note: "A Claude Code card offers the slash commands its "
                    + "project defines in .claude/commands and .claude/skills, read from those folders once a minute. A "
                    + "click types the command into that session and presses Return."),
        ]),
    ]
}

/// The range page.html's sheet gives a fraction setting: narrower than the Mac's clamp for memory, as the page draws it.
extension PanelNumber {
    var sheetRange: ClosedRange<Double> {
        switch self {
        case .volume: 0...1
        case .memoryThreshold: 0.5...8
        case .diskThreshold: 1...50
        case .lowDiskThreshold: 10...200
        case .uiScale: 0.8...1.6
        }
    }
}

struct PanelSettingsSheet: View {
    init(actions: PanelActions, notices: NoticeSwitch, frame: PanelFrame?, preview: PanelCardRows?,
         context: PanelContext, onDone: @escaping () -> Void) {
        self.actions = actions
        self.notices = notices
        self.frame = frame
        self.preview = preview
        self.context = context
        self.onDone = onDone
    }

    let actions: PanelActions
    let notices: NoticeSwitch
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
                ScrollView {
                    VStack(alignment: .leading, spacing: px(9)) { cards }
                        .padding(.horizontal, px(9))
                        .padding(.top, px(2))
                        .padding(.bottom, px(40))
                        .frame(maxWidth: .infinity)
                }
                .scrollIndicators(.visible)
                .scrollIndicatorsFlash(onAppear: true)
                .mask { edgeFade }
                .accessibilityIdentifier("settings.list")
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", action: onDone).accessibilityIdentifier("settings.done")
                }
            }
        }
        .glassSheet()
        .task { if readsTheMac { load() } }
    }

    /// The cards fade in under the preview and out above the sheet's foot, as page.html's drawer fades them.
    private var edgeFade: some View {
        VStack(spacing: 0) {
            LinearGradient(colors: [.clear, .black], startPoint: .top, endPoint: .bottom).frame(height: px(10))
            Color.black
            LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom).frame(height: px(56))
            Color.clear.frame(height: px(8))
        }
    }

    @ViewBuilder private var cards: some View {
        switch read {
        case .reading:
            PanelSettingCard(title: nil, ink: ink) {
                PanelSettingLine(guide: nil, ink: ink) {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text("Reading the Mac's settings…").panelFont(12).foregroundStyle(ink.dim)
                    }
                }
            }
        case .failed:
            PanelSettingCard(title: nil, ink: ink) {
                PanelSettingLine(guide: nil, ink: ink) {
                    Text("The phone could not read the Mac's settings.").panelFont(12).foregroundStyle(ink.dim)
                }
                PanelSettingLine(guide: nil, ink: ink) {
                    panelSheetButton("Read them again", action: load).panelFont(12, .medium)
                        .accessibilityIdentifier("settings.readAgain")
                }
            }
        case .read:
            offersCard
            ForEach(PanelSettingSection.all) { section in sectionCard(section) }
            deviceCard
            macCard
            panelCard
            if !unread.isEmpty {
                foot("The phone can't read these settings of this Mac: \(unread.joined(separator: ", ")).")
            }
        }
    }

    /// A card's foot note, under the card, as page.html's set-foot.
    private func foot(_ words: String) -> some View {
        Text(words)
            .panelFont(11)
            .foregroundStyle(ink.dim)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, px(4))
            .padding(.top, px(-3))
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
            Text("Preview").font(.footnote.weight(.semibold)).foregroundStyle(ink.dim)
                .padding(.horizontal, 16)
                .accessibilityAddTraits(.isHeader)
            PanelCard(rows: card, context: PanelContext(ink: ink, settings: cardSettings, now: context.now))
                .environment(\.panelAnswersHidden, true)
                .allowsHitTesting(false)
        }
        .padding(.horizontal, 12)
        .padding(.bottom, 8)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("settings.preview")
    }

    // MARK: Rows

    /// A topic's card: the rows the Mac's answer holds, each option row on the guide line of the setting it needs.
    private func sectionCard(_ section: PanelSettingSection) -> some View {
        let shown = section.rows.filter(isShown)
        let guides = PanelGuide.guides(shown.map(\.needs))
        let fold = section.fold.map { id in
            (open: folds.isOpen(id), toggle: { save(.names(.sheetFolds, folds.toggling(id)), section.head) })
        }
        return PanelSettingCard(title: section.head, ink: ink, fold: fold) {
            ForEach(shown.indices, id: \.self) { index in
                PanelSettingLine(guide: guides[index], ink: ink) { row(shown[index]) }
            }
        }
    }

    /// The folds the Mac keeps closed, as its answer gives them.
    private var folds: PanelSheetFolds {
        if case let .names(_, closed)? = values[PanelNameList.sheetFolds.rawValue] { return PanelSheetFolds(saved: closed) }
        return PanelSheetFolds(saved: nil)
    }

    /// Whether the row has what it draws: its setting in the Mac's answer, or, for the offers row, an offer to bring
    /// back.
    private func isShown(_ row: PanelSettingRow) -> Bool {
        switch row {
        case let .toggle(toggle, _, _, _):
            if case .toggle? = values[toggle.rawValue] { return true }
        case let .fraction(number, _, _, _, _):
            if case .number? = values[number.rawValue] { return true }
        case let .whole(number, _, _, _, _, _):
            if case .wholeNumber? = values[number.rawValue] { return true }
        case let .choice(choice, _, _):
            return choice.value(values[choice.key]) != nil
        case .textSize:
            if case .number? = values[PanelNumber.uiScale.rawValue] { return true }
        case .offersAgain:
            return !(isOn(.offerStatusline) && isOn(.offerTabStatus))
        }
        return false
    }

    @ViewBuilder private func row(_ row: PanelSettingRow) -> some View {
        let dimmed = row.needs.map { !$0.isMet(in: values) } ?? false
        switch row {
        case let .toggle(toggle, label, _, note):
            if case let .toggle(_, on)? = values[toggle.rawValue] {
                VStack(alignment: .leading, spacing: px(4)) {
                    labelled(label, dimmed: dimmed) {
                        PanelSettingSwitch(label: label, isOn: Binding(get: { on }, set: { save(.toggle(toggle, $0), label) }),
                                           ink: ink)
                    }
                    if let note { rowNote(note) }
                }
            }
        case let .fraction(number, label, step, unit, _):
            if case let .number(_, value)? = values[number.rawValue] {
                labelled(label, dimmed: dimmed) {
                    PanelSettingTicks(label: label, value: value, scale: PanelTickScale(range: number.sheetRange, step: step),
                                      figure: { figure($0, unit: unit, upTo: number.sheetRange.upperBound) }, ink: ink) {
                        save(.number(number, $0), label)
                    }
                }
            }
        case let .whole(number, label, low, high, step, unit):
            if case let .wholeNumber(_, value)? = values[number.rawValue] {
                labelled(label, dimmed: dimmed) {
                    PanelSettingTicks(label: label, value: Double(value),
                                      scale: PanelTickScale(range: Double(low)...Double(high), step: Double(step)),
                                      figure: { figure($0, unit: unit, upTo: Double(high)) }, ink: ink) {
                        save(.wholeNumber(number, Int($0.rounded())), label)
                    }
                }
            }
        case let .choice(choice, label, note):
            if let current = choice.value(values[choice.key]) {
                VStack(alignment: .leading, spacing: px(4)) {
                    labelled(label, dimmed: dimmed) {
                        PanelSettingMenu(label: label, options: choice.options, current: current, ink: ink) { picked in
                            if let setting = choice.setting(picked) { save(setting, label) }
                        }
                    }
                    if let note { rowNote(note) }
                }
            }
        case .textSize:
            if case let .number(_, value)? = values[PanelNumber.uiScale.rawValue] {
                labelled("Text size", dimmed: dimmed) {
                    PanelTextSizeStepper(size: PanelTextSize(nearest: value), ink: ink) {
                        save(.number(.uiScale, $0.value), "Text size")
                    }
                }
            }
        case .offersAgain:
            panelSheetButton("Show the foot's offers again") {
                saveAll([.toggle(.offerStatusline, true), .toggle(.offerTabStatus, true)], "Show the foot's offers again")
            }
            .panelFont(12)
        }
    }

    /// What a row's setting does, in small faint words under it.
    private func rowNote(_ words: String) -> some View {
        Text(words).panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
            .padding(.bottom, px(3))
    }

    /// A setting's words on the left and its control on the right; an option whose setting is off reads faint and
    /// takes no change, as page.html's sheet draws it.
    private func labelled(_ label: String, dimmed: Bool, @ViewBuilder control: () -> some View) -> some View {
        HStack(spacing: px(8)) {
            Text(label)
                .panelFont(12)
                .foregroundStyle(ink.fg)
                .opacity(dimmed ? 0.4 : 1)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityHidden(true)
            Spacer(minLength: px(8))
            control().disabled(dimmed).opacity(dimmed ? 0.4 : 1)
        }
    }

    /// page.html's figures: a 0 to 1 fraction as a percentage, any other number with its unit.
    private func figure(_ value: Double, unit: String, upTo upper: Double) -> String {
        if unit == "%" && upper <= 1 { return "\(Int((value * 100).rounded()))%" }
        return value == value.rounded() ? "\(Int(value))\(unit)" : String(format: "%.1f", value) + unit
    }

    /// What page.html's foot offers to change in the panel's own setup, each while the frame says so: the release to
    /// update to, held to confirm, and, until declined with Not now, the statusline bridge and the tab status hand-over.
    @ViewBuilder private var offersCard: some View {
        let update = frame?.update
        let statusline = frame?.offersStatusline == true && isOn(.offerStatusline)
        let tabStatus = frame?.tabStatusContested == true
        if update != nil || statusline || tabStatus {
            PanelSettingCard(title: "Offers", ink: ink) {
                if let update {
                    PanelSettingLine(guide: nil, ink: ink) {
                        Text("\(update) is available: pull it into this checkout, run install.sh and restart the panel.")
                            .panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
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
                    PanelSettingLine(guide: nil, ink: ink) {
                        offer(title: "No context figures",
                              why: "Cards miss their context %, model and effort because the statusline bridge is not in "
                                  + "~/.claude/settings.json. Install points statusLine at it, after a backup; your own "
                                  + "statusline keeps running inside it.",
                              go: "Install", action: "Install the statusline bridge", request: .installStatusline,
                              later: .offerStatusline)
                    }
                }
                if tabStatus {
                    PanelSettingLine(guide: nil, ink: ink) {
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
        .padding(.top, px(4))
        .accessibilityElement(children: .combine)
    }

    /// The offer's own button and Not now, which stops the offer as page.html's does.
    private func offerButtons(go: String, later: PanelToggle, _ take: @escaping () -> Void) -> some View {
        HStack(spacing: 20) {
            panelSheetButton(go, action: take).buttonStyle(.borderless)
            panelSheetButton("Not now") { save(.toggle(later, false), "Not now") }.buttonStyle(.borderless)
        }
        .panelFont(12, .semibold)
    }

    /// What this device keeps for itself, not a setting of the Mac's: whether notifications ask here and take answers.
    @ViewBuilder private var deviceCard: some View {
        let label = "Answer from notifications"
        PanelSettingCard(title: "On this device", ink: ink) {
            PanelSettingLine(guide: nil, ink: ink) {
                VStack(alignment: .leading, spacing: px(4)) {
                    labelled(label, dimmed: false) {
                        HStack(spacing: px(6)) {
                            if notices.isWorking { ProgressView().controlSize(.small) }
                            PanelSettingSwitch(label: label, isOn: Binding(get: { notices.isOn }, set: { notices.turn($0) }),
                                               ink: ink)
                                .disabled(notices.isWorking)
                                .accessibilityIdentifier("settings.notices")
                        }
                    }
                    if let refusal = notices.refusal {
                        rowNote(refusal).accessibilityIdentifier("settings.notices.refusal")
                    }
                }
            }
        }
        foot("While you're away from the Mac, a session's question comes here with its answers as buttons. "
            + "A device that scans another Mac's code stays registered at the first Mac until that Mac forgets it.")
    }

    /// What the Mac keeps that the panel's foot opens: its History sessions and its activity.
    @ViewBuilder private var macCard: some View {
        PanelSettingCard(title: "On the Mac", ink: ink) {
            PanelSettingLine(guide: nil, ink: ink) {
                NavigationLink { PanelHistoryView(actions: actions) } label: { opens("History") }
                    .accessibilityIdentifier("settings.history")
            }
            PanelSettingLine(guide: nil, ink: ink) {
                NavigationLink { PanelActivityView(actions: actions) } label: { opens("Activity") }
                    .accessibilityIdentifier("settings.activity")
            }
        }
        foot("History lists conversations written to lately that have no card; a tap opens one again on the Mac.")
    }

    /// A row that opens a page: its words, and the chevron page.html's out rows end on.
    private func opens(_ words: String) -> some View {
        HStack {
            Text(words).panelFont(12).foregroundStyle(ink.fg)
            Spacer(minLength: px(8))
            Image(systemName: "chevron.right").font(.system(size: px(10), weight: .semibold)).foregroundStyle(ink.dim)
        }
        .frame(minHeight: panelSheetTarget)
        .contentShape(.rect)
    }

    /// The panel's own setup on the Mac, as page.html's foot and reload button offer it.
    @ViewBuilder private var panelCard: some View {
        PanelSettingCard(title: "The panel", ink: ink) {
            PanelSettingLine(guide: nil, ink: ink) {
                panelSheetButton("Rebuild the panel") {
                    actions.send(.rebuild, subject: "Panel", action: "Rebuild")
                }
            }
            PanelSettingLine(guide: nil, ink: ink) {
                panelSheetButton("Open the repository on the Mac") {
                    actions.send(.github(.repository), subject: "GitHub", action: "Open the repository")
                }
            }
            PanelSettingLine(guide: nil, ink: ink) {
                panelSheetButton("Open the releases on the Mac") {
                    actions.send(.github(.releases), subject: "GitHub", action: "Open the releases")
                }
            }
        }
        .panelFont(12)
        foot("Rebuild registers the panel again, so iTerm2 draws it anew in every window.")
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
    init(actions: PanelActions, notices: NoticeSwitch, frame: PanelFrame?, preview: PanelCardRows?,
         context: PanelContext, captured: PanelSettings) {
        self.actions = actions
        self.notices = notices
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
