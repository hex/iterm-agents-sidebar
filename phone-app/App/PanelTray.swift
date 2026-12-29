// ABOUTME: A card's message, answers and reply composer, with session actions in the bar and More menu.
// ABOUTME: A sheet on iPhone, the iPad's detail. Ports keep their Open and hold-to-stop controls.
import PhonePairing
import SwiftUI

/// What the frame says of a card's links, as page.html's menuFor and its drag read them.
struct PanelCardLinks: Equatable {
    struct Card: Equatable, Identifiable {
        let id: String
        let label: String
    }

    /// The card it is partnered with.
    var partner: Card?
    /// A review may go to the partner: no task is open between the two and this card's turn has ended.
    var mayReview = false
    struct Target: Equatable, Identifiable {
        let id: PanelSessionID
        let label: String
    }

    /// The agent cards it can be linked to; none when this card cannot link.
    var targets: [Target] = []

    /// An agent card's links: its partner among the agents, and, unless the Mac says why it cannot link (linking off
    /// in Settings among the reasons), every other top-level agent card that can.
    static func of(_ row: PanelRow, in frame: PanelFrame) -> PanelCardLinks {
        let agents = frame.groups.first { $0.name == "AGENTS" }?.rows ?? []
        guard agents.contains(where: { $0.sessionID == row.sessionID }) else { return PanelCardLinks() }
        var links = PanelCardLinks()
        if let id = row.partner, let mate = agents.first(where: { $0.sessionID == id }) {
            links.partner = Card(id: id, label: mate.label)
            let pair = frame.pairs.first { $0.upper == row.sessionID || $0.lower == row.sessionID }
            links.mayReview = pair.map { !$0.taskOpen } == true && row.state != .working
        }
        if row.depth == 0, row.linkRefusal == nil, PanelSessionID(row.sessionID) != nil {
            links.targets = agents
                .filter { $0.depth == 0 && $0.sessionID != row.sessionID && $0.linkRefusal == nil }
                .compactMap { card in PanelSessionID(card.sessionID).map { Target(id: $0, label: card.label) } }
        }
        return links
    }
}

struct PanelTray: View {
    let card: PanelCardRows
    let context: PanelContext
    let actions: PanelActions
    let capturing: Bool
    /// The card this session is a teammate on, by name; nil for a card's own.
    let teammateOf: String?
    /// A shell has no conversation, so More offers Close alone.
    let isAgent: Bool
    let taskmasterOn: Bool
    let links: PanelCardLinks
    let neighbors: (previous: String?, next: String?)
    let onMove: (String) -> Void
    /// Closes the menu: the sheet on iPhone, the right column on iPad.
    let onClose: () -> Void
    /// Closes the sheet once the Mac took an answer that ends the question; nil in the iPad's column.
    let onQuestionEnded: (() -> Void)?
    /// The terminal presented above this tray, starting on the card's pane.
    @Binding var terminal: TerminalVisit?
    private let barPadding: CGFloat = 12
    @Environment(\.panelScale) private var scale
    @State private var contentHeight: CGFloat = 300
    @State private var composing = false
    @State private var confirming: PanelTileAction?
    /// Whether the list of cards a link can go to is open.
    @State private var linking = false
    /// Whether the list of the project's commands is open.
    @State private var listingCommands = false
    /// Whether the photo menu of Send photo is open.
    @State private var photoAsked = false
    @State private var cameraOpen = false

    private var ink: PanelInk { context.ink }
    private var row: PanelRow { card.lead }
    private var session: PanelSessionID? { PanelSessionID(row.sessionID) }
    /// Whether the card's own session asks.
    private var asking: Bool { row.state == .blocked && row.question != nil }
    private var commands: [PanelCommand] { row.menuCommands(context.settings.projectCommands) }

    var body: some View {
        let facts = PanelTrayFacts(row, now: context.now)
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    navigation
                    sender(facts.cells)
                    Divider()
                    if asking {
                        waiting
                        if let session { reply(session) }
                    } else if row.state == .blocked {
                        waiting
                    } else if let title = row.shownTask?.title {
                        Text(title).trayTitle().foregroundStyle(ink.fg)
                    }
                    if let elsewhere = row.answerElsewhere {
                        Text(verbatim: elsewhere).font(.subheadline).foregroundStyle(ink.warn)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if let report = facts.report { PanelReportBody(report: report, ink: ink) }
                    PanelWorkRows(row: row, context: context, actions: actions)
                    ForEach(card.taskmasterLines, id: \.row.sessionID) { line in
                        PanelTaskmasterAnswers(line: line, ink: ink, actions: actions)
                    }
                    if let reading = actions.contexts[row.sessionID] {
                        PanelContextBlock(reading: reading, now: context.now, ink: ink)
                    }
                    if let session, !card.ports.isEmpty { ports(session) }
                    if row.tmuxPane == nil {
                        Text("No terminal: this session does not run in a pane of this Mac's tmux.")
                            .font(.footnote).foregroundStyle(ink.dim)
                            .accessibilityIdentifier("tray.noTerminal")
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 16)
                .onGeometryChange(for: CGFloat.self) { ceil($0.size.height) } action: { contentHeight = $0 }
            }
            .scrollBounceBehavior(.basedOnSize)
            if let session { bar(session).padding(.horizontal, 16).padding(.vertical, barPadding) }
        }
        // The system caps a height detent at large. Only the message scrolls above the fixed bar.
        .presentationDetents([.height(contentHeight + (session == nil ? 0 : panelSheetTarget + 2 * barPadding))])
        .sheet(isPresented: $composing) {
            if let session {
                PanelReplyField(row: row, session: session, ink: ink, actions: actions)
                    .glassSheet()
                    .safeAreaInset(edge: .bottom) { PanelToasts(actions: actions, ink: ink) }
            }
        }
        .sheet(isPresented: $listingCommands) {
            if let session {
                PanelCommandList(commands: commands, row: row, session: session, ink: ink, actions: actions)
                    .safeAreaInset(edge: .bottom) { PanelToasts(actions: actions, ink: ink) }
            }
        }
        .confirmationDialog("\(confirming?.title ?? "") — \(row.label)",
                            isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } }),
                            titleVisibility: .visible, presenting: confirming) { tile in
            Button(tile.title, role: .destructive) { if let session { perform(tile, session) } }
            Button("Cancel", role: .cancel) {}
        } message: { tile in Text(tile.hint) }
        .confirmationDialog("Link \(row.label) to", isPresented: $linking, titleVisibility: .visible) {
            if let session {
                ForEach(links.targets) { target in
                    Button(target.label) {
                        actions.send(.link(from: session, to: target.id), subject: row.label,
                                     action: "Link to \(target.label)")
                    }
                }
            }
        } message: {
            Text("Two Claude Code sessions become partners; with Codex or omp, one hands the other its latest result.")
        }
        .modifier(PhotoPicking(asking: $photoAsked) { picked, size, words in
            guard let session else { return }
            actions.sendPhoto(picked, size: size, words: words, session: session, subject: row.label)
        })
        .fullScreenCover(isPresented: $cameraOpen) {
            CameraScreen(target: row, actions: actions)
        }
    }

    private var navigation: some View {
        HStack {
            closeButton
            Spacer()
            HStack(spacing: 0) {
                step(neighbors.previous, symbol: "chevron.up", label: "Previous session", id: "tray.previous")
                step(neighbors.next, symbol: "chevron.down", label: "Next session", id: "tray.next")
            }
            .buttonStyle(.plain)
            .glass(in: .capsule, interactive: false)
        }
    }

    private func step(_ target: String?, symbol: String, label: String, id: String) -> some View {
        Button { if let target { onMove(target) } } label: {
            Image(systemName: symbol).panelButtonGlyph().frame(width: panelSheetTarget, height: panelSheetTarget).contentShape(Rectangle())
        }
        .disabled(target == nil)
        .accessibilityLabel(label)
        .accessibilityIdentifier(id)
    }

    /// The provider, name, state and available facts. A question identifies its asker below the rule.
    private func sender(_ cells: [PanelTrayFact]) -> some View {
        HStack(spacing: 12) {
            if let mark = PanelProviderMark.of(row) {
                Mark(glyph: mark.glyph, size: 19, ink: ink.dim, spoken: mark.spoken)
                    // As large as its disc has room for.
                    .environment(\.panelScale, min(scale, 1.5))
                    .frame(width: 44, height: 44).background(ink.card, in: .circle)
            }
            VStack(alignment: .leading, spacing: 3) {
                HStack {
                    Text(row.label).font(.body.weight(.semibold)).foregroundStyle(ink.name)
                        .lineLimit(2).accessibilityAddTraits(.isHeader)
                    Spacer(minLength: 0)
                    if !asking, let face = card.face(now: context.now) { PanelPill(face: face, ink: ink) }
                }
                if !cells.isEmpty { PanelTrayFactsBlock(cells: cells, ink: ink) }
                if let failed = row.failedTurn {
                    Text(failed).font(.footnote).foregroundStyle(ink.failed)
                        .fixedSize(horizontal: false, vertical: true)
                }
                ForEach([teammateOf.map { "Teammate of \($0)" }, card.worktreeOf.map { "Worktree of \($0)" },
                         card.linkedWith.map { "Linked with \($0)" },
                         row.work.job.map { "Running \($0)" }, card.handOff, row.photoSend?.line].compactMap { $0 },
                        id: \.self) { line in
                    Text(verbatim: line).font(.footnote).foregroundStyle(ink.dim)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private var waiting: some View {
        HStack(spacing: 6) {
            Circle().fill(Color.panelOrange).frame(width: 7, height: 7)
            Text(CardFace(row, now: context.now)?.word ?? "Waiting")
            if let asker = PanelTrayFacts.asker(row) { Text("· \(asker)") }
        }
        .font(.subheadline).foregroundStyle(ink.dim)
        .accessibilityElement(children: .combine)
    }

    private var closeButton: some View {
        Button(action: onClose) {
            Image(systemName: "xmark").font(.body.weight(.semibold)).panelButtonGlyph().foregroundStyle(ink.fg)
                .frame(width: panelSheetTarget, height: panelSheetTarget)
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .glass(in: .circle)
        .accessibilityLabel("Close menu")
        .accessibilityIdentifier("tray.close")
    }

    // MARK: Reply

    @ViewBuilder private func reply(_ session: PanelSessionID) -> some View {
        let answer = PanelAnswering(row, sent: actions.marks[row.sessionID])
        if let asked = answer.asked {
            PanelAnswers(asked: asked, row: row, session: session, answer: answer, ink: ink,
                         actions: capturing ? nil : actions,
                         surface: .tray, onQuestionEnded: onQuestionEnded)
        }
    }

    // MARK: Tiles

    private func sectionHead(_ title: String) -> some View {
        Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(ink.dim)
            .padding(.leading, 4)
            .accessibilityAddTraits(.isHeader)
    }

    private func bar(_ session: PanelSessionID) -> some View {
        let all = PanelTileAction.offered(for: row, isAgent: isAgent, links: links)
        let quiet = all.filter { !$0.inBar && !$0.destructive }
        return HStack(spacing: 8) {
            HStack(spacing: 0) {
                ForEach(all.filter(\.inBar)) { tile in
                    Button { perform(tile, session) } label: {
                        Image(systemName: tile.symbol).panelButtonGlyph()
                            .frame(minWidth: panelSheetTarget, idealWidth: 52, maxWidth: 52)
                            .frame(height: panelSheetTarget).contentShape(Rectangle())
                    }
                    .accessibilityLabel(tile.title)
                    .accessibilityHint(tile.hint)
                    .accessibilityIdentifier("tray.tile")
                }
                Menu {
                    ForEach(quiet.filter { !$0.typesCommand }) { tile in
                        Button(tile.title, systemImage: tile.symbol) { perform(tile, session) }
                    }
                    if isAgent, row.offersLeaving(taskmasterOn: taskmasterOn) { leavesQuestions(session) }
                    ForEach(quiet.filter(\.typesCommand)) { tile in
                        Button(tile.title, systemImage: tile.symbol) { perform(tile, session) }
                    }
                    projectCommands(session)
                    Divider()
                    ForEach(all.filter(\.destructive)) { tile in
                        Button(tile.title == "Close" ? "Close session…" : "\(tile.title)…",
                               systemImage: tile.symbol, role: .destructive) { confirming = tile }
                    }
                } label: {
                    Image(systemName: "ellipsis").panelButtonGlyph()
                        .frame(width: panelSheetTarget, height: panelSheetTarget).contentShape(Rectangle())
                }
                .menuOrder(.fixed)
                .accessibilityLabel("More")
                .accessibilityIdentifier("tray.more")
            }
            .glass(in: .capsule, interactive: false)
            Spacer(minLength: 0)
            if isAgent {
                Button { composing = true } label: {
                    Image(systemName: "square.and.pencil").panelButtonGlyph()
                        .frame(width: panelSheetTarget, height: panelSheetTarget).contentShape(.circle)
                }
                .glass(in: .circle)
                .disabled(row.state == .blocked || row.state == .exited)
                .accessibilityLabel("Reply")
                .accessibilityIdentifier("tray.compose")
            }
        }
        .buttonStyle(.plain)
        .tint(ink.fg)
    }

    /// The project's own commands: each by its name while they are few, one item that opens them all past that, as
    /// page.html's menu has it.
    @ViewBuilder private func projectCommands(_ session: PanelSessionID) -> some View {
        if commands.count > 6 {
            Button("Commands (\(commands.count))…", systemImage: "list.bullet") { listingCommands = true }
        } else if !commands.isEmpty {
            Section(row.label) {
                ForEach(commands, id: \.name) { command in
                    Button { actions.type(command, into: session, subject: row.label) } label: {
                        Text(command.typed)
                        if let description = command.description { Text(description) }
                    }
                }
            }
        }
    }

    /// Keeps the taskmaster out of every session in the card's folder while it is ticked. The tick is the frame's, so it
    /// shows what the Mac keeps.
    private func leavesQuestions(_ session: PanelSessionID) -> some View {
        Toggle(isOn: Binding(get: { row.leftToOwner }, set: { left in
            actions.send(.leaveQuestions(of: session, left), subject: row.label, action: "Leave its questions to me",
                         accepted: { _ in
                PanelOutcome(kind: .accepted, text: left ? "questions in this folder wait for you"
                    : "the taskmaster may answer in this folder")
            })
        })) {
            Label {
                Text("Leave its questions to me")
            } icon: {
                Image(uiImage: PanelMark.taskmaster.menuIcon())
            }
        }
    }

    /// Each listener of the card and its teammates, by port: Open, and Stop held to confirm, as page.html's ports list
    /// offers them.
    private func ports(_ session: PanelSessionID) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            sectionHead("Ports")
            // By listener, so a Stop held while the list changes never lands on another.
            ForEach(card.ports, id: \.listener) { port in
                PanelPortRow(port: port, now: context.now, ink: ink) { perform($0, session) }
            }
        }
        .padding(.top, 8)
    }

    private func perform(_ tile: PanelTileAction, _ session: PanelSessionID) {
        let label = row.label
        switch tile.kind {
        case .focus:
            actions.send(.focus(session), subject: label, action: "Show")
        case .resume:
            actions.send(.resume(session), subject: label, action: tile.title)
        case .close:
            actions.send(.close(session), subject: label, action: tile.title, heldToConfirm: true)
        case let .command(command):
            // page.html's typed(): the command and Enter, as the agent's next input.
            guard let text = PanelPrompt(command + "\n") else { return }
            actions.send(.prompt(session, text: text), subject: label, action: command,
                         heldToConfirm: tile.destructive)
        case .review:
            actions.send(.review(pane: row.sessionID), subject: label, action: "Review")
        case .untie:
            actions.send(.untie(pane: row.sessionID), subject: label, action: "Untie")
        case .link:
            linking = true
        case .context:
            actions.readContext(session, subject: label)
        case .photo:
            photoAsked = true
        case .camera:
            cameraOpen = true
        case let .terminal(pane):
            terminal = TerminalVisit(on: pane, label: label, actions: actions)
        case let .openPort(listener):
            actions.send(.openPort(listener), subject: label, action: "Open :\(listener.port)")
        case let .stopPort(listener):
            actions.send(.stopPort(listener), subject: label, action: "Stop :\(listener.port)", heldToConfirm: true)
        case .switchAccount, .update:
            preconditionFailure("a card's tray offers no \(tile.kind)")
        }
    }
}

/// One action of a card, as page.html's menuFor names it, with the hint its menu item carries.
struct PanelTileAction: Identifiable, Equatable {
    enum Kind: Equatable {
        case focus, resume, close
        /// A slash command typed as the agent's next input.
        case command(String)
        /// Asks the card's partner to review its change, or ends the partnership.
        case review, untie
        /// Opens the list of cards it can be linked to.
        case link
        /// Reads what fills the card's context window.
        case context
        /// Opens the photo menu: a photo goes to the Mac, which puts it into the card's prompt.
        case photo
        case camera
        /// Opens a terminal on the card's tmux pane.
        case terminal(PanelPane)
        case openPort(PanelListener)
        case stopPort(PanelListener)
        /// Held tiles outside a card's tray: Limits' switch to an account by its id, and Settings' update.
        case switchAccount(String)
        case update
    }

    let kind: Kind
    let title: String
    let symbol: String
    /// What it does, as page.html's hint says it; a destructive tile says it again while held and to VoiceOver.
    let hint: String
    var destructive = false
    var id: String { title }

    /// A listener's Open, which opens its page in the Mac's browser.
    static func open(_ port: PanelPort) -> PanelTileAction {
        PanelTileAction(kind: .openPort(port.listener), title: "Open :\(port.listener.port)", symbol: "safari",
                        hint: "open localhost:\(port.listener.port) in the Mac's browser")
    }

    /// A listener's Stop, which sends its process SIGTERM.
    static func stop(_ port: PanelPort) -> PanelTileAction {
        PanelTileAction(kind: .stopPort(port.listener), title: "Stop :\(port.listener.port)", symbol: "stop.circle",
                        hint: "stop \(port.program ?? "the process") listening on \(port.listener.port)",
                        destructive: true)
    }

    var inBar: Bool {
        switch kind {
        case .focus: !showInMenu
        case .resume, .terminal, .camera, .photo: true
        default: false
        }
    }

    /// A slash command, which More lists after the card's other actions.
    var typesCommand: Bool {
        if case .command = kind { true } else { false }
    }

    /// When Resume occupies the first spot, Show remains available in More.
    private(set) var showInMenu = false

    /// Every action `row` offers, the destructive ones last: Show on the Mac, the review and untie a partnered card has,
    /// Link to… where the card can link, Context for a
    /// Claude Code session, Send photo where the Mac would type its path (PanelRow.takesPhoto), Resume for an exited agent the Mac can resume, the housekeeping commands its agent has, then Close. A shell
    /// gets Show on the Mac and Close, plus Open terminal when it runs in this Mac's tmux.
    static func offered(for row: PanelRow, isAgent: Bool, links: PanelCardLinks) -> [PanelTileAction] {
        var tiles = [PanelTileAction(kind: .focus, title: "Show on the Mac", symbol: "desktopcomputer",
                                     hint: "bring its pane forward in iTerm2")]
        if let pane = row.tmuxPane {
            tiles.append(PanelTileAction(kind: .terminal(pane), title: "Open terminal", symbol: "terminal",
                                         hint: "type into its tmux pane from this phone"))
        }
        let close = PanelTileAction(kind: .close, title: "Close", symbol: "xmark.square", hint: "close this pane",
                                    destructive: true)
        guard isAgent else { return tiles + [close] }
        if let partner = links.partner {
            // page.html's quotedLabel: a card's name in curly quotes.
            if links.mayReview {
                tiles.append(PanelTileAction(kind: .review, title: "Ask \u{201C}\(partner.label)\u{201D} to review",
                                             symbol: "text.magnifyingglass",
                                             hint: "it reads this session's change and replies here, changing nothing"))
            }
            tiles.append(PanelTileAction(kind: .untie, title: "Untie from \u{201C}\(partner.label)\u{201D}",
                                         symbol: "personalhotspot.slash", hint: "end the link; both sessions go on alone"))
        }
        if !links.targets.isEmpty {
            tiles.append(PanelTileAction(kind: .link, title: "Link to…", symbol: "link",
                                         hint: "hand another session this one's latest result, or partner two Claude Code sessions"))
        }
        let provider = row.provider ?? "claude"
        if row.contextReadable {
            tiles.append(PanelTileAction(kind: .context, title: "Context", symbol: "chart.pie",
                                         hint: "read what fills its context window, with a fork of its conversation"))
        }
        if row.offersCamera {
            tiles.append(PanelTileAction(kind: .camera, title: "Camera", symbol: "camera.viewfinder",
                                         hint: "take and annotate a shot for this session"))
        }
        if row.takesPhoto {
            tiles.append(PanelTileAction(kind: .photo, title: "Send photo", symbol: "photo",
                                         hint: "send a photo with an optional message"))
        }
        if row.offersResume {
            tiles[0].showInMenu = true
            tiles.insert(PanelTileAction(kind: .resume, title: "Resume", symbol: "play.circle",
                                         hint: "reopen its conversation where it ran"), at: 0)
        }
        // page.html's HOUSEKEEPING, each for the agents that have it.
        if ["claude", "openai", "omp"].contains(provider) {
            tiles.append(PanelTileAction(kind: .command("/compact"), title: "/compact",
                                         symbol: "arrow.down.right.and.arrow.up.left",
                                         hint: "summarise the conversation and keep working"))
        }
        if provider == "claude" {
            tiles.append(PanelTileAction(kind: .command("/rotate"), title: "/rotate",
                                         symbol: "arrow.triangle.2.circlepath", hint: "hand off to a fresh conversation"))
        }
        if ["claude", "omp"].contains(provider) {
            tiles.append(PanelTileAction(kind: .command("/clear"), title: "/clear", symbol: "eraser",
                                         hint: "discard the conversation", destructive: true))
        }
        return tiles + [close]
    }
}

// MARK: - Answers

/// The tray's title: 24 pt at the default text size, growing as iOS's own second title does.
private struct TrayTitle: ViewModifier {
    @ScaledMetric(relativeTo: .title2) private var size: CGFloat = 24

    func body(content: Content) -> some View { content.font(.system(size: size, weight: .bold)) }
}

private extension View {
    func trayTitle() -> some View { modifier(TrayTitle()) }
}

/// What a waiting session asks, at the head of its menu: the question as the subject (the step a set has reached), or a
/// permission gate's tool, why the agent wants it and what it would run. The list's card keeps PanelAsk.
struct SessionQuestion: View {
    let question: PanelQuestion
    let answer: PanelAnswering
    let ink: PanelInk

    var body: some View {
        switch question {
        case let .gate(tool, summary, _, reason):
            VStack(alignment: .leading, spacing: 4) {
                Text(tool).trayTitle().foregroundStyle(ink.fg)
                if let reason, !reason.isEmpty { Text(reason).font(.body).foregroundStyle(ink.fg) }
                if let summary, !summary.isEmpty {
                    Text(summary).font(.body.monospaced()).foregroundStyle(ink.fg)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityElement(children: .combine)
        case let .choice(text, _, more, _, set, _, header):
            VStack(alignment: .leading, spacing: 4) {
                if let heading = answer.heading(header, set) {
                    Text(verbatim: heading).font(.subheadline.weight(.semibold)).foregroundStyle(ink.dim)
                }
                if let words = answer.words(text, set) {
                    Text(words).trayTitle().foregroundStyle(ink.fg)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                }
                if let more, more > 0 {
                    Text("+\(more) more").font(.footnote).foregroundStyle(ink.dim)
                }
            }
        }
    }
}

/// Text for a card's agent, sent as its next input with Enter, as page.html types a command.
struct PanelReplyField: View {
    let row: PanelRow
    let session: PanelSessionID
    let ink: PanelInk
    let actions: PanelActions
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var sending = false
    @FocusState private var focused: Bool

    var body: some View {
        let ready = PanelPrompt(text) != nil && row.state != .blocked && row.state != .exited
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Button { dismiss() } label: {
                    Image(systemName: "xmark").panelButtonGlyph()
                        .frame(width: panelSheetTarget, height: panelSheetTarget).contentShape(.circle)
                }
                .glass(in: .circle)
                .disabled(sending)
                .accessibilityLabel("Cancel")
                Spacer()
                Button(action: send) {
                    Image(systemName: "arrow.up").font(.body.bold()).panelButtonGlyph()
                        .foregroundStyle(ready ? ink.accentInk : ink.dim)
                        .frame(width: panelSheetTarget, height: panelSheetTarget)
                        .background(ready ? Color.panelOrange : ink.card, in: .circle)
                        .contentShape(.circle)
                }
                .disabled(!ready || sending)
                .accessibilityLabel("Send")
                .accessibilityIdentifier("tray.send")
            }
            .buttonStyle(.plain)
            Text("Reply to \(row.label)").font(.title2.bold()).accessibilityAddTraits(.isHeader)
            TextField("Reply to \(row.label)", text: $text, axis: .vertical)
                .focused($focused)
                .disabled(sending)
                .accessibilityIdentifier("tray.reply")
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .contentShape(Rectangle())
                .onTapGesture { focused = true }
        }
        .foregroundStyle(ink.fg)
        .padding(16)
        .onAppear { focused = true }
        .interactiveDismissDisabled(sending)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("tray.replyBox")
    }

    private func send() {
        guard !sending, let prompt = PanelPrompt(text + "\n") else { return }
        sending = true
        actions.send(.prompt(session, text: prompt), subject: row.label, action: "Reply",
                     answered: { _ in dismiss() }, ended: { sending = false })
    }
}

/// One listener: its address, its program and how long it has run, where other machines can reach it, Open, and Stop
/// held to confirm, as page.html's ports list offers them.
private struct PanelPortRow: View {
    let port: PanelPort
    let now: Double
    let ink: PanelInk
    let perform: (PanelTileAction) -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let open = PanelTileAction.open(port)
        let stop = PanelTileAction.stop(port)
        // At an accessibility text size the pills go under the address, which needs the row.
        let stacked = typeSize.isAccessibilitySize
        let layout = stacked ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8))
            : AnyLayout(HStackLayout(spacing: 8))
        layout {
            VStack(alignment: .leading, spacing: 2) {
                // The program beside the address where the row has room, under it where it has not.
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        address
                        Text(verbatim: "· \(program)").font(.subheadline).foregroundStyle(ink.dim)
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        address
                        Text(verbatim: program).font(.subheadline).foregroundStyle(ink.dim)
                    }
                }
                if let exposed = port.exposedOn {
                    Label { Text(verbatim: exposed) } icon: { Image(systemName: "globe") }
                        .labelStyle(PanelTightLabel())
                        .font(.footnote)
                        .foregroundStyle(ink.warn)
                        .accessibilityLabel("Reachable from the network, on \(exposed)")
                }
            }
            .lineLimit(1)
            .accessibilityElement(children: .combine)
            if !stacked { Spacer(minLength: 4) }
            HStack(spacing: 8) {
                PanelTile(tile: open, ink: ink, look: .pill("Open")) { perform(open) }
                PanelHoldTile(tile: stop, ink: ink, look: .pill("Stop")) { perform(stop) }
            }
        }
        .padding(.leading, 16)
        .padding(.trailing, 8)
        .padding(.vertical, 8)
        .background(ink.card, in: .rect(cornerRadius: 22))
    }

    private var program: String {
        [port.program, port.up(now: now)].compactMap { $0 }.joined(separator: " · ")
    }

    private var address: some View {
        Text(verbatim: "localhost:\(port.listener.port)").font(.callout.monospaced()).foregroundStyle(ink.fg).fixedSize()
    }
}

/// An icon and its words, four points apart.
private struct PanelTightLabel: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 4) {
            configuration.icon
            configuration.title
        }
    }
}

// MARK: - Tiles

/// How a tile is drawn: a tile of the grid, a pill on a row, which shows its own short words, or a row of a card,
/// which the card's own background carries.
enum PanelTileLook: Equatable {
    case tile
    case pill(String)
    case row
}

/// One action as a tile: its glyph beside its words.
struct PanelTile: View {
    let tile: PanelTileAction
    let ink: PanelInk
    var look: PanelTileLook = .tile
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Group {
                switch look {
                case .tile:
                    PanelTileFace(tile: tile, words: tile.title, ink: ink)
                        .background(ink.card, in: .rect(cornerRadius: 16))
                case let .pill(words):
                    PanelPillFace(words: words, ink: ink)
                case .row:
                    PanelTileFace(tile: tile, words: tile.title, ink: ink, minHeight: panelSheetTarget)
                }
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tile.title)
        .accessibilityHint(tile.hint)
        .accessibilityIdentifier("tray.tile")
    }
}

/// A destructive action, held to confirm: its ring fills while it is held, and letting go first keeps everything as
/// it was. VoiceOver and Switch Control confirm it with a named action that says the same consequence.
struct PanelHoldTile: View {
    let tile: PanelTileAction
    let ink: PanelInk
    var look: PanelTileLook = .tile
    let confirm: () -> Void
    @State private var holding = false
    @State private var confirmed = 0
    @Environment(\.panelHeldTile) private var heldInCapture

    static let hold: Double = 1.0

    var body: some View {
        face.onAppear { if heldInCapture == tile.title { holding = true } }
    }

    private var face: some View {
        Group {
            switch look {
            case .tile:
                PanelTileFace(tile: tile, words: holding ? "Keep holding" : tile.title, ink: ink, held: holding)
                    .background(ink.card, in: .rect(cornerRadius: 16))
            case let .pill(words):
                PanelPillFace(words: words, ink: ink, held: holding)
            case .row:
                PanelTileFace(tile: tile, words: holding ? "Keep holding" : tile.title, ink: ink, held: holding,
                              minHeight: panelSheetTarget)
            }
        }
        .contentShape(.rect)
        .onLongPressGesture(minimumDuration: Self.hold, maximumDistance: 40) {
            holding = false
            confirmed += 1
            confirm()
        } onPressingChanged: { pressing in
            holding = pressing
        }
        .sensoryFeedback(.success, trigger: confirmed)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(tile.title)
        .accessibilityHint("Hold to confirm: \(tile.hint).")
        .accessibilityAddTraits(.isButton)
        .accessibilityAction(named: "Confirm: \(tile.hint)") {
            confirmed += 1
            confirm()
        }
        .accessibilityIdentifier("tray.hold")
    }
}

/// The ring of a control held to confirm: it fills over the hold's second while pressed and drains in 0.2 s when let
/// go, in the neutral ink.
struct HoldRing: View {
    let filling: Bool
    let ink: PanelInk
    @ScaledMetric(relativeTo: .body) private var side: CGFloat = 22

    var body: some View {
        ZStack {
            Circle().stroke(ink.rule, lineWidth: 2)
            Circle().trim(from: 0, to: filling ? 1 : 0)
                .stroke(ink.fg, style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                .rotationEffect(.degrees(-90))
                .animation(filling ? .linear(duration: PanelHoldTile.hold) : .easeOut(duration: 0.2), value: filling)
        }
        .frame(width: side, height: side)
        .accessibilityHidden(true)
    }
}

/// A tile's glyph and words; a tile held to confirm adds "Hold" and its ring at the trailing edge.
private struct PanelTileFace: View {
    let tile: PanelTileAction
    let words: String
    let ink: PanelInk
    /// Whether the tile is held now; nil for a tile a tap acts on.
    var held: Bool?
    /// A tile's height. A card row uses the sheet tap target.
    var minHeight: CGFloat = 52
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: tile.symbol).font(.body).foregroundStyle(ink.dim).frame(minWidth: 24)
                .accessibilityHidden(true)
            // The words take the room first, so a word never breaks; "Hold" shows only where the row has room left.
            Text(words).font(.body).foregroundStyle(ink.fg)
                .lineLimit(typeSize.isAccessibilitySize ? 4 : 2)
                .fixedSize(horizontal: false, vertical: true)
                .layoutPriority(1)
            Spacer(minLength: 0)
            if let held {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 8) {
                        if !held { Text("Hold").font(.subheadline).foregroundStyle(ink.dim).fixedSize() }
                        HoldRing(filling: held, ink: ink)
                    }
                    HoldRing(filling: held, ink: ink)
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, minHeight: minHeight, alignment: .leading)
    }
}

/// A pill's words, and the ring of one held to confirm.
private struct PanelPillFace: View {
    let words: String
    let ink: PanelInk
    /// Whether the pill is held now; nil for a pill a tap acts on.
    var held: Bool?

    var body: some View {
        HStack(spacing: 8) {
            Text(words).font(.body.weight(.semibold)).foregroundStyle(ink.fg).lineLimit(1)
            if let held { HoldRing(filling: held, ink: ink) }
        }
        .padding(.horizontal, 14)
        .frame(minHeight: panelSheetTarget)
        .background(ink.fg.opacity(0.08), in: .capsule)
        .fixedSize()
    }
}

extension EnvironmentValues {
    /// The destructive tile a capture draws held, by its title; nil in every real launch.
    @Entry var panelHeldTile: String?
}

// MARK: - Toasts

/// How the panel's requests stand, over the screen's foot: the newest last.
struct PanelToasts: View {
    let actions: PanelActions
    let ink: PanelInk

    var body: some View {
        VStack(spacing: 8) {
            ForEach(actions.toasts.suffix(3)) { toast in
                PanelToastView(toast: toast, ink: ink, canRetry: actions.canRetry(toast),
                               retry: { actions.retry(toast) }, stash: { actions.stash(toast) },
                               dismiss: { actions.dismiss(toast.id) })
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.snappy, value: actions.toasts)
        .padding(.horizontal, 16)
        .padding(.bottom, 12)
        .frame(maxWidth: 560)
    }
}

private struct PanelToastView: View {
    let toast: PanelToast
    let ink: PanelInk
    let canRetry: Bool
    let retry: () -> Void
    let stash: () -> Void
    let dismiss: () -> Void

    var body: some View {
        HStack(spacing: 10) {
            mark
            Text("\(toast.subject) · \(toast.words)")
                .font(.subheadline.weight(.medium))
                .foregroundStyle(ink.fg)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("toast.text")
            if toast.stashTarget != nil {
                Button(action: stash) {
                    Text("Stash").font(.subheadline.weight(.semibold)).foregroundStyle(ink.fg)
                        .frame(minWidth: panelSheetTarget, minHeight: panelSheetTarget)
                        .contentShape(.rect)
                }
                .disabled(toast.outcome == nil)
                .accessibilityLabel("Stash unsent text")
                .accessibilityIdentifier("toast.stash")
            } else if canRetry {
                Button(action: retry) {
                    Text("Retry").font(.subheadline.weight(.semibold)).foregroundStyle(ink.fg)
                        .frame(minWidth: panelSheetTarget, minHeight: panelSheetTarget)
                        .contentShape(.rect)
                }
                .accessibilityIdentifier("toast.retry")
            }
        }
        .padding(.leading, 16)
        .padding(.trailing, canRetry || toast.stashTarget != nil ? 8 : 16)
        .padding(.vertical, 4)
        .frame(minHeight: 48)
        .background(ink.card, in: .rect(cornerRadius: 24))
        .overlay { RoundedRectangle(cornerRadius: 24).strokeBorder(ink.rule, lineWidth: 1) }
        .shadow(color: .black.opacity(ink.dark ? 0.5 : 0.15), radius: 16, y: 6)
        .contentShape(.rect)
        .onTapGesture { if toast.outcome != nil { dismiss() } }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("toast")
    }

    @ViewBuilder private var mark: some View {
        switch toast.outcome?.kind {
        case nil: ProgressView().tint(ink.fg)
        case .accepted?: Image(systemName: "checkmark.circle.fill").foregroundStyle(ink.sevOk).accessibilityHidden(true)
        case .declined?: Image(systemName: "hand.raised.fill").foregroundStyle(ink.dim).accessibilityHidden(true)
        case .notSent?: Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(ink.alert).accessibilityHidden(true)
        case .unknown?: Image(systemName: "questionmark.circle.fill").foregroundStyle(ink.dim).accessibilityHidden(true)
        }
    }
}
