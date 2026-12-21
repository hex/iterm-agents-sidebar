// ABOUTME: A card's message, answers and reply composer, with session actions in the bar and More menu.
// ABOUTME: A sheet on iPhone, the iPad's detail. Ports keep their Open and hold-to-stop controls.
import PhonePairing
import SwiftUI

/// What this phone answered on a card, so the rows it spent stay spent until the card asks something else.
struct PanelAnswerMark: Equatable {
    /// The gate's id, or the question's text (a set's first).
    let question: String
    /// How many steps of a set were answered here.
    var steps: Int
    /// The row last answered: an option's number, "yes" or "no".
    var picked: String
}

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
        if row.linkRefusal == nil, PanelSessionID(row.sessionID) != nil {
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
    /// A shell has no conversation, so More offers Close alone.
    let isAgent: Bool
    let links: PanelCardLinks
    let neighbors: (previous: String?, next: String?)
    let onMove: (String) -> Void
    /// Closes the menu: the sheet on iPhone, the right column on iPad.
    let onClose: () -> Void
    /// Closes the sheet once the Mac took an answer that ends the question; nil in the iPad's column.
    let onQuestionEnded: (() -> Void)?
    @State private var contentHeight: CGFloat = 300
    @State private var composing = false
    @State private var draftTerminal: TerminalSession?
    @State private var confirming: PanelTileAction?
    /// Whether the list of cards a link can go to is open.
    @State private var linking = false
    /// The terminal open over the tray, on the card's tmux pane.
    @State private var terminal: TerminalSession?
    /// Whether the photo menu of Send photo is open.
    @State private var photoAsked = false
    @State private var cameraOpen = false

    private var ink: PanelInk { context.ink }
    private var row: PanelRow { card.lead }
    private var session: PanelSessionID? { PanelSessionID(row.sessionID) }
    /// Whether the card's own session asks.
    private var asking: Bool { row.question != nil }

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
                    } else if let title = row.task?.title {
                        Text(title).font(.system(size: 24, weight: .bold)).foregroundStyle(ink.fg)
                    }
                    if let report = facts.report { PanelReportBody(report: report, ink: ink) }
                    if let reading = actions.contexts[row.sessionID] {
                        PanelContextBlock(reading: reading, ink: ink)
                    }
                    if let session, !row.ports.isEmpty { ports(session) }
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
            if let session { bar(session).padding(.horizontal, 16).padding(.vertical, 12) }
        }
        // The system caps a height detent at large. Only the message scrolls above the fixed bar.
        .presentationDetents([.height(contentHeight + (session == nil ? 0 : 68))])
        .sheet(isPresented: $composing) {
            if let session {
                PanelReplyField(row: row, session: session, ink: ink, actions: actions, received: openDraftTerminal)
                    .glassSheet()
                    .fullScreenCover(item: $draftTerminal) { terminalView($0) { draftTerminal = nil } }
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
        .fullScreenCover(item: $terminal) { terminalView($0) { terminal = nil } }
    }

    private func terminalView(_ target: TerminalSession, close: @escaping () -> Void) -> some View {
        TerminalScreen(session: target, ink: ink, face: card.face(now: context.now),
                       photo: isAgent && row.takesPhoto
                           ? session.map { TerminalPhoto(session: $0, subject: row.label, actions: actions) }
                           : nil) { close() }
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
            Image(systemName: symbol).frame(width: 44, height: 44).contentShape(Rectangle())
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
                if let status = row.photoSend {
                    Text(verbatim: status.line).font(.footnote).foregroundStyle(ink.dim)
                }
            }
        }
    }

    private var waiting: some View {
        HStack(spacing: 6) {
            Circle().fill(Color.panelOrange).frame(width: 7, height: 7)
            Text("Waiting")
            if let asker = PanelTrayFacts.asker(row) { Text("· \(asker)") }
        }
        .font(.subheadline).foregroundStyle(ink.dim)
        .accessibilityElement(children: .combine)
    }

    private var closeButton: some View {
        Button(action: onClose) {
            Image(systemName: "xmark").font(.body.weight(.semibold)).foregroundStyle(ink.fg)
                .frame(width: 44, height: 44)
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .glass(in: .circle)
        .accessibilityLabel("Close menu")
        .accessibilityIdentifier("tray.close")
    }

    // MARK: Reply

    @ViewBuilder private func reply(_ session: PanelSessionID) -> some View {
        let mark = actions.marks[row.sessionID]
        let first = row.question.flatMap(Self.questionKey)
        let steps = mark?.question == first ? mark?.steps ?? 0 : 0
        if let asked = PanelAsked.of(row, steps: steps) {
            PanelAnswers(asked: asked, row: row, session: session, mark: mark?.question == first ? mark : nil,
                         ink: ink, actions: actions, onQuestionEnded: onQuestionEnded, received: openDraftTerminal)
        }
    }

    private func openDraftTerminal(_ result: PanelResult<PanelDone>) {
        if let pane = result.draftTerminal(row.tmuxPane) {
            let target = actions.terminal(on: pane, label: row.label)
            if composing { draftTerminal = target } else { terminal = target }
        }
    }

    /// The key a question's answers are kept under: a gate's id, a question's (a set's first) text.
    static func questionKey(_ question: PanelQuestion) -> String? {
        switch question {
        case let .gate(_, _, id): id
        case let .choice(text, _, _, _, _): text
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
        return HStack(spacing: 8) {
            HStack(spacing: 0) {
                ForEach(all.filter(\.inBar)) { tile in
                    Button { perform(tile, session) } label: {
                        Image(systemName: tile.symbol).frame(minWidth: 44, idealWidth: 52, maxWidth: 52)
                            .frame(height: 44).contentShape(Rectangle())
                    }
                    .accessibilityLabel(tile.title)
                    .accessibilityHint(tile.hint)
                    .accessibilityIdentifier("tray.tile")
                }
                Menu {
                    ForEach(all.filter { !$0.inBar && !$0.destructive }) { tile in
                        Button(tile.title, systemImage: tile.symbol) { perform(tile, session) }
                    }
                    Divider()
                    ForEach(all.filter(\.destructive)) { tile in
                        Button(tile.title == "Close" ? "Close session…" : "\(tile.title)…",
                               systemImage: tile.symbol, role: .destructive) { confirming = tile }
                    }
                } label: {
                    Image(systemName: "ellipsis").frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .menuOrder(.fixed)
                .accessibilityLabel("More")
                .accessibilityIdentifier("tray.more")
            }
            .glass(in: .capsule, interactive: false)
            Spacer(minLength: 0)
            if isAgent {
                Button { composing = true } label: {
                    Image(systemName: "square.and.pencil").frame(width: 44, height: 44).contentShape(.circle)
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

    /// Each listener of the card, by port: Open, and Stop held to confirm, as page.html's ports list offers them.
    private func ports(_ session: PanelSessionID) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            sectionHead("Ports")
            ForEach(Array(row.ports.enumerated()), id: \.offset) { _, port in
                PanelPortRow(port: port, ink: ink) { perform($0, session) }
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
                         heldToConfirm: tile.destructive, received: openDraftTerminal)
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
            terminal = actions.terminal(on: pane, label: label)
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

    /// When Resume occupies the first spot, Show remains available in More.
    private(set) var showInMenu = false

    /// Every action `row` offers, the destructive ones last: Show on the Mac, the review and untie a partnered card has,
    /// Link to… where the card can link, Context for a
    /// Claude Code session, Send photo where the Mac would type its path (PanelRow.takesPhoto), Resume for an exited agent, the housekeeping commands its agent has, then Close. A shell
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
        if provider == "claude" {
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
        if row.state == .exited {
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

/// What a waiting session asks, at the head of its menu: the question as the subject (the step a set has reached), or a
/// permission gate's tool and what it would run. The list's card keeps PanelAsk.
struct SessionQuestion: View {
    let question: PanelQuestion
    let asked: PanelAsked
    let ink: PanelInk

    var body: some View {
        switch question {
        case let .gate(tool, summary, _):
            VStack(alignment: .leading, spacing: 4) {
                Text(tool).font(.system(size: 24, weight: .bold)).foregroundStyle(ink.fg)
                if let summary, !summary.isEmpty {
                    Text(summary).font(.body.monospaced()).foregroundStyle(ink.fg).lineLimit(4)
                }
            }
            .accessibilityElement(children: .combine)
        case let .choice(text, _, more, _, set):
            VStack(alignment: .leading, spacing: 4) {
                if let words = words(text, set) {
                    Text(words).font(.system(size: 24, weight: .bold)).foregroundStyle(ink.fg)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                }
                if let more, more > 0 {
                    Text("+\(more) more").font(.footnote).foregroundStyle(ink.dim)
                }
            }
        }
    }

    /// The step's own question inside a set, the set's last step's call to submit, or the question as the Mac names it.
    private func words(_ text: String?, _ set: [PanelSetQuestion]) -> String? {
        switch asked {
        case let .pick(_, _, .question(step)), let .ticks(_, _, .question(step), _): set[step].question
        case .submit: "Ready to submit your answers?"
        case .gate, .pick, .ticks, .shown: text
        }
    }
}

/// The answer rows of a waiting card, one block of rows each 44 pt or more, each led by the key the agent's prompt
/// takes for it: a tap sends it, a spinner shows while it is out, and a check once the Mac took it; the rows a sent
/// answer spent stay spent. An answer that ends the question closes the sheet once the Mac took it.
struct PanelAnswers: View {
    let asked: PanelAsked
    let row: PanelRow
    let session: PanelSessionID
    let mark: PanelAnswerMark?
    let ink: PanelInk
    let actions: PanelActions
    /// Closes the sheet once the Mac took an answer that ends the question, whether or not these rows are still
    /// drawn by then; nil in the iPad's column, where the menu stays and the rows give way to it.
    let onQuestionEnded: (() -> Void)?
    let received: (PanelResult<PanelDone>) -> Void
    @State private var ticks: Set<Int> = []
    /// The row whose answer is out, by what its mark will name: an option's number, "yes", "no", "ticks" or "submit".
    @State private var tapped: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let question = row.question { SessionQuestion(question: question, asked: asked, ink: ink) }
            VStack(spacing: 0) { rows }
                .background(ink.card, in: .rect(cornerRadius: 22))
            if case .shown = asked {
                Text("Answer this one in its pane on the Mac.").font(.footnote).foregroundStyle(ink.dim)
            }
        }
        .onChange(of: asked) { ticks = [] }
    }

    private var sending: Bool { actions.answering.contains(row.sessionID) }

    @ViewBuilder private var rows: some View {
        switch asked {
        case let .gate(id, yesKey):
            let spent = mark?.question == id
            answer(key: yesKey, label: "Yes", id: "yes", spent: spent, divided: false) {
                send(.answer(session, gate: .yes, id: id), words: "Yes", mark: PanelAnswerMark(question: id, steps: 1, picked: "yes"))
            }
            answer(key: "esc", label: "No", id: "no", spent: spent, divided: true) {
                send(.answer(session, gate: .no, id: id), words: "No", mark: PanelAnswerMark(question: id, steps: 1, picked: "no"))
            }
        case let .pick(options, first, step):
            let spent = step == .lone && mark != nil
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                answer(key: String(index + 1), label: label, id: String(index + 1), spent: spent, divided: index > 0) {
                    guard let option = PanelOption(index + 1) else { return }
                    send(.answer(session, pick: option, question: first, step: step), words: "\(index + 1) · \(label)",
                         mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: String(index + 1)))
                }
            }
        case let .ticks(options, first, step, next):
            let spent = step == .lone && mark != nil
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                tick(index + 1, label: label, spent: spent, divided: index > 0)
            }
            let picks = PanelTicks(ticks)
            answer(key: nil, label: next ? "Next" : "Submit", id: "ticks", spent: spent, ready: picks != nil,
                   divided: true) {
                guard let picks else { return }
                send(.answer(session, ticks: picks, question: first, step: step),
                     words: picks.numbers.map(String.init).joined(separator: ", "),
                     mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: "ticks"))
            }
        case let .submit(first):
            let spent = mark.map { $0.steps > 0 && $0.picked == "submit" } ?? false
            answer(key: "1", label: "Submit answers", id: "submit", spent: spent, divided: false) {
                send(.submit(session, question: first), words: "Submit answers",
                     mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: "submit"))
            }
        case let .shown(options):
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                let option = PanelOptionWords(label)
                HStack(spacing: 12) {
                    PanelKeycap(key: String(index + 1), ink: ink)
                    words(option)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .frame(minHeight: 52)
                .overlay(alignment: .top) { if index > 0 { rule } }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(label)
            }
        }
    }

    private func send(_ request: PanelRequest<PanelDone>, words: String, mark: PanelAnswerMark) {
        tapped = mark.picked
        actions.answer(request, session: row.sessionID, subject: row.label, words: words, mark: mark,
                       taken: asked.closesAfterAnswer ? onQuestionEnded : nil,
                       received: received)
    }

    private var rule: some View {
        Rectangle().fill(ink.rule).frame(height: 1).padding(.leading, 14)
    }

    /// An option's words, and the "(Recommended)" the agent wrote after them in the dim ink.
    private func words(_ option: PanelOptionWords) -> some View {
        let mark = option.recommended ? Text(verbatim: " (Recommended)").foregroundStyle(ink.dim) : Text(verbatim: "")
        return Text("\(Text(verbatim: option.words).foregroundStyle(ink.fg))\(mark)")
            .font(.body)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
    }

    /// `ready` false holds a row that has nothing to send yet: Submit with no option ticked.
    private func answer(key: String?, label: String, id: String, spent: Bool, ready: Bool = true, divided: Bool,
                        _ action: @escaping () -> Void) -> some View {
        let picked = spent && mark?.picked == id
        let out = sending && tapped == id
        return Button(action: action) {
            HStack(spacing: 12) {
                if let key { PanelKeycap(key: key, ink: ink) }
                if key == nil {
                    Text(label).font(.body.weight(.semibold)).foregroundStyle(ink.fg)
                } else {
                    words(PanelOptionWords(label))
                }
                Spacer(minLength: 0)
                if out || picked {
                    // The spinner while the answer is out gives way to the check in 200 ms once the Mac takes it.
                    ZStack {
                        if out {
                            ProgressView().transition(.opacity)
                        } else {
                            Image(systemName: "checkmark").font(.body.weight(.semibold)).foregroundStyle(ink.sevOk)
                                .transition(.opacity)
                        }
                    }
                    .animation(.easeOut(duration: 0.2), value: out)
                    .accessibilityHidden(true)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .frame(minHeight: 52)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(spent || !ready || sending)
        .opacity((spent || !ready) && !picked ? 0.5 : 1)
        .overlay(alignment: .top) { if divided { rule } }
        .accessibilityLabel(label)
        .accessibilityValue(out ? "Sending" : picked ? "Sent" : "")
        .accessibilityIdentifier("tray.answer")
    }

    private func tick(_ number: Int, label: String, spent: Bool, divided: Bool) -> some View {
        let on = ticks.contains(number)
        return Button {
            if on { ticks.remove(number) } else { ticks.insert(number) }
        } label: {
            HStack(spacing: 12) {
                Image(systemName: on ? "checkmark.square.fill" : "square").font(.title3).foregroundStyle(ink.fg)
                    .frame(minWidth: 30)
                words(PanelOptionWords(label))
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .frame(minHeight: 52)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(spent || sending)
        .overlay(alignment: .top) { if divided { rule } }
        .accessibilityLabel(label)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("tray.tick")
    }
}

/// The key the agent's prompt takes for an answer, drawn as a key: a digit, or esc.
private struct PanelKeycap: View {
    let key: String
    let ink: PanelInk

    var body: some View {
        Text(key).font(.callout.monospacedDigit().weight(.semibold)).foregroundStyle(ink.fg)
            .padding(.horizontal, 6)
            .frame(minWidth: 30, minHeight: 30)
            .background(ink.fg.opacity(0.07), in: .rect(cornerRadius: 7))
            .overlay(alignment: .bottom) {
                // The key's lower edge, as a keycap's.
                RoundedRectangle(cornerRadius: 7).strokeBorder(ink.rule, lineWidth: 1)
            }
            .accessibilityHidden(true)
    }
}

/// Text for a card's agent, sent as its next input with Enter, as page.html types a command.
struct PanelReplyField: View {
    let row: PanelRow
    let session: PanelSessionID
    let ink: PanelInk
    let actions: PanelActions
    let received: (PanelResult<PanelDone>) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var sending = false
    @State private var notice: String?
    @FocusState private var focused: Bool

    var body: some View {
        let ready = PanelPrompt(text) != nil && row.state != .blocked && row.state != .exited
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Button { dismiss() } label: {
                    Image(systemName: "xmark").frame(width: 44, height: 44).contentShape(.circle)
                }
                .glass(in: .circle)
                .disabled(sending)
                .accessibilityLabel("Cancel")
                Spacer()
                Button(action: send) {
                    Image(systemName: "arrow.up").font(.body.bold())
                        .foregroundStyle(ready ? ink.accentInk : ink.dim)
                        .frame(width: 44, height: 44)
                        .background(ready ? Color.panelOrange : ink.card, in: .circle)
                        .contentShape(.circle)
                }
                .disabled(!ready || sending)
                .accessibilityLabel("Send")
                .accessibilityIdentifier("tray.send")
            }
            .buttonStyle(.plain)
            Text("Reply to \(row.label)").font(.title2.bold()).accessibilityAddTraits(.isHeader)
            if let notice { Text(notice).font(.subheadline).foregroundStyle(ink.dim) }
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
        notice = nil
        actions.send(.prompt(session, text: prompt), subject: row.label, action: "Reply", received: { result in
            received(result)
            if case .answered = result { dismiss() }
            else { notice = PanelOutcome.of(result, action: "Reply").text }
        }, ended: { sending = false })
    }
}

/// One listener on one line: its address and program, Open, and Stop held to confirm, as page.html's ports list
/// offers them.
private struct PanelPortRow: View {
    let port: PanelPort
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
            // The program's name beside the address where the row has room, under it where it has not.
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    address
                    if let program = port.program { Text(verbatim: "· \(program)").font(.subheadline).foregroundStyle(ink.dim) }
                }
                VStack(alignment: .leading, spacing: 2) {
                    address
                    if let program = port.program { Text(program).font(.subheadline).foregroundStyle(ink.dim) }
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

    private var address: some View {
        Text(verbatim: "localhost:\(port.listener.port)").font(.callout.monospaced()).foregroundStyle(ink.fg).fixedSize()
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
                    PanelTileFace(tile: tile, words: tile.title, ink: ink, minHeight: 44)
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
                              minHeight: 44)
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
    /// A tile's height; a card's row takes the 44 pt of a tap.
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
        .frame(minHeight: 44)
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
                               retry: { actions.retry(toast) }, dismiss: { actions.dismiss(toast.id) })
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
            if canRetry {
                Button(action: retry) {
                    Text("Retry").font(.subheadline.weight(.semibold)).foregroundStyle(ink.fg)
                        .frame(minWidth: 44, minHeight: 44)
                        .contentShape(.rect)
                }
                .accessibilityIdentifier("toast.retry")
            }
        }
        .padding(.leading, 16)
        .padding(.trailing, canRetry ? 8 : 16)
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
