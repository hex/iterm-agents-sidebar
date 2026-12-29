// ABOUTME: One topic of the phone's settings as a page: page.html's rows for it, each saved at once, and on On a card a
// ABOUTME: pinned card that redraws with them. The table of the topics' names, symbols and rows is here too.
import PhonePairing
import SwiftUI

/// One row of page.html's SETTING_ROWS.
enum PanelSettingRow: Identifiable {
    case toggle(PanelToggle, String, needs: PanelSettingNeed? = nil, note: String? = nil)
    /// A number with a fraction, from its range in steps; `percent` shows 0 to 1 as 0% to 100%.
    case fraction(PanelNumber, String, step: Double, unit: String, needs: PanelSettingNeed? = nil)
    case whole(PanelWholeNumber, String, low: Int, high: Int, step: Int, unit: String)
    /// A whole number at a few stops, equally far apart on its rail and each named under it.
    case stops(PanelWholeNumber, String, PanelStops)
    case choice(PanelChoice, String, note: String? = nil)
    /// page.html's Text size stepper, over ui_scale.
    case textSize
    /// page.html's offers row: both offers on the foot again.
    case offersAgain

    var id: String {
        switch self {
        case let .toggle(toggle, _, _, _): toggle.rawValue
        case let .fraction(number, _, _, _, _): number.rawValue
        case let .whole(number, _, _, _, _, _), let .stops(number, _, _): number.rawValue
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

    /// Whether the row draws a rail under its name.
    var isRail: Bool {
        switch self {
        case .fraction, .whole, .stops: true
        default: false
        }
    }
}

extension PanelSettingsTopic {
    /// The topic's name, as page.html heads its card.
    var head: String {
        switch self {
        case .alerts: "Alerts"
        case .waiting: "When a session waits for you"
        case .finished: "When one finishes"
        case .taskmaster: "Taskmaster"
        case .look: "Look"
        case .onACard: "On a card"
        case .rows: "Rows"
        case .experimental: "Experimental"
        }
    }

    /// The name of the page of the topic's rows, between Back and Done, which has no room for the whole of the longest.
    /// The taskmaster's rows are a page further, past its switch.
    var title: String {
        switch self {
        case .waiting: "When a session waits"
        case .taskmaster: "How it decides"
        default: head
        }
    }

    var icon: PanelSettingIcon {
        switch self {
        case .alerts: .symbol("bell")
        case .waiting: .symbol("questionmark.bubble")
        case .finished: .symbol("checkmark.circle")
        case .taskmaster: .mark(PanelMark.taskmaster)
        case .look: .symbol("paintpalette")
        case .onACard: .symbol("rectangle.and.text.magnifyingglass")
        case .rows: .symbol("list.bullet")
        case .experimental: .symbol("flask")
        }
    }

    /// What the topic's rows do, under their card, where the rows alone do not say.
    var foot: String? {
        guard self == .taskmaster else { return nil }
        return "While you are away, the model picks the recommended option for a question that has waited. On Instant it "
            + "answers at once, also while you are at the Mac. Before each answer, the panel saves a snapshot in the "
            + "project's git repository."
    }

    /// page.html's SETTING_ROWS but Mobile access, which only the Mac's own page changes, and the taskmaster's switch,
    /// which its page draws beside its hood.
    var rows: [PanelSettingRow] {
        switch self {
        case .alerts: [
            .toggle(.sound, "Play sounds"),
            .fraction(.volume, "Volume", step: 0.05, unit: "%", needs: .switchOn(.sound)),
            .toggle(.notify, "Show macOS notifications"),
        ]
        case .waiting: [
            .toggle(.soundBlocked, "Sound", needs: .switchOn(.sound)),
            .toggle(.notifyBlocked, "Notification", needs: .switchOn(.notify)),
            .toggle(.focusBlocked, "Bring it forward"),
            .toggle(.returnAfterBlocked, "Go back once it resumes", needs: .switchOn(.focusBlocked)),
        ]
        case .finished: [
            .toggle(.soundDone, "Sound", needs: .switchOn(.sound)),
            .toggle(.notifyDone, "Notification", needs: .switchOn(.notify)),
            .toggle(.finishedFirst, "Lift its card first"),
            .toggle(.finishedWash, "Green wash"),
            .toggle(.markBadge, "Done as the pane's badge"),
            .toggle(.tabStatus, "Status under the tab title"),
        ]
        case .taskmaster: [
            .choice(.taskmasterModel, "Model"),
            .stops(.taskmasterSureness, "How sure it must be", .sureness),
            .stops(.taskmasterWait, "How long a question waits first", .wait),
        ]
        case .look: [
            .choice(.cardStyle, "Card style"),
            .choice(.cardAnatomy, "Card anatomy"),
            .toggle(.followTerminal, "Match the Mac panel to the terminal's background"),
            .toggle(.tabColour, "Session colour on the tab"),
            .textSize,
            .choice(.shellFont, "Shell names"),
            .choice(.providerMark, "Provider badge"),
        ]
        case .onACard: [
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
        ]
        case .rows: [
            .whole(.contextThreshold, "Warn above", low: 0, high: 100, step: 5, unit: "%"),
            .whole(.cpuThreshold, "CPU heavy at", low: 25, high: 400, step: 25, unit: "%"),
            .fraction(.memoryThreshold, "Memory heavy at", step: 0.5, unit: " GB"),
            .fraction(.diskThreshold, "Disk heavy at", step: 1, unit: " GB"),
            .fraction(.lowDiskThreshold, "Low disk under", step: 10, unit: " GB"),
            .choice(.order, "Order"),
            .offersAgain,
        ]
        case .experimental: [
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
        ]
        }
    }

    /// The topic whose page has `toggle`, and the words of its row there.
    static func home(of toggle: PanelToggle) -> (topic: PanelSettingsTopic, label: String)? {
        for topic in allCases {
            for case let .toggle(own, label, _, _) in topic.rows where own == toggle { return (topic, label) }
        }
        return nil
    }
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

extension PanelSettingsStore {
    /// Whether the row has what it draws: its setting in the Mac's answer, or, for the offers row, an offer to bring
    /// back.
    func shows(_ row: PanelSettingRow) -> Bool {
        switch row {
        case let .toggle(toggle, _, _, _):
            if case .toggle? = values[toggle.rawValue] { return true }
        case let .fraction(number, _, _, _, _):
            if case .number? = values[number.rawValue] { return true }
        case let .whole(number, _, _, _, _, _), let .stops(number, _, _):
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
}

/// A page of the settings sheet: its cards on the panel's ground under whatever it pins, or, until the Mac's settings
/// are read, that they are being read or could not be.
struct PanelSettingsPage<Pinned: View, Cards: View>: View {
    let title: String
    /// What the UI tests know the page's list by.
    var list = "settings.page"
    let store: PanelSettingsStore
    let ink: PanelInk
    @ViewBuilder let pinned: Pinned
    @ViewBuilder let cards: Cards

    var body: some View {
        VStack(spacing: 0) {
            pinned
            ScrollView {
                VStack(alignment: .leading, spacing: 14) { content }
                    .padding(.horizontal, 16)
                    .padding(.top, px(10))
                    .padding(.bottom, px(40))
                    .frame(maxWidth: .infinity)
            }
            .scrollIndicators(.visible)
            .scrollIndicatorsFlash(onAppear: true)
            .mask { edgeFade }
            .accessibilityIdentifier(list)
        }
        .background(ink.bg.ignoresSafeArea())
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }

    /// The cards fade in under the bar and out above the sheet's foot, as page.html's drawer fades them.
    private var edgeFade: some View {
        VStack(spacing: 0) {
            LinearGradient(colors: [.clear, .black], startPoint: .top, endPoint: .bottom).frame(height: px(10))
            Color.black
            LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom).frame(height: px(56))
            Color.clear.frame(height: px(8))
        }
    }

    @ViewBuilder private var content: some View {
        switch store.read {
        case .reading:
            PanelSettingCard(ink: ink) {
                PanelSettingLine(first: true, ink: ink) {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text("Reading the Mac's settings…").panelFont(12).foregroundStyle(ink.dim)
                    }
                }
            }
        case .failed:
            PanelSettingCard(ink: ink) {
                PanelSettingLine(first: true, ink: ink) {
                    Text("The phone could not read the Mac's settings.").panelFont(12).foregroundStyle(ink.dim)
                }
                PanelSettingLine(ink: ink) {
                    panelSheetButton("Read them again", action: store.load).panelFont(12, .medium)
                        .accessibilityIdentifier("settings.readAgain")
                }
            }
        case .read:
            cards
        }
    }
}

/// Its content at the content's own height, up to `most`; what is past it runs over the foot.
private struct CappedHeight: Layout {
    let most: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let size = subviews[0].sizeThatFits(ProposedViewSize(width: proposal.width, height: nil))
        return CGSize(width: size.width, height: min(size.height, most))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews[0].place(at: bounds.origin, proposal: ProposedViewSize(width: bounds.width, height: nil))
    }
}

struct PanelSettingsTopicPage: View {
    let topic: PanelSettingsTopic
    let store: PanelSettingsStore
    /// The card pinned to the top, as the page's switches would draw it; nil on a page that changes nothing of a card.
    let preview: PanelCardRows?
    /// What the Mac says of itself, for the rows that depend on it.
    var frame: PanelFrame?
    let context: PanelContext
    @Environment(\.panelScale) private var scale

    private var ink: PanelInk { context.ink }

    var body: some View {
        PanelSettingsPage(title: topic.title, store: store, ink: ink) {
            if let preview { previewCard(preview) }
        } cards: {
            let shown = topic.rows.filter(store.shows)
            let guides = PanelGuide.guides(shown.map(parent))
            PanelSettingCard(ink: ink) {
                ForEach(shown.indices, id: \.self) { index in
                    line(shown[index], guide: guides[index], first: index == 0)
                }
            }
            if let foot = topic.foot { PanelSettingFoot(words: foot, ink: ink) }
            let heldOff = shown.compactMap(needElsewhere)
            if !heldOff.isEmpty { PanelSettingFoot(words: heldOff.joined(separator: " "), ink: ink) }
        }
    }

    /// The setting the row hangs from on this page; nil for a row of its own, and for one whose switch is another
    /// topic's.
    private func parent(_ row: PanelSettingRow) -> PanelSettingNeed? {
        guard let need = row.needs, case let .switchOn(toggle) = need,
              PanelSettingsTopic.home(of: toggle)?.topic == topic else { return nil }
        return need
    }

    /// Where the switch is that holds the row off, when that is another topic's page.
    private func needElsewhere(_ row: PanelSettingRow) -> String? {
        guard case let .toggle(_, label, .switchOn(toggle)?, _) = row, store.values[toggle.rawValue] != nil,
              !store.isOn(toggle), let home = PanelSettingsTopic.home(of: toggle), home.topic != topic else { return nil }
        return "\(label) needs \(home.label), under \(home.topic.head)."
    }

    // MARK: The preview

    private var cardSettings: PanelCardSettings {
        let base = context.settings
        func on(_ toggle: PanelToggle, _ fallback: Bool) -> Bool {
            if case let .toggle(_, value)? = store.values[toggle.rawValue] { return value }
            return fallback
        }
        var threshold = base.contextThreshold
        if case let .wholeNumber(_, value)? = store.values[PanelWholeNumber.contextThreshold.rawValue] { threshold = Double(value) }
        var projectCommands = base.projectCommands
        if case let .projectCommands(place)? = store.values[PanelChoice.projectCommands.key] { projectCommands = place }
        return PanelCardSettings(contextThreshold: threshold, showBranch: on(.showBranch, base.showBranch),
                                 showModel: on(.showModel, base.showModel), showTask: on(.showTask, base.showTask),
                                 showTaskActivity: on(.showTaskActivity, base.showTaskActivity),
                                 showTaskAge: on(.showTaskAge, base.showTaskAge),
                                 showTaskBar: on(.showTaskBar, base.showTaskBar),
                                 showAgents: on(.showAgents, base.showAgents),
                                 finishedWash: on(.finishedWash, base.finishedWash), projectCommands: projectCommands)
    }

    private let previewCap: CGFloat = 220

    /// The preview whole, with the ring and lift a card draws outside its frame, or fading out at the foot of one cut
    /// there.
    private var previewFade: some View {
        GeometryReader { shown in
            let cut = shown.size.height >= previewCap
            VStack(spacing: 0) {
                Color.black
                if cut {
                    LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom).frame(height: px(56))
                }
            }
            .padding([.top, .horizontal], px(-8))
            .padding(.bottom, cut ? 0 : px(-8))
        }
    }

    private func previewCard(_ card: PanelCardRows) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Preview").font(.footnote.weight(.semibold)).foregroundStyle(ink.dim)
                .padding(.horizontal, 16)
                .accessibilityAddTraits(.isHeader)
            // A card with many subagents would leave the page's rows no room.
            CappedHeight(most: previewCap) {
                PanelCard(rows: card, context: PanelContext(ink: ink, settings: cardSettings, now: context.now))
            }
            .mask { previewFade }
            .environment(\.panelButtonsHidden, true)
            .allowsHitTesting(false)
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 10)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("settings.preview")
    }

    // MARK: Rows

    /// A row in its line, from the card's one edge to the other. A switch's line is the switch.
    @ViewBuilder private func line(_ setting: PanelSettingRow, guide: PanelGuide?, first: Bool) -> some View {
        let line = PanelSettingLine(guide: guide, elbow: setting.isRail ? PanelSettingRail.elbow(at: scale) : nil,
                                    first: first, ink: ink) { row(setting) }
        if case let .toggle(toggle, label, _, note) = setting {
            line.panelSwitchRow(label, isOn: Binding(get: { store.isOn(toggle) },
                                                     set: { store.save(.toggle(toggle, $0), label: label) }),
                                note: macNote(toggle) ?? note)
                .disabled(isHeldOff(setting))
        } else {
            line
        }
    }

    /// Whether another setting, as it is now, leaves this one nothing to do.
    private func isHeldOff(_ row: PanelSettingRow) -> Bool { row.needs.map { !$0.isMet(in: store.values) } ?? false }

    @ViewBuilder private func row(_ row: PanelSettingRow) -> some View {
        let dimmed = isHeldOff(row)
        switch row {
        case let .toggle(toggle, label, _, note):
            labelled(label, note: macNote(toggle) ?? note, dimmed: dimmed) {
                PanelSettingSwitch(isOn: store.isOn(toggle), ink: ink)
            }
        case let .fraction(number, label, step, unit, _):
            if case let .number(_, value)? = store.values[number.rawValue] {
                rail(label, value, range: number.sheetRange, step: step, unit: unit, dimmed: dimmed) {
                    .number(number, $0)
                }
            }
        case let .whole(number, label, low, high, step, unit):
            if case let .wholeNumber(_, value)? = store.values[number.rawValue] {
                rail(label, Double(value), range: Double(low)...Double(high), step: Double(step), unit: unit,
                     dimmed: dimmed) { .wholeNumber(number, Int($0.rounded())) }
            }
        case let .stops(number, label, stops):
            if case let .wholeNumber(_, value)? = store.values[number.rawValue] {
                // The rail counts the stops. Until one is picked the figure is the Mac's own value, which may be between two.
                let stop = Double(stops.index(nearest: value))
                PanelSettingRail(label: label, value: stop,
                                 scale: PanelTickScale(range: 0...Double(stops.values.count - 1), step: 1),
                                 figure: { stops.figure($0 == stop ? value : stops.values[Int($0)]) },
                                 stops: stops.names, ink: ink) {
                    // A drag that comes back to where it set off changes nothing.
                    if $0 != stop { store.save(.wholeNumber(number, stops.values[Int($0)]), label: label) }
                }
            }
        case let .choice(choice, label, note):
            if let current = choice.value(store.values[choice.key]) {
                labelled(label, note: note, dimmed: dimmed) {
                    PanelSettingMenu(label: label, options: options(choice), current: current, ink: ink) { picked in
                        if let setting = choice.setting(picked) { store.save(setting, label: label) }
                    }
                }
            }
        case .textSize:
            if case let .number(_, value)? = store.values[PanelNumber.uiScale.rawValue] {
                labelled("Text size", dimmed: dimmed) {
                    PanelTextSizeStepper(size: PanelTextSize(nearest: value), ink: ink) {
                        store.save(.number(.uiScale, $0.value), label: "Text size")
                    }
                }
            }
        case .offersAgain:
            panelSheetButton("Show the foot's offers again") {
                store.save(.toggle(.offerStatusline, true), .toggle(.offerTabStatus, true),
                           label: "Show the foot's offers again")
            }
            .panelFont(12)
        }
    }

    /// What the Mac says under a switch: that its iTerm2 is too old for a status under a tab's title, or which background
    /// it read from the terminal while the panel follows it.
    private func macNote(_ toggle: PanelToggle) -> String? {
        guard let frame else { return nil }
        switch toggle {
        case .tabStatus: return frame.tabStatus == .unavailable ? "Needs iTerm2 3.7.6" : nil
        case .followTerminal where store.isOn(.followTerminal):
            return frame.terminalBackground.map { "Terminal background \($0)" } ?? "Terminal background (not read)"
        default: return nil
        }
    }

    /// The Mac reads its terminals' font once; where it could not, the choice says so.
    private func options(_ choice: PanelChoice) -> [(value: String, label: String)] {
        guard choice == .shellFont, let frame, !frame.readsTerminalFont else { return choice.options }
        return choice.options.map { ($0.value, $0.value == "terminal" ? "Terminal font (not read)" : $0.label) }
    }

    private func labelled(_ label: String, note: String? = nil, dimmed: Bool,
                          @ViewBuilder control: () -> some View) -> some View {
        PanelSettingControlRow(label: label, note: note, dimmed: dimmed, ink: ink, control: control)
    }

    private func rail(_ label: String, _ value: Double, range: ClosedRange<Double>, step: Double, unit: String,
                      dimmed: Bool, setting: @escaping (Double) -> PanelSetting) -> some View {
        PanelSettingRail(label: label, value: value, scale: PanelTickScale(range: range, step: step),
                         figure: { figure($0, unit: unit, upTo: range.upperBound) }, ink: ink) {
            store.save(setting($0), label: label)
        }
        .disabled(dimmed)
        .opacity(dimmed ? 0.4 : 1)
    }

    /// page.html's figures: a 0 to 1 fraction as a percentage, any other number with its unit.
    private func figure(_ value: Double, unit: String, upTo upper: Double) -> String {
        if unit == "%" && upper <= 1 { return "\(Int((value * 100).rounded()))%" }
        return value == value.rounded() ? "\(Int(value))\(unit)" : String(format: "%.1f", value) + unit
    }
}
