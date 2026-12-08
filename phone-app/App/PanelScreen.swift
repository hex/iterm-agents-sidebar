// ABOUTME: Shows the Mac's live sessions as the panel's own cards, sorted by what they need from you, with the
// ABOUTME: selected session's card and details beside them on iPad (pushed on iPhone), and the accounts' limits.
import PhonePairing
import SwiftUI

enum PanelPick: Hashable {
    case limits
    case session(String)
}

/// The card whose tray is open.
struct PanelTrayPick: Identifiable, Hashable {
    let id: String
}

struct PanelScreen: View {
    let panel: PanelSession
    let onScanAgain: () -> Void
    /// Epoch seconds to measure ages against; nil follows the clock.
    var fixedNow: Double?
    @State private var selection: PanelPick?
    @State private var column: NavigationSplitViewColumn
    @State private var actions: PanelActions
    /// The card whose tray is open, by session id: a sheet on iPhone.
    @State private var tray: PanelTrayPick?
    @State private var settingsShown: Bool
    private let capturedSettings: PanelSettings?
    @Environment(\.colorScheme) private var scheme
    @Environment(\.horizontalSizeClass) private var sizeClass
    /// The iOS text size as a factor of the default's body: the panel's type and its line boxes grow by it.
    @ScaledMetric(relativeTo: .body) private var textScale: CGFloat = 1

    init(panel: PanelSession, onScanAgain: @escaping () -> Void, fixedNow: Double? = nil, initialPick: PanelPick? = nil,
         initialTray: String? = nil, capturedSettings: PanelSettings? = nil, actions: PanelActions? = nil) {
        self.panel = panel
        self.onScanAgain = onScanAgain
        self.fixedNow = fixedNow
        self.capturedSettings = capturedSettings
        _selection = State(initialValue: initialPick)
        _column = State(initialValue: initialPick == nil ? .sidebar : .detail)
        _actions = State(initialValue: actions ?? PanelActions(panel: panel))
        _tray = State(initialValue: initialTray.map { PanelTrayPick(id: $0) })
        _settingsShown = State(initialValue: capturedSettings != nil)
    }

    private var palette: PanelPalette {
        PanelPalette.of(terminalBackground: panel.frame?.terminalBackground, systemDark: scheme == .dark)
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
        // Following a terminal, the panel takes the theme its colour wants, as page.html does.
        .preferredColorScheme(panel.frame?.terminalBackground == nil ? nil : palette.theme == .dark ? .dark : .light)
    }

    private func split(now: Double) -> some View {
        let context = PanelContext(ink: PanelInk(palette: palette),
                                   settings: panel.frame?.cardSettings ?? .panelDefaults, now: now)
        return NavigationSplitView(preferredCompactColumn: $column) {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: px(6)) {
                    PanelStatus(panel: panel, onScanAgain: onScanAgain, ink: context.ink, showsPairing: true)
                    if let frame = panel.frame { list(frame, context) }
                }
                .padding(.horizontal, px(8))
                .padding(.top, px(8))
                .padding(.bottom, px(16))
            }
            .background(context.ink.bg)
            // How many rows the frame read, for the UI tests: an identifier, which VoiceOver never reads out.
            .accessibilityIdentifier("panel.list.rows.\(panel.frame.map { $0.groups.reduce(0) { $0 + $1.rows.count } } ?? 0)")
            .navigationTitle("Sessions")
            .toolbar { settingsItem(context.ink) }
        } detail: {
            NavigationStack { detail(context) }
        }
        .navigationSplitViewStyle(.balanced)
        .environment(\.panelScale, textScale)
        // A sheet shows the toasts over itself; the panel beneath keeps none, so each toast is on screen once.
        .overlay(alignment: .bottom) {
            if compactTray.wrappedValue == nil && !settingsShown { PanelToasts(actions: actions, ink: context.ink) }
        }
        .sheet(item: compactTray) { pick in traySheet(pick.id, context) }
        .sheet(isPresented: $settingsShown) { settingsSheet(context) }
    }

    /// The tray is a sheet on iPhone; on iPad it is the detail pane's.
    private var compactTray: Binding<PanelTrayPick?> {
        Binding(get: { sizeClass == .regular ? nil : tray }, set: { tray = $0 })
    }

    /// The gear that opens Settings. From iOS 26 the bar's shared capsule draws an item 36 pt tall, so the gear goes
    /// without it and keeps a 44 pt circle of its own.
    @ToolbarContentBuilder private func settingsItem(_ ink: PanelInk) -> some ToolbarContent {
        if #available(iOS 26, *) {
            ToolbarItem(placement: .topBarTrailing) {
                settingsButton(ink).glassEffect(.regular.interactive(), in: .circle)
            }
            .sharedBackgroundVisibility(.hidden)
        } else {
            ToolbarItem(placement: .topBarTrailing) { settingsButton(ink) }
        }
    }

    private func settingsButton(_ ink: PanelInk) -> some View {
        Button { settingsShown = true } label: {
            Image(systemName: "gearshape").font(.body.weight(.medium)).foregroundStyle(ink.fg)
                .frame(width: 44, height: 44)
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Settings")
        .accessibilityIdentifier("panel.settings")
    }

    @ViewBuilder private func traySheet(_ id: String, _ context: PanelContext) -> some View {
        let card = panel.frame.flatMap { PanelBuckets($0, now: context.now).card(id) }
        Group {
            if let card {
                ScrollView {
                    PanelTray(card: card, context: context, actions: actions, isAgent: isAgent(id),
                              links: links(card), onDetails: {
                        tray = nil
                        pick(.session(id))
                    })
                    .padding(.horizontal, 16)
                    .padding(.top, 20)
                    .padding(.bottom, 96)
                }
            } else {
                ContentUnavailableView("Session Ended", systemImage: "rectangle.portrait.slash",
                                       description: Text("The Mac no longer lists this session."))
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(context.ink.bg)
        .overlay(alignment: .bottom) { PanelToasts(actions: actions, ink: context.ink) }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
        .presentationBackground(context.ink.bg)
        .accessibilityIdentifier("tray")
    }

    @ViewBuilder private func settingsSheet(_ context: PanelContext) -> some View {
        let preview = panel.frame.flatMap { PanelBuckets($0, now: context.now).sections.first?.cards.first }
        Group {
            #if targetEnvironment(simulator)
            if let capturedSettings {
                PanelSettingsSheet(actions: actions, frame: panel.frame, preview: preview, context: context,
                                   captured: capturedSettings)
            } else {
                PanelSettingsSheet(actions: actions, frame: panel.frame, preview: preview, context: context) {
                    settingsShown = false
                }
            }
            #else
            PanelSettingsSheet(actions: actions, frame: panel.frame, preview: preview, context: context) {
                settingsShown = false
            }
            #endif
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

    @ViewBuilder private func list(_ frame: PanelFrame, _ context: PanelContext) -> some View {
        if let headline = PanelLimits.headline(frame, now: context.now) {
            Button { pick(.limits) } label: {
                PanelLimitCard(headline: headline, ink: context.ink, now: context.now,
                               selected: sizeClass == .regular && selection == .limits)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("panel.limits")
        }
        let buckets = PanelBuckets(frame, now: context.now)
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
        if buckets.isEmpty && buckets.unreadable.isEmpty {
            Text("No sessions").foregroundStyle(context.ink.dim).padding(.horizontal, px(4))
        }
        ForEach(buckets.sections, id: \.word) { section in
            BucketHead(word: section.word, count: section.cards.count, ink: context.ink)
                .padding(.top, px(4))
                .padding(.bottom, px(-1))
            ForEach(section.cards) { card in
                Button { open(card.id) } label: {
                    PanelCard(rows: card, context: context,
                              selected: sizeClass == .regular && selection == .session(card.id))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("panel.sessionCard")
            }
        }
    }

    private func pick(_ value: PanelPick) {
        selection = value
        column = .detail
    }

    /// A card's tap: its tray, a sheet over the list on iPhone and the detail pane on iPad.
    private func open(_ id: String) {
        if sizeClass == .regular {
            pick(.session(id))
        } else {
            tray = PanelTrayPick(id: id)
        }
    }

    @ViewBuilder private func detail(_ context: PanelContext) -> some View {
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
        case let .session(id)?:
            let buckets = panel.frame.map { PanelBuckets($0, now: context.now) }
            if let card = buckets?.card(id) {
                // On iPad the card stays in the list beside the detail, so the detail draws the tray in its place.
                PanelDetail(card: card, context: context, showsCard: sizeClass != .regular) {
                    detailStatus(context.ink)
                } tray: {
                    // On iPhone the tray is the sheet a card's tap opens.
                    if sizeClass == .regular {
                        PanelTray(card: card, context: context, actions: actions, isAgent: isAgent(id),
                                  links: links(card), showsHead: false)
                            .padding(.top, 16)
                    }
                }
            } else if let row = buckets?.unreadable.first(where: { $0.sessionID == id }) {
                unavailable(ContentUnavailableView {
                    Label("Can't Read This Session", systemImage: "exclamationmark.triangle")
                } description: {
                    Text("The Mac lists this session but the phone can't read it. \(row.refusal.notice)")
                }
                .accessibilityIdentifier("panel.unreadableDetail"), context.ink)
            } else {
                unavailable(ContentUnavailableView("Session Ended", systemImage: "rectangle.portrait.slash",
                                                   description: Text("The Mac no longer lists this session.")),
                            context.ink)
            }
        case nil:
            unavailable(ContentUnavailableView("No Session Selected", systemImage: "sidebar.left"), context.ink)
        }
    }

    /// The list's status on a detail screen too: on iPhone the list is gone once a detail is pushed. Paired stays
    /// on the list alone, so its identifier names one element.
    private func detailStatus(_ ink: PanelInk) -> PanelStatus {
        PanelStatus(panel: panel, onScanAgain: onScanAgain, ink: ink, showsPairing: false)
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
    let panel: PanelSession
    let onScanAgain: () -> Void
    let ink: PanelInk
    let showsPairing: Bool

    private var showsLine: Bool { showsPairing || panel.stale }

    var body: some View {
        if showsLine {
            HStack(spacing: px(6)) {
                if showsPairing, panel.proven {
                    Text("Paired")
                        .panelFont(10, .semibold)
                        .foregroundStyle(ink.dim)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("pairing.outcome.paired")
                } else if showsPairing, !panel.card.shown(cannotReachMac: panel.cannotReachMac) {
                    ProgressView().controlSize(.small)
                    Text("Checking pairing…").panelFont(10).foregroundStyle(ink.dim)
                }
                Spacer(minLength: 0)
                if panel.stale {
                    Label("STALE", systemImage: "clock.badge.exclamationmark")
                        .panelFont(10, .semibold)
                        .foregroundStyle(ink.dim)
                        .accessibilityIdentifier("panel.stale")
                }
            }
            .padding(.horizontal, px(4))
        }
        if panel.card.shown(cannotReachMac: panel.cannotReachMac) {
            // No reading drops the pairing: Retry looks again now, and only Scan again removes it.
            VStack(alignment: .leading, spacing: 8) {
                Text(panel.card.notAccepted?.message ?? "Can't reach your Mac")
                    .font(.headline)
                    .foregroundStyle(ink.fg)
                    .accessibilityIdentifier(panel.card.notAccepted == nil ? "panel.unreachable" : "panel.notAccepted")
                HStack(spacing: 8) {
                    Button(action: panel.retry) {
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
        ForEach([panel.snapshotNotice, panel.notice, panel.addressesNotice].compactMap { $0 }, id: \.self) { notice in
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

/// The selected session: its card, then its details on the panel's colours.
private struct PanelDetail<Status: View, Tray: View>: View {
    let card: PanelCardRows
    let context: PanelContext
    let showsCard: Bool
    @ViewBuilder let status: Status
    @ViewBuilder let tray: Tray
    @Environment(\.dynamicTypeSize) private var typeSize

    private var details: [(label: String, value: String)] {
        let row = card.lead
        var rows: [(String, String)] = []
        if let branch = row.branch { rows.append(("Branch", branch)) }
        if let model = row.model { rows.append(("Model", model)) }
        if let used = row.context { rows.append(("Context", panelFigure(used) + "%")) }
        if let title = row.task?.title { rows.append(("Task", title)) }
        if let reported = row.task?.reportedAt {
            rows.append(("Last report", PanelWords.reportAge(since: reported, now: context.now) + " ago"))
        }
        return rows
    }

    // A ScrollView, not an inset-grouped List: the List clips every row to its own large corners, which cut the
    // card's ring. Details is drawn to the List's measures (20 pt margins and insets, 52 pt rows, 26 pt corners).
    var body: some View {
        let ink = context.ink
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: px(6)) { status }.padding(.bottom, px(6))
                if showsCard { PanelCard(rows: card, context: context) }
                tray
                if !details.isEmpty {
                    Text("Details")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(ink.dim)
                        .padding(.leading, 20)
                        .padding(.top, 30)
                        .padding(.bottom, 10)
                        .accessibilityAddTraits(.isHeader)
                    VStack(spacing: 0) {
                        ForEach(Array(details.enumerated()), id: \.offset) { index, row in
                            if index > 0 { Divider().overlay(ink.rule).padding(.horizontal, 20) }
                            Group {
                                if typeSize.isAccessibilitySize {
                                    // At an accessibility size a label beside its value breaks mid-word: the value
                                    // takes the full width under it.
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(row.label).foregroundStyle(ink.fg)
                                        Text(row.value).foregroundStyle(ink.dim)
                                            .fixedSize(horizontal: false, vertical: true)
                                    }
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .padding(.vertical, 12)
                                } else {
                                    HStack(spacing: 12) {
                                        Text(row.label).foregroundStyle(ink.fg)
                                        Spacer(minLength: 0)
                                        Text(row.value).foregroundStyle(ink.dim).panelLineLimit(1).truncationMode(.middle)
                                    }
                                }
                            }
                            .padding(.horizontal, 20)
                            .frame(minHeight: 52)
                            .accessibilityElement(children: .combine)
                        }
                    }
                    .background(ink.card, in: .rect(cornerRadius: 26))
                }
            }
            .padding(.horizontal, 20)
            .padding(.top, 8)
            .padding(.bottom, 20)
        }
        .background(ink.bg)
        .navigationTitle(card.lead.label)
        .navigationBarTitleDisplayMode(.large)
    }
}

/// Limits: where the account sessions run on stands, in a sentence on a card, then every account's windows.
private struct PanelLimitsPage<Status: View>: View {
    let frame: PanelFrame
    let ink: PanelInk
    let now: Double
    let actions: PanelActions
    @ViewBuilder let status: Status

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: px(16)) {
                VStack(alignment: .leading, spacing: px(6)) { status }
                if let sentence = PanelLimits.sentence(frame, now: now) {
                    words(sentence)
                        .padding(px(12))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(ink.card, in: .rect(cornerRadius: px(8)))
                        .modifier(PanelEdge(kind: .plain, ink: ink))
                }
                accounts
            }
            .frame(maxWidth: 600)
            .padding(.horizontal, 16)
            .padding(.top, 8)
            .frame(maxWidth: .infinity)
        }
        .background(ink.bg)
        .navigationTitle("Limits")
    }

    private func words(_ sentence: PanelLimitSentence) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(sentence.standing)
                .font(.system(.title3, design: .rounded).weight(.semibold))
                .foregroundStyle(ink.fg)
            if let status = sentence.status {
                Text(status).font(.subheadline).foregroundStyle(ink.warn)
            }
            if let room = sentence.room {
                Text(room)
                    .font(.subheadline)
                    .foregroundStyle(ink.dim)
            }
        }
    }

    private var accounts: some View {
        let list = frame.accounts ?? []
        return VStack(alignment: .leading, spacing: px(8)) {
            Text("Accounts")
                .panelFont(11, mono: true)
                .foregroundStyle(ink.dim)
                .accessibilityAddTraits(.isHeader)
            ForEach(frame.unreadableSections.filter { ["accounts", "codex"].contains($0.name) }, id: \.name) { section in
                Text("\(section.title): the phone can't read them. \(section.refusal.notice)")
                    .panelFont(10, mono: true)
                    .foregroundStyle(ink.dim)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(Array(list.enumerated()), id: \.offset) { index, account in
                block(index: index) {
                    AccountLine(name: account.name, codex: false, active: account.active, ink: ink).padding(.bottom, px(2))
                    if let status = account.status() {
                        Text(status).panelFont(10, mono: true).foregroundStyle(ink.dim).padding(.bottom, px(2))
                    }
                    ForEach(Array(account.windows.enumerated()), id: \.offset) { _, window in
                        MeterRow(window: window, now: now, ink: ink, active: account.active)
                    }
                    PanelAccountActions(account: account, anyActive: list.contains(where: \.active), actions: actions,
                                        ink: ink)
                }
            }
            if frame.accounts != nil {
                PanelAccountsFoot(loginToAdd: frame.loginToAdd, actions: actions)
            }
            if let codex = frame.codex, !codex.meters.isEmpty {
                block(index: list.count) {
                    AccountLine(name: "Codex", codex: true, active: false, ink: ink).padding(.bottom, px(2))
                    ForEach(Array(codex.windows.enumerated()), id: \.offset) { _, window in
                        MeterRow(window: window, now: now, ink: ink)
                    }
                    // A fallback allowance Codex draws on has its own window and reset: its row says so, so a
                    // reserve at 12% is never read as a plan window that has just reset (page.html).
                    if let note = codex.reserveNote, let reserve = codex.meters.last {
                        Text(note).panelFont(10, mono: true).foregroundStyle(ink.warn).padding(.top, px(4))
                        MeterRow(window: reserve, now: now, ink: ink, labelInk: ink.warn)
                    }
                }
            }
        }
    }

    /// One account's lines, under a dotted rule after the first.
    private func block(index: Int, @ViewBuilder _ content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 0) { content() }
            .padding(.top, index == 0 ? 0 : px(8))
            .overlay(alignment: .top) {
                if index > 0 {
                    DottedRule().stroke(ink.fg.opacity(0.14), style: StrokeStyle(lineWidth: px(1), dash: [px(1), px(2)]))
                        .frame(height: px(1))
                        .offset(y: px(-1))
                }
            }
    }

    private struct DottedRule: Shape {
        func path(in rect: CGRect) -> Path {
            var path = Path()
            path.move(to: CGPoint(x: rect.minX, y: rect.midY))
            path.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
            return path
        }
    }
}
