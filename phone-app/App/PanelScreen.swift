// ABOUTME: Shows the Mac's live sessions as the panel's own cards, sorted by what they need from you, with the open
// ABOUTME: session's menu beside them on iPad (a sheet on iPhone), and the accounts' limits.
import PhonePairing
import SwiftUI

enum PanelPick: Hashable {
    case limits
}

/// The card whose tray is open.
struct PanelTrayPick: Identifiable, Hashable {
    let id: String
}

/// One tray keeps its terminal even if the Mac stops listing the card beneath it.
private struct TrayPresentation<Content: View>: View {
    let context: PanelContext
    @ViewBuilder let content: (Binding<TerminalVisit?>) -> Content
    @State private var terminal: TerminalVisit?

    var body: some View {
        ZStack { content($terminal) }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .fullScreenCover(item: $terminal) { visit in
                TerminalScreen(visit: visit, ink: context.ink, trayTime: context.now) { terminal = nil }
            }
    }
}

private extension PanelFindChip {
    var label: String {
        switch self {
        case .all: "All"
        case .blocked: "Needs you"
        case .working: "Working"
        case .idle: "Idle"
        case .exited: "Exited"
        }
    }
}

private struct PanelFindBar: View {
    @Binding var text: String
    @Binding var chip: PanelFindChip
    let counts: [PanelFindChip: Int]
    /// The Mac's taskmaster; nil until a frame says how it is.
    let taskmaster: PanelTaskmaster?
    let ink: PanelInk
    let settings: () -> Void
    let openTaskmaster: () -> Void
    @FocusState private var focused: Bool
    /// Whether the bar is as narrow as the list beside a card on iPad, where the badge would leave the field no room.
    @State private var narrow = false

    /// As much of the prompt as the field has room for beside a filter, the hood and its badge.
    private var prompt: String {
        guard let taskmaster else { return "Search sessions" }
        return chip != .all || narrow ? "" : taskmaster.on ? "Search" : "Search sessions"
    }

    /// The hood wears its ON badge while the search field has the room to spare; the green says it alone otherwise.
    private var badged: Bool { taskmaster?.on == true && chip == .all && text.isEmpty && !focused && !narrow }

    var body: some View {
        HStack(spacing: 10) {
            filter
            HStack(spacing: px(6)) {
                Image(systemName: "magnifyingglass").panelButtonGlyph()
                    .foregroundStyle(ink.dim)
                    .accessibilityHidden(true)
                TextField("Search sessions", text: $text, prompt: Text(prompt).foregroundColor(ink.dim))
                    .focused($focused)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                    .onSubmit { focused = false }
                    .onKeyPress(.escape) {
                        if text.isEmpty { chip = .all } else { text = "" }
                        return .handled
                    }
                    .accessibilityIdentifier("panel.find.field")
                if !text.isEmpty {
                    Button { text = "" } label: {
                        Image(systemName: "xmark.circle.fill").panelButtonGlyph()
                            .foregroundStyle(ink.dim)
                            .frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }
                    .accessibilityLabel("Clear search")
                    .accessibilityIdentifier("panel.find.clear")
                }
            }
            .foregroundStyle(ink.fg)
            .tint(ink.fg)
            .padding(.leading, 14)
            .padding(.trailing, text.isEmpty ? 12 : 0)
            .frame(maxWidth: .infinity, minHeight: 50)
            .glass(in: .capsule, interactive: false)
            if let taskmaster { hood(taskmaster) }
            Button(action: settings) {
                Image(systemName: "gearshape").font(.title3).panelButtonGlyph().foregroundStyle(ink.fg)
                    .frame(width: 50, height: 50).contentShape(.circle)
            }
            .glass(in: .circle)
            .accessibilityLabel("Settings")
            .accessibilityIdentifier("panel.settings")
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .onGeometryChange(for: Bool.self) { $0.size.width < 360 } action: { narrow = $0 }
    }

    private func hood(_ taskmaster: PanelTaskmaster) -> some View {
        Button(action: openTaskmaster) {
            HStack(spacing: 6) {
                TaskmasterIcon(mood: .init(taskmaster), ink: ink, unit: 28 / 24)
                if badged {
                    Text("ON").font(.system(size: 12, weight: .bold)).tracking(0.3)
                        .foregroundStyle(ink.onBadgeInk)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 4)
                        .background(ink.onBadge, in: .rect(cornerRadius: 6))
                }
            }
            .frame(width: badged ? 88 : 50, height: 50)
            .contentShape(.capsule)
        }
        .glass(in: .capsule)
        .accessibilityLabel("Taskmaster")
        .accessibilityValue(!taskmaster.on ? "Off" : taskmaster.deciding == nil ? "On" : "On, deciding on a question")
        .accessibilityIdentifier("panel.taskmaster")
    }

    private var filter: some View {
        HStack(spacing: 0) {
            Menu {
                ForEach(PanelFindChip.allCases, id: \.self) { state in
                    let count = counts[state, default: 0]
                    Button { chip = state } label: {
                        Text("\(state.label)  \(count)")
                        if state == chip { Image(systemName: "checkmark") }
                    }
                    .accessibilityLabel("\(state.label), \(count)")
                    .accessibilityAddTraits(state == chip ? .isSelected : [])
                    .accessibilityIdentifier("panel.find.chip.\(state.rawValue)")
                }
            } label: {
                if chip == .all {
                    Image(systemName: "line.3.horizontal.decrease").font(.title3).panelButtonGlyph()
                        .frame(width: 50, height: 50).contentShape(.circle)
                } else {
                    HStack(spacing: 5) {
                        dot(chip)
                        Text(chip.label).font(.subheadline.weight(.medium)).lineLimit(1).minimumScaleFactor(0.8)
                    }
                    .padding(.leading, 12)
                    .frame(minHeight: 50).contentShape(Rectangle())
                }
            }
            .menuOrder(.fixed)
            .accessibilityLabel(chip == .all ? "Filter" : "Filter, \(chip.label)")
            .accessibilityIdentifier("panel.find.filter")
            if chip != .all {
                Button { chip = .all } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(ink.dim)
                        .frame(width: 44, height: 50).contentShape(Rectangle())
                }
                .accessibilityLabel("Clear filter")
                .accessibilityIdentifier("panel.find.reset")
            }
        }
        .foregroundStyle(ink.fg)
        .glass(in: .capsule, interactive: false)
        .layoutPriority(1)
    }

    @ViewBuilder private func dot(_ state: PanelFindChip) -> some View {
        let dim = ink.dim
        switch state {
        case .all: EmptyView()
        case .blocked: Circle().fill(Color.panelOrange).frame(width: px(7), height: px(7))
        case .working: Circle().fill(ink.litInk).frame(width: px(7), height: px(7))
        case .idle: Circle().fill(dim).frame(width: px(7), height: px(7))
        case .exited: Circle().strokeBorder(dim, lineWidth: px(1.5)).frame(width: px(7), height: px(7))
        }
    }
}

/// The list's foot bar over a material that fades in from above it, so the cards blur under it as Mail's list does under
/// its bar. From iOS 26 it is also a safe-area bar, which extends the list's scroll edge effect to it.
private struct FootBar<Bar: View>: ViewModifier {
    @ViewBuilder let bar: () -> Bar

    func body(content: Content) -> some View {
        if #available(iOS 26, *) {
            content.safeAreaBar(edge: .bottom, spacing: 0) { bar().background(alignment: .bottom) { blur } }
        } else {
            content.safeAreaInset(edge: .bottom, spacing: 0) { bar().background(alignment: .bottom) { blur } }
        }
    }

    private var blur: some View {
        Rectangle().fill(.ultraThinMaterial)
            .mask(LinearGradient(stops: [.init(color: .clear, location: 0), .init(color: .black, location: 0.45)],
                                 startPoint: .top, endPoint: .bottom))
            .padding(.top, -24)
            .ignoresSafeArea(.container, edges: .bottom)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// The clock belongs to the list so a row coming back on screen cannot start another pulse.
struct TaskmasterPulse {
    static let duration: Duration = .milliseconds(550)
    let taskmaster: PanelTaskmaster
    let card: PanelCardRows
    /// A long scroll can span several answers. Each stays spent until the list draws the live cards.
    let picks: [String: PanelTaskmaster.Choice]
    let start = ContinuousClock.now
    var ringing = true
    var end: ContinuousClock.Instant { start + Self.duration }
}

extension EnvironmentValues {
    @Entry var panelTaskmaster: PanelTaskmaster? = nil
    @Entry var taskmasterPulse: TaskmasterPulse? = nil
}

struct PanelScreen: View {
    let panel: PanelSession
    let notices: NoticeSwitch
    let voice: VoiceSwitch
    /// A notification the owner tapped, whose session's card opens here.
    let tap: NoticeTap
    let onScanAgain: () -> Void
    private let onUnderstood: () -> Void
    /// Epoch seconds to measure ages against; nil follows the clock.
    var fixedNow: Double?
    @State private var selection: PanelPick?
    @State private var column: NavigationSplitViewColumn
    @State private var actions: PanelActions
    private struct ListDraw {
        let shown: PanelShown
        let cannotReachMac: Bool
        let now: Double
        /// A finger can land after the question left the frame but while its rows are still on screen.
        var answering: PanelCardRows?
    }
    @State private var hold = PanelListHold<ListDraw>()
    @State private var choosing: PanelCardRows?
    @State private var pulse: TaskmasterPulse?
    @Environment(\.accessibilityReduceMotion) private var still
    @State private var drag = PanelCardDrag()
    /// Waits for a lifted card to be dropped, unless a finger comes down on the list again first.
    @State private var drop: Task<Void, Never>?
    /// Only a Simulator capture supplies preloaded actions (for its toasts).
    private let capturing: Bool
    @State private var findText = ""
    @State private var findChip = PanelFindChip.all
    /// The card whose tray is open, by session id: a sheet on iPhone, the detail column on iPad.
    @State private var tray: PanelTrayPick?
    /// The settings sheet's first page while it is open: the settings, or the taskmaster's page.
    @State private var settingsOpen: PanelSettingsSheet.Start?
    /// Whether the spoken conversation is over the list.
    @State private var talking: Bool
    private let capturedSettings: PanelSettings?
    private let capturedWeek: PanelTaskmasterWeek?
    private let capturedVoice: VoiceSwitch.State?
    @Environment(\.colorScheme) private var scheme
    @Environment(\.horizontalSizeClass) private var sizeClass
    /// The iOS text size as a factor of the default's body: the panel's type and its line boxes grow by it.
    @PanelTextScale private var textScale

    init(panel: PanelSession, notices: NoticeSwitch, voice: VoiceSwitch, tap: NoticeTap, onScanAgain: @escaping () -> Void,
         onUnderstood: @escaping () -> Void, fixedNow: Double? = nil, initialPick: PanelPick? = nil, initialTray: String? = nil,
         capturedSettings: PanelSettings? = nil, capturedWeek: PanelTaskmasterWeek? = nil, capturedVoice: VoiceSwitch.State? = nil,
         talking: Bool = false, actions captureActions: PanelActions? = nil) {
        self.panel = panel
        self.notices = notices
        self.voice = voice
        self.tap = tap
        self.onScanAgain = onScanAgain
        self.onUnderstood = onUnderstood
        self.fixedNow = fixedNow
        self.capturedSettings = capturedSettings
        self.capturedWeek = capturedWeek
        self.capturedVoice = capturedVoice
        _selection = State(initialValue: initialPick)
        _column = State(initialValue: initialPick == nil ? .sidebar : .detail)
        capturing = captureActions != nil
        _actions = State(initialValue: captureActions ?? PanelActions(panel: panel))
        _talking = State(initialValue: talking)
        _tray = State(initialValue: initialTray.map { PanelTrayPick(id: $0) })
        _settingsOpen = State(initialValue: capturedWeek != nil ? .taskmaster : capturedSettings != nil ? .settings : nil)
    }

    private var palette: PanelPalette {
        // The device sets the appearance for both the panel colours and the system controls in its sheets.
        PanelPalette.fixed(dark: scheme == .dark)
    }

    var body: some View {
        Group {
            if let fixedNow {
                split(now: fixedNow)
            } else {
                TimelineView(.periodic(from: .now, by: 1)) { timeline in
                    // Ages hold at the moment the frame went stale, since nothing says they still run.
                    split(now: panel.ageClock.reading(timeline.date.timeIntervalSince1970))
                }
            }
        }
        // Nil until the first frame after an unlock, which is when what waited for the Mac's sessions happens.
        .onChange(of: panel.frame?.noticeRows, initial: true) { _, rows in
            guard !capturing, let rows else { return }
            DeliveredNotices.remove(notAskedIn: rows)
            openTapped()
        }
        .onChange(of: tap.session) { openTapped() }
        .onChange(of: tray?.id, initial: true) { _, id in tap.open = id }
        // The lock takes the panel off the screen with its tray.
        .onDisappear { tap.open = nil }
    }

    /// Opens the tray of the session whose notification was tapped, a teammate's its own, over whatever else is open, once
    /// a frame says which card shows it.
    private func openTapped() {
        guard let session = tap.session, let frame = panel.frame, frame.noticeRows != nil else { return }
        tap.session = nil
        settingsOpen = nil
        talking = false
        let buckets = PanelBuckets(frame, now: Date().timeIntervalSince1970)
        open(buckets.tray(session) == nil ? buckets.card(holding: session)?.id ?? session : session)
    }

    /// Lifting a card ends the touch that held the list, so the list stands still until the card is dropped, or for 20
    /// seconds at most.
    private func endHold() {
        guard drag.held != nil else { return hold.end(at: .now) }
        drop = Task {
            let limit = ContinuousClock.now + .seconds(20)
            while drag.held != nil, .now < limit {
                do { try await Task.sleep(for: .milliseconds(100)) } catch { return }
            }
            hold.end(at: .now)
        }
    }

    private func showChoice(_ master: PanelTaskmaster?, in buckets: PanelBuckets?) {
        guard !still, let master, master.on, let choice = master.choice else {
            choosing = nil
            return
        }
        let current = buckets?.card(holding: choice.session)
        guard choice.typed else {
            choosing = current
            return
        }
        // The frame confirming the key may already have cleared the question.
        let candidates = [current, choosing]
        choosing = nil
        guard let card = candidates.compactMap({ $0 }).first(where: { $0.shows(choice) }) else { return }
        var picks = pulse?.picks ?? [:]
        picks[choice.session] = choice
        pulse = TaskmasterPulse(taskmaster: master, card: card, picks: picks)
    }

    /// The ring and the touch can finish in either order. Only the ring drives the animation clock.
    private func settlePick(at now: ContinuousClock.Instant) {
        guard let pick = pulse else { return }
        if !hold.keepsPick(until: pick.end, at: now) {
            pulse = nil
        } else if now >= pick.end {
            pulse?.ringing = false
        }
    }

    private func split(now: Double) -> some View {
        let context = PanelContext(ink: PanelInk(palette: palette),
                                   settings: panel.frame?.cardSettings ?? .panelDefaults, now: now)
        return NavigationSplitView(preferredCompactColumn: $column) {
            let live = ListDraw(shown: panel.shown, cannotReachMac: panel.cannotReachMac, now: now)
            // A lock or a rejected pairing discards the old frame even during a touch.
            let held = hold.display(live, at: .now)
            let list = panel.frame == nil && held.shown.frame != nil ? live : held
            let frame = list.shown.frame
            // The touch fixes the cards in place. The live choice paints only the matching question.
            let master = live.shown.frame?.taskmaster
            let active = still || panel.frame == nil ? nil : pulse
            let taskmaster = master?.choice != nil || master?.deciding != nil ? master : active?.taskmaster ?? master
            let answering = active == nil ? nil : list.answering ?? active?.card
            let buckets = frame.map { PanelBuckets($0, now: list.now, text: findText, chip: findChip, holding: answering) }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: px(6)) {
                    PanelStatus(shown: list.shown, cannotReachMac: list.cannotReachMac, retry: panel.retry,
                                onScanAgain: onScanAgain, ink: context.ink, showsPairing: true)
                        .padding(.horizontal, px(8))
                        .padding(.top, buckets == nil ? px(8) : px(2))
                    if let frame, let buckets {
                        let listContext = PanelContext(ink: context.ink, settings: frame.cardSettings ?? .panelDefaults,
                                                       now: list.now)
                        PanelListRows(frame: frame, buckets: buckets, context: listContext,
                                      drag: drag, selection: selection, tray: tray, actions: capturing ? nil : actions,
                                      pick: pick, open: open,
                                      answerByVoice: takesVoice(buckets, of: frame, now: list.now) ? { talking = true } : nil)
                            .padding(.horizontal, px(8))
                    }
                }
                .environment(\.panelTaskmaster, taskmaster)
                .environment(\.taskmasterPulse, active)
                .taskmasterFigure(taskmaster, on: buckets?.taskmasterSeat(taskmaster), ink: context.ink)
                .padding(.bottom, px(16))
                .coordinateSpace(name: "panelListContent")
                .background {
                    PanelListTouches { down in
                        drop?.cancel()
                        if down {
                            var draw = list
                            draw.answering = answering
                            hold.begin(displaying: draw, at: .now)
                        } else { endHold() }
                    }
                }
            }
            .modifier(PanelNewQuestions(frame: frame, buckets: buckets))
            .onChange(of: master?.choice, initial: true) { showChoice(master, in: buckets) }
            .task(id: active?.start) {
                guard let active else { return }
                do { try await Task.sleep(until: active.end, clock: .continuous) }
                catch { return }
                settlePick(at: .now)
            }
            .onChange(of: still) { _, reduced in
                if reduced {
                    pulse = nil
                    choosing = nil
                }
            }
            .onChange(of: panel.frame == nil) { _, cleared in
                if cleared {
                    hold = PanelListHold()
                    pulse = nil
                    choosing = nil
                }
            }
            .task(id: hold.release) {
                guard let release = hold.release else { return }
                do { try await Task.sleep(until: release, clock: .continuous) } catch { return }
                let now = ContinuousClock.now
                hold.expire(at: now)
                settlePick(at: now)
            }
            .background(context.ink.bg)
            // How many rows the frame read, for the UI tests: an identifier, which VoiceOver never reads out.
            .accessibilityIdentifier("panel.list.rows.\(frame.map { $0.groups.reduce(0) { $0 + $1.rows.count } } ?? 0)")
            .navigationTitle("Sessions")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if let buckets { summaryItem(buckets.summary, context.ink) }
            }
            .modifier(FootBar {
                PanelFindBar(text: $findText, chip: $findChip, counts: buckets?.counts ?? [:], taskmaster: master,
                             ink: context.ink, settings: { settingsOpen = .settings },
                             openTaskmaster: { settingsOpen = .taskmaster })
            })
        } detail: {
            NavigationStack { detail(context) }
        }
        .navigationSplitViewStyle(.balanced)
        // A sheet shows the toasts over itself; the panel beneath keeps none, so each toast is on screen once.
        .overlay(alignment: .bottom) {
            if !compactTray.wrappedValue && settingsOpen == nil { PanelToasts(actions: actions, ink: context.ink) }
        }
        .sheet(isPresented: compactTray) { if let tray { traySheet(tray.id, context) } }
        .sheet(item: $settingsOpen) { settingsSheet($0, context) }
        .modifier(VoiceCover(isPresented: $talking, mark: { mark(of: $0) }, onUnderstood: onUnderstood))
        // Past the sheets, which take their environment from where they hang.
        .environment(\.panelScale, textScale)
    }

    /// The conversation takes every session that waits, so its button goes while a search or a filter hides one of them.
    private func takesVoice(_ buckets: PanelBuckets, of frame: PanelFrame, now: Double) -> Bool {
        guard #available(iOS 26.4, *), voice.isOn else { return false }
        return !buckets.filtering || buckets.waiting == PanelBuckets(frame, now: now).waiting
    }

    /// The mark of the agent in session `name`. GET /waiting names no agent, and two sessions can share a name.
    private func mark(of name: String) -> PanelProviderMark? {
        let marks = panel.frame?.groups.flatMap(\.rows).filter { $0.label == name }.map(PanelProviderMark.of) ?? []
        guard let first = marks.first, marks.allSatisfy({ $0 == first }) else { return nil }
        return first
    }

    /// The slim top bar's one line: how many sessions the list holds and how many need you, in place of a title. From
    /// iOS 26 the bar would draw it in a shared glass capsule, so it goes without one.
    @ToolbarContentBuilder private func summaryItem(_ summary: String, _ ink: PanelInk) -> some ToolbarContent {
        if #available(iOS 26, *) {
            ToolbarItem(placement: .principal) { summaryText(summary, ink) }
                .sharedBackgroundVisibility(.hidden)
        } else {
            ToolbarItem(placement: .principal) { summaryText(summary, ink) }
        }
    }

    private func summaryText(_ summary: String, _ ink: PanelInk) -> some View {
        Text(summary).font(.subheadline.weight(.medium)).foregroundStyle(ink.dim)
            .accessibilityAddTraits(.isHeader)
    }

    /// The tray is a sheet on iPhone; on iPad it is the detail pane's.
    private var compactTray: Binding<Bool> {
        Binding(get: { sizeClass != .regular && tray != nil }, set: { if !$0 && sizeClass != .regular { tray = nil } })
    }

    private func traySheet(_ id: String, _ context: PanelContext) -> some View {
        trayMenu(id, context, inSheet: true)
            .overlay(alignment: .bottom) { PanelToasts(actions: actions, ink: context.ink) }
            .presentationDragIndicator(.visible)
            .glassSheet()
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("tray")
    }

    /// Closes card `id`'s sheet once the check on its answer has shown: its 200 ms fade in, then 300 ms of it, unless
    /// the sheet is another card's by then.
    private func closeAfterAnswer(_ id: String) {
        Task {
            try? await Task.sleep(for: .milliseconds(500))
            if tray?.id == id { tray = nil }
        }
    }

    /// The session menu of the card `id`: its tray, or why there is none. In the sheet, an answer that ends the
    /// card's question closes it; in the iPad's column the menu stays.
    @ViewBuilder private func trayMenu(_ id: String, _ context: PanelContext, inSheet: Bool) -> some View {
        let buckets = panel.frame.map { PanelBuckets($0, now: context.now) }
        TrayPresentation(context: context) { terminal in
            if let shown = buckets?.tray(id) {
                let card = shown.rows
                let visible = panel.frame.map { PanelBuckets($0, now: context.now, text: findText, chip: findChip) }
                PanelTray(card: card, context: context, actions: actions, capturing: capturing,
                          teammateOf: shown.teammateOf, isAgent: isAgent(id), taskmasterOn: panel.frame?.taskmaster?.on == true, links: links(card),
                          neighbors: visible?.neighbors(of: id) ?? (nil, nil), onMove: open,
                          onClose: { tray = nil }, onQuestionEnded: inSheet ? { closeAfterAnswer(id) } : nil,
                          terminal: terminal)
            } else if let row = buckets?.unreadable.first(where: { $0.sessionID == id }) {
                ContentUnavailableView {
                    Label("Can't Read This Session", systemImage: "exclamationmark.triangle")
                } description: {
                    Text("The Mac lists this session but the phone can't read it. \(row.refusal.notice)")
                }
                .accessibilityIdentifier("panel.unreadableDetail")
            } else {
                ContentUnavailableView("Session Ended", systemImage: "rectangle.portrait.slash",
                                       description: Text("The Mac no longer lists this session."))
            }
        }
        .id(id)
    }

    private func settingsSheet(_ start: PanelSettingsSheet.Start, _ context: PanelContext) -> some View {
        PanelSettingsSheet(start: start, actions: actions, notices: notices, voice: voice, frame: panel.frame,
                           preview: panel.frame.flatMap { PanelBuckets($0, now: context.now).previewCard },
                           context: context, captured: capturedSettings, capturedWeek: capturedWeek,
                           capturedVoice: capturedVoice) {
            settingsOpen = nil
        }
        .overlay(alignment: .bottom) { PanelToasts(actions: actions, ink: context.ink) }
    }

    private func links(_ card: PanelCardRows) -> PanelCardLinks {
        panel.frame.map { PanelCardLinks.of(card.lead, in: $0) } ?? PanelCardLinks()
    }

    /// Whether the session is in the frame's AGENTS group, where page.html offers the agent commands.
    private func isAgent(_ id: String) -> Bool {
        panel.frame?.groups.first { group in group.rows.contains { $0.sessionID == id } }?.name == "AGENTS"
    }

    /// Limits in the detail column, in place of an open session's menu.
    private func pick(_ value: PanelPick) {
        tray = nil
        selection = value
        column = .detail
    }

    /// A card's tap: its tray, a sheet over the list on iPhone and the detail column on iPad, in place of Limits.
    private func open(_ id: String) {
        if sizeClass == .regular { selection = nil }
        tray = PanelTrayPick(id: id)
    }

    @ViewBuilder private func detail(_ context: PanelContext) -> some View {
        if sizeClass == .regular, let tray {
            trayMenu(tray.id, context, inSheet: false).background(context.ink.bg)
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("tray")
        } else {
            limitsDetail(context)
        }
    }

    @ViewBuilder private func limitsDetail(_ context: PanelContext) -> some View {
        switch selection {
        case .limits?:
            if let frame = panel.frame {
                PanelLimitsPage(frame: frame, ink: context.ink, now: context.now, actions: actions) {
                    detailStatus(context.ink)
                }
            } else {
                unavailable(ContentUnavailableView("No Limits Yet", systemImage: "gauge.with.dots.needle.33percent"),
                            context.ink)
            }
        case nil:
            unavailable(ContentUnavailableView("No Session Selected", systemImage: "sidebar.left"), context.ink)
        }
    }

    /// The list's status on a detail screen too: on iPhone the list is gone once a detail is pushed. Paired stays
    /// on the list alone, so its identifier names one element.
    private func detailStatus(_ ink: PanelInk) -> PanelStatus {
        PanelStatus(shown: panel.shown, cannotReachMac: panel.cannotReachMac, retry: panel.retry,
                    onScanAgain: onScanAgain, ink: ink, showsPairing: false)
    }

    private func unavailable(_ view: some View, _ ink: PanelInk) -> some View {
        view
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(ink.bg)
            .safeAreaInset(edge: .top) {
                VStack(alignment: .leading, spacing: px(6)) { detailStatus(ink) }.padding(.horizontal, px(8))
            }
    }
}

/// Whether the pairing is proven, whether the frame is current, whether the Mac answers at all, and why a frame was
/// refused: on the list, and on every screen pushed over it.
struct PanelStatus: View {
    let shown: PanelShown
    let cannotReachMac: Bool
    let retry: () -> Void
    let onScanAgain: () -> Void
    let ink: PanelInk
    let showsPairing: Bool

    private var showsLine: Bool { showsPairing || shown.stale }

    var body: some View {
        if showsLine {
            HStack(spacing: px(6)) {
                if showsPairing, shown.proven {
                    Text("Paired")
                        .panelFont(10, .semibold)
                        .foregroundStyle(ink.dim)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("pairing.outcome.paired")
                } else if showsPairing, !shown.card.shown(cannotReachMac: cannotReachMac) {
                    ProgressView().controlSize(.small)
                    Text("Checking pairing…").panelFont(10).foregroundStyle(ink.dim)
                }
                Spacer(minLength: 0)
                if shown.stale {
                    Label("STALE", systemImage: "clock.badge.exclamationmark")
                        .panelFont(10, .semibold)
                        .foregroundStyle(ink.dim)
                        .accessibilityIdentifier("panel.stale")
                }
            }
            .padding(.horizontal, px(4))
        }
        if shown.card.shown(cannotReachMac: cannotReachMac) {
            // No reading drops the pairing: Retry looks again now, and only Scan again removes it.
            VStack(alignment: .leading, spacing: 8) {
                Text(shown.card.notAccepted?.message ?? "Can't reach your Mac")
                    .font(.headline)
                    .foregroundStyle(ink.fg)
                    .accessibilityIdentifier(shown.card.notAccepted == nil ? "panel.unreachable" : "panel.notAccepted")
                HStack(spacing: 8) {
                    Button(action: retry) {
                        Text("Retry").frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("panel.retry")
                    Button(action: onScanAgain) {
                        Text("Scan again").frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.borderedProminent)
                    .accessibilityIdentifier("panel.scanAgain")
                }
            }
            .padding(px(10))
            .background(ink.card, in: .rect(cornerRadius: px(8)))
            .modifier(PanelEdge(kind: .plain, ink: ink))
        }
        ForEach([shown.ageClock.refusal, shown.notice, shown.addressesNotice].compactMap { $0 }, id: \.self) { notice in
            Text(notice).font(.footnote).foregroundStyle(ink.dim).padding(.horizontal, px(4))
        }
    }
}

extension PanelUnreadableSection {
    /// What the section is to someone reading the list.
    var title: String {
        switch name {
        case "accounts": "Claude limits"
        case "codex": "Codex limits"
        case "card_settings": "Card settings"
        case "terminal_background": "Terminal colour"
        case "taskmaster": "Taskmaster"
        case "closed_windows": "Closed windows"
        case "disk": "Low disk"
        case "hosts": "Machines"
        case "links": "Hand-offs"
        default: name
        }
    }
}

/// A row or a section the app could not read, in place of what it would show: its name when that much was readable,
/// and which field was wrong, so one bad value is named rather than freezing the list.
private struct PanelUnreadableCard: View {
    let title: String
    let refusal: PanelEventRefusal
    let ink: PanelInk

    var body: some View {
        VStack(alignment: .leading, spacing: px(4)) {
            Text(title)
                .panelFont(14, .medium)
                .foregroundStyle(ink.dim)
            Text(refusal.notice)
                .panelFont(10, mono: true)
                .foregroundStyle(ink.dim)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, px(10))
        .padding(.vertical, px(8))
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: px(8)))
        .modifier(PanelEdge(kind: .plain, ink: ink))
        .accessibilityElement(children: .combine)
    }
}

/// The sidebar's first card: the account sessions run on, at its tightest window. It opens Limits.
private struct PanelLimitCard: View {
    let headline: PanelLimitHeadline
    let ink: PanelInk
    let now: Double
    var selected = false

    var body: some View {
        VStack(alignment: .leading, spacing: px(2)) {
            AccountLine(name: headline.name, codex: headline.codex, active: headline.active, ink: ink)
            // A failed or refused reading says so here as on Limits, so old figures never pass for live ones.
            if let status = headline.status {
                Text(status).panelFont(10, mono: true).foregroundStyle(ink.dim)
            }
            if let window = headline.window { MeterRow(window: window, now: now, ink: ink) }
        }
        .padding(.horizontal, px(10))
        .padding(.vertical, px(8))
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: px(8)))
        .modifier(PanelEdge(kind: .plain, ink: ink))
        .overlay {
            if selected {
                RoundedRectangle(cornerRadius: px(8)).strokeBorder(ink.hot, lineWidth: px(1))
                RoundedRectangle(cornerRadius: px(11)).stroke(ink.hot.opacity(0.22), lineWidth: px(3)).padding(px(-1.5))
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel(headline.spoken(now: now))
    }
}

/// A section's head, or a card under it. The list loops over these once, sections and all: with a loop of cards inside a
/// loop of sections, SwiftUI moves a card on screen to its next section and goes on drawing what the card said in the last.
enum PanelListLine: Identifiable {
    case head(word: String, count: Int)
    /// `places` holds the cards that may change places with it.
    case card(PanelCardRows, places: Set<String>)

    enum ID: Hashable {
        case head(String), card(String)
    }

    var id: ID {
        switch self {
        case let .head(word, _): .head(word)
        case let .card(card, _): .card(card.id)
        }
    }
}

/// The live list and the inaccessible lock backdrop draw the same cards.
struct PanelListRows: View {
    let frame: PanelFrame
    let buckets: PanelBuckets
    let context: PanelContext
    let drag: PanelCardDrag
    var selection: PanelPick?
    var tray: PanelTrayPick?
    var actions: PanelActions?
    var pick: (PanelPick) -> Void = { _ in }
    var open: ((String) -> Void)?
    /// Opens the spoken conversation; nil takes its button away.
    var answerByVoice: (() -> Void)?
    @State private var positions = PanelListPositions()
    @Environment(\.panelTaskmaster) private var taskmaster
    @Environment(\.horizontalSizeClass) private var sizeClass

    var body: some View {
        if let headline = PanelLimits.headline(frame, now: context.now) {
            Button { pick(.limits) } label: {
                PanelLimitCard(headline: headline, ink: context.ink, now: context.now,
                               selected: sizeClass == .regular && selection == .limits)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("panel.limits")
        }
        ForEach(frame.warnings) { warning in
            PanelWarningLine(warning: warning, frame: frame, context: context, openLimits: { pick(.limits) }, open: open)
        }
        if let closed = frame.closedWindows {
            settling(PanelClosedWindowsCard(closed: closed, ink: context.ink, actions: actions), as: closed.offer.text)
                .id(closed.offer)
        }
        if !buckets.unreadable.isEmpty || !frame.unreadableSections.isEmpty {
            BucketHead(word: "Can't read", count: buckets.unreadable.count + frame.unreadableSections.count,
                       ink: context.ink)
                .padding(.top, px(4))
                .padding(.bottom, px(-1))
            ForEach(Array(frame.unreadableSections.enumerated()), id: \.offset) { _, section in
                PanelUnreadableCard(title: section.title, refusal: section.refusal, ink: context.ink)
                    .accessibilityIdentifier("panel.unreadableSection")
            }
            ForEach(Array(buckets.unreadable.enumerated()), id: \.offset) { _, row in
                PanelUnreadableCard(title: row.label ?? row.sessionID ?? "A session", refusal: row.refusal,
                                    ink: context.ink)
                    .accessibilityIdentifier("panel.unreadable")
            }
        }
        if buckets.isEmpty && buckets.filtering {
            Text("No session matches.")
                .foregroundStyle(context.ink.dim)
                .frame(maxWidth: .infinity)
                .padding(.vertical, px(26))
        } else if buckets.isEmpty && buckets.unreadable.isEmpty {
            Text("No sessions").foregroundStyle(context.ink.dim).padding(.horizontal, px(4))
        }
        let seat = buckets.taskmasterSeat(taskmaster)
        ForEach(lines) { line in
            switch line {
            case let .head(word, count):
                let head = BucketHead(word: word, count: count, ink: context.ink)
                if word == "Needs you", let answerByVoice {
                    let button = VoiceButton(ink: context.ink, action: answerByVoice)
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: px(7)) { head; button }
                        VStack(alignment: .leading, spacing: px(9)) { head; button }
                    }
                    .padding(.top, px(1))
                    .padding(.bottom, px(-1))
                } else {
                    head
                        .padding(.top, px(4))
                        .padding(.bottom, px(-1))
                }
            case let .card(card, places):
                settling(PanelCard(rows: card, context: context, selected: sizeClass == .regular && tray?.id == card.id,
                                   actions: actions, open: open.map { show in { show(card.id) } }, openMate: open)
                    .modifier(PanelCardMoves(card: card.id, section: places, drag: drag, ink: context.ink) { moved, target in
                        actions?.reorder(moved, to: target)
                    })
                    .taskmasterSeat(card.id == seat), as: card.id)
            }
        }
        // Lazy rows can leave the viewport without leaving the list.
        .onChange(of: Set(buckets.sections.flatMap { $0.cards.map(\.id) } + [frame.closedWindows?.offer.text].compactMap { $0 })) { _, cards in
            positions.keepOnly(cards)
        }
    }

    private var lines: [PanelListLine] {
        let movable = actions == nil ? [] : PanelHandOrder.movable(in: frame)
        return buckets.sections.flatMap { section -> [PanelListLine] in
            // Those that wait on you stand by how long they have waited.
            let places = section.word == "Needs you" ? [] : movable.intersection(section.cards.map(\.id))
            return [.head(word: section.word, count: section.cards.count)] + section.cards.map { .card($0, places: places) }
        }
    }

    /// A card whose buttons take a tap only once it has stood still for a moment, so a list that moves under a thumb
    /// presses nothing.
    private func settling(_ card: some View, as id: String) -> some View {
        card
            .onGeometryChange(for: CGFloat.self) { geometry in
                geometry.frame(in: .named("panelListContent")).minY
            } action: { top in
                positions.record(id, top: Double(top), at: .now)
            }
            .environment(\.panelCardSettled, { positions.settled(id, at: .now) })
    }
}
