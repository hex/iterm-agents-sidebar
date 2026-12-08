// ABOUTME: A card's tray: its reply (the answers to what it asks, or text for its agent), every action page.html's menu,
// ABOUTME: drag and ports offer for it as a tile, a destructive one held to confirm; a sheet on iPhone, the iPad's detail.
import PhonePairing
import SwiftUI

/// What a waiting card's answer rows offer now, as page.html's cardQuestion walks a set: a step at a time, each
/// answered on the card, then Submit.
enum PanelAsked: Equatable {
    /// A permission gate's Yes and No, Yes marked with the key the agent's prompt shows for it.
    case gate(id: String, yesKey: String)
    /// One option to pick, numbered from 1; `first` names the question as the Mac does, by a set's first question.
    case pick(options: [String], first: String, step: PanelAnswerStep)
    /// Options to tick, then Submit, or Next inside a set.
    case ticks(options: [String], first: String, step: PanelAnswerStep, next: Bool)
    /// The set's last step: its answers go together.
    case submit(first: String)
    /// Options the card shows but cannot answer: the agent takes them only in its pane.
    case shown(options: [String])

    /// What `row` asks, `steps` of a set already answered from this phone.
    static func of(_ row: PanelRow, steps: Int) -> PanelAsked? {
        guard row.state == .blocked, let question = row.question else { return nil }
        let provider = row.provider ?? "claude"
        switch question {
        case let .gate(_, _, id):
            let yes = ["claude": "1", "openai": "y"]
            guard let id, let key = yes[provider] else { return nil }
            return .gate(id: id, yesKey: key)
        case let .choice(text, options, _, multi, set):
            // page.html's PICKED_ON_CARD and TICKED_ON_CARD; omp draws its own dialog.
            guard ["claude", "openai"].contains(provider), let first = text else {
                return options.isEmpty ? nil : .shown(options: options)
            }
            if set.isEmpty {
                if multi { return provider == "claude" ? .ticks(options: options, first: first, step: .lone, next: false)
                                                       : .shown(options: options) }
                return options.isEmpty ? nil : .pick(options: options, first: first, step: .lone)
            }
            guard steps < set.count else { return .submit(first: first) }
            let asked = set[steps]
            if asked.multi {
                return provider == "claude" ? .ticks(options: asked.options, first: first, step: .question(steps), next: true)
                                            : .shown(options: asked.options)
            }
            return .pick(options: asked.options, first: first, step: .question(steps))
        }
    }
}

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
    /// The agent cards it can be linked to; none when this card cannot link.
    var targets: [Card] = []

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
        if row.linkRefusal == nil {
            links.targets = agents
                .filter { $0.depth == 0 && $0.sessionID != row.sessionID && $0.linkRefusal == nil }
                .map { Card(id: $0.sessionID, label: $0.label) }
        }
        return links
    }
}

struct PanelTray: View {
    let card: PanelCardRows
    let context: PanelContext
    let actions: PanelActions
    /// Whether the card's lead is in the frame's AGENTS group: a shell has no conversation, so it offers Close alone.
    let isAgent: Bool
    let links: PanelCardLinks
    /// Shows the card's details: a push from the tray on iPhone; nil where the details are already beside it.
    var onDetails: (() -> Void)?
    /// On iPhone the tray heads itself with the card's name; on iPad the detail pane's title names it.
    var showsHead = true
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .footnote) private var tileWidth: CGFloat = 112
    /// Whether the list of cards a link can go to is open.
    @State private var linking = false
    /// The terminal open over the tray, on the card's tmux pane.
    @State private var terminal: TerminalSession?

    private var ink: PanelInk { context.ink }
    private var row: PanelRow { card.lead }
    private var session: PanelSessionID? { PanelSessionID(row.sessionID) }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if showsHead { head }
            if let session { reply(session) }
            if let session { tiles(session) }
            if let session, !row.ports.isEmpty { ports(session) }
            if let reading = actions.contexts[row.sessionID] {
                PanelContextBlock(reading: reading, ink: ink)
            }
        }
        .confirmationDialog("Link \(row.label) to", isPresented: $linking, titleVisibility: .visible) {
            ForEach(links.targets) { target in
                Button(target.label) {
                    actions.send(.link(from: row.sessionID, to: target.id), subject: row.label,
                                 action: "Link to \(target.label)")
                }
            }
        } message: {
            Text("Two Claude Code sessions become partners; with Codex or omp, one hands the other its latest result.")
        }
        .fullScreenCover(item: $terminal) { session in
            TerminalScreen(session: session, ink: ink) { terminal = nil }
        }
    }

    private var head: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(row.label)
                .font(.title3.weight(.semibold))
                .foregroundStyle(row.state == .blocked ? ink.blockedText : ink.name)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 0)
            if let face = card.face(now: context.now) { PanelPill(face: face, ink: ink) }
        }
    }

    // MARK: Reply

    @ViewBuilder private func reply(_ session: PanelSessionID) -> some View {
        let mark = actions.marks[row.sessionID]
        let first = row.question.flatMap(Self.questionKey)
        let steps = mark?.question == first ? mark?.steps ?? 0 : 0
        if let asked = PanelAsked.of(row, steps: steps) {
            PanelAnswers(asked: asked, row: row, session: session, mark: mark?.question == first ? mark : nil,
                         ink: ink, actions: actions)
        } else if isAgent && row.state != .blocked && row.state != .exited {
            PanelReplyField(row: row, session: session, ink: ink, actions: actions)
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

    private var columns: [GridItem] {
        typeSize.isAccessibilitySize ? [GridItem(.flexible())] : [GridItem(.adaptive(minimum: tileWidth), spacing: 8)]
    }

    private func tiles(_ session: PanelSessionID) -> some View {
        let all = PanelTileAction.offered(for: row, isAgent: isAgent, hasDetails: onDetails != nil, links: links)
        return VStack(alignment: .leading, spacing: 8) {
            Text("SESSION").panelFont(10, .bold).tracking(px(0.5)).foregroundStyle(ink.dim)
                .accessibilityAddTraits(.isHeader)
            LazyVGrid(columns: columns, spacing: 8) {
                ForEach(all.filter { !$0.destructive }) { tile in
                    PanelTile(tile: tile, ink: ink) { perform(tile, session) }
                }
            }
            let destructive = all.filter(\.destructive)
            if !destructive.isEmpty {
                LazyVGrid(columns: columns, spacing: 8) {
                    ForEach(destructive) { tile in
                        PanelHoldTile(tile: tile, ink: ink) { perform(tile, session) }
                    }
                }
                .padding(.top, 8)
            }
            // After the held tiles, so the line never pushes /clear and Close further down the sheet.
            if row.tmuxPane == nil {
                Text("No terminal: this session does not run in a pane of this Mac's tmux.")
                    .font(.footnote).foregroundStyle(ink.dim)
                    .accessibilityIdentifier("tray.noTerminal")
            }
        }
    }

    /// Each listener of the card, by port: Open, and Stop held to confirm, as page.html's ports list offers them.
    private func ports(_ session: PanelSessionID) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("PORTS").panelFont(10, .bold).tracking(px(0.5)).foregroundStyle(ink.dim)
                .accessibilityAddTraits(.isHeader)
            ForEach(Array(row.ports.enumerated()), id: \.offset) { _, port in
                Text(port.program.map { "localhost:\(port.listener.port) · \($0)" } ?? "localhost:\(port.listener.port)")
                    .font(.footnote).foregroundStyle(ink.dim)
                LazyVGrid(columns: columns, spacing: 8) {
                    let open = PanelTileAction.open(port)
                    PanelTile(tile: open, ink: ink) { perform(open, session) }
                    let stop = PanelTileAction.stop(port)
                    PanelHoldTile(tile: stop, ink: ink) { perform(stop, session) }
                }
            }
        }
        .padding(.top, 8)
    }

    private func perform(_ tile: PanelTileAction, _ session: PanelSessionID) {
        let label = row.label
        switch tile.kind {
        case .details:
            onDetails?()
        case .focus:
            actions.send(.focus(session), subject: label, action: "Show")
        case .resume:
            actions.send(.resume(session), subject: label, action: tile.title)
        case .close:
            actions.send(.close(session), subject: label, action: tile.title, heldToConfirm: true)
        case let .command(command):
            // page.html's typed(): the command and Enter, as the agent's next input.
            guard let text = PanelPrompt(command + "\n") else { return }
            actions.send(.prompt(session, text: text), subject: label, action: command, heldToConfirm: tile.destructive)
        case .review:
            actions.send(.review(pane: row.sessionID), subject: label, action: "Review")
        case .untie:
            actions.send(.untie(pane: row.sessionID), subject: label, action: "Untie")
        case .link:
            linking = true
        case .context:
            actions.readContext(row.sessionID, subject: label)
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
        case focus, details, resume, close
        /// A slash command typed as the agent's next input.
        case command(String)
        /// Asks the card's partner to review its change, or ends the partnership.
        case review, untie
        /// Opens the list of cards it can be linked to.
        case link
        /// Reads what fills the card's context window.
        case context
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

    /// Every action `row` offers, the destructive ones last: Show on the Mac, Details (where the tray does not show
    /// them already), the review and untie a partnered card has, Link to… where the card can link, Context for a
    /// Claude Code session, Resume for an exited agent, the housekeeping commands its agent has, then Close. A shell
    /// gets Show on the Mac and Close.
    static func offered(for row: PanelRow, isAgent: Bool, hasDetails: Bool, links: PanelCardLinks) -> [PanelTileAction] {
        var tiles = [PanelTileAction(kind: .focus, title: "Show on the Mac", symbol: "macwindow",
                                     hint: "bring its pane forward in iTerm2")]
        if let pane = row.tmuxPane {
            tiles.append(PanelTileAction(kind: .terminal(pane), title: "Open terminal", symbol: "terminal",
                                         hint: "type into its tmux pane from this phone"))
        }
        let close = PanelTileAction(kind: .close, title: "Close", symbol: "xmark.square", hint: "close this pane",
                                    destructive: true)
        guard isAgent else { return tiles + [close] }
        if hasDetails {
            tiles.append(PanelTileAction(kind: .details, title: "Details", symbol: "info.circle",
                                         hint: "model, context and what it is running"))
        }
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
        if row.state == .exited {
            tiles.append(PanelTileAction(kind: .resume, title: "Resume", symbol: "play.circle",
                                         hint: "reopen its conversation where it ran"))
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

/// The answer rows of a waiting card, each 44 pt or more: a tap sends it; the rows a sent answer spent stay spent.
struct PanelAnswers: View {
    let asked: PanelAsked
    let row: PanelRow
    let session: PanelSessionID
    let mark: PanelAnswerMark?
    let ink: PanelInk
    let actions: PanelActions
    @State private var ticks: Set<Int> = []

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let question = row.question { PanelAsk(question: question, ink: ink) }
            rows
        }
        .padding(12)
        .background(ink.blockedBg, in: .rect(cornerRadius: 18))
        .overlay { RoundedRectangle(cornerRadius: 18).strokeBorder(ink.blockedBorder, lineWidth: 1.5) }
        .onChange(of: asked) { ticks = [] }
    }

    private var sending: Bool { actions.answering.contains(row.sessionID) }

    @ViewBuilder private var rows: some View {
        switch asked {
        case let .gate(id, yesKey):
            let spent = mark?.question == id
            answer(key: yesKey, label: "Yes", picked: spent && mark?.picked == "yes", spent: spent) {
                send(.answer(session, gate: .yes, id: id), words: "Yes", mark: PanelAnswerMark(question: id, steps: 1, picked: "yes"))
            }
            answer(key: "esc", label: "No", picked: spent && mark?.picked == "no", spent: spent) {
                send(.answer(session, gate: .no, id: id), words: "No", mark: PanelAnswerMark(question: id, steps: 1, picked: "no"))
            }
        case let .pick(options, first, step):
            let spent = step == .lone && mark != nil
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                answer(key: String(index + 1), label: label, picked: spent && mark?.picked == String(index + 1), spent: spent) {
                    guard let option = PanelOption(index + 1) else { return }
                    send(.answer(session, pick: option, question: first, step: step), words: "\(index + 1) · \(label)",
                         mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: String(index + 1)))
                }
            }
        case let .ticks(options, first, step, next):
            let spent = step == .lone && mark != nil
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                tick(index + 1, label: label, spent: spent)
            }
            let picks = PanelTicks(ticks)
            answer(key: nil, label: next ? "Next" : "Submit", picked: spent, spent: spent || picks == nil) {
                guard let picks else { return }
                send(.answer(session, ticks: picks, question: first, step: step),
                     words: picks.numbers.map(String.init).joined(separator: ", "),
                     mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: "ticks"))
            }
        case let .submit(first):
            let spent = mark.map { $0.steps > 0 && $0.picked == "submit" } ?? false
            Text("Ready to submit your answers?").panelFont(11).foregroundStyle(ink.blockedText)
            answer(key: "1", label: "Submit answers", picked: spent, spent: spent) {
                send(.submit(session, question: first), words: "Submit answers",
                     mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: "submit"))
            }
        case let .shown(options):
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                HStack(spacing: 10) {
                    Text(String(index + 1)).font(.body.monospacedDigit().weight(.semibold)).foregroundStyle(ink.blockedText)
                        .frame(minWidth: 28)
                    Text(label).font(.body).foregroundStyle(ink.fg)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 14)
                .frame(minHeight: 44)
                .accessibilityElement(children: .combine)
            }
            Text("Answer this one in its pane on the Mac.").font(.footnote).foregroundStyle(ink.dim)
        }
    }

    private func send(_ request: PanelRequest<PanelDone>, words: String, mark: PanelAnswerMark) {
        let session = row.sessionID
        actions.answer(request, session: session, subject: row.label, words: words, mark: mark)
    }

    private func answer(key: String?, label: String, picked: Bool, spent: Bool,
                        _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 10) {
                if let key {
                    Text(key).font(.body.monospacedDigit().weight(.semibold)).foregroundStyle(ink.blockedText)
                        .frame(minWidth: 28)
                }
                Text(label).font(.body.weight(.medium)).foregroundStyle(ink.fg)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                if picked { Image(systemName: "checkmark").foregroundStyle(ink.blockedText).accessibilityHidden(true) }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .frame(minHeight: 52)
            .background(ink.blockedText.opacity(picked ? 0.28 : 0.14), in: .rect(cornerRadius: 14))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(spent || sending)
        .opacity(spent && !picked ? 0.5 : 1)
        .accessibilityLabel(label)
        .accessibilityValue(picked ? "Sent" : "")
        .accessibilityIdentifier("tray.answer")
    }

    private func tick(_ number: Int, label: String, spent: Bool) -> some View {
        let on = ticks.contains(number)
        return Button {
            if on { ticks.remove(number) } else { ticks.insert(number) }
        } label: {
            HStack(spacing: 10) {
                Image(systemName: on ? "checkmark.square.fill" : "square").foregroundStyle(ink.blockedText)
                    .frame(minWidth: 28)
                Text(label).font(.body.weight(.medium)).foregroundStyle(ink.fg)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .frame(minHeight: 52)
            .background(ink.blockedText.opacity(0.14), in: .rect(cornerRadius: 14))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(spent || sending)
        .accessibilityLabel(label)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("tray.tick")
    }
}

/// Text for a card's agent, sent as its next input with Enter, as page.html types a command.
struct PanelReplyField: View {
    let row: PanelRow
    let session: PanelSessionID
    let ink: PanelInk
    let actions: PanelActions
    @State private var text = ""
    @FocusState private var focused: Bool
    @ScaledMetric(relativeTo: .body) private var sendSide: CGFloat = 48

    var body: some View {
        HStack(alignment: .bottom, spacing: 8) {
            TextField("Reply to \(row.label)", text: $text, axis: .vertical)
                .lineLimit(1...4)
                .focused($focused)
                .foregroundStyle(ink.fg)
                .accessibilityIdentifier("tray.reply")
                .padding(.horizontal, 14)
                .padding(.vertical, 11)
                .frame(minHeight: 48)
                .background(ink.card, in: .rect(cornerRadius: 14))
                .overlay { RoundedRectangle(cornerRadius: 14).strokeBorder(ink.rule, lineWidth: 1) }
                // The whole box takes the tap, not the line of text inside it.
                .contentShape(.rect)
                .onTapGesture { focused = true }
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("tray.replyBox")
            Button(action: send) {
                Image(systemName: "arrow.up").font(.body.weight(.bold)).foregroundStyle(ink.accentInk)
                    .frame(width: max(48, sendSide), height: max(48, sendSide))
                    .background(Color.panelOrange, in: .rect(cornerRadius: 14))
            }
            .buttonStyle(.plain)
            .disabled(PanelPrompt(text) == nil)
            .accessibilityLabel("Send")
            .accessibilityIdentifier("tray.send")
        }
    }

    private func send() {
        guard let prompt = PanelPrompt(text + "\n") else { return }
        actions.send(.prompt(session, text: prompt), subject: row.label, action: "Reply")
        text = ""
        focused = false
    }
}

// MARK: - Tiles

/// One action as a tile: its glyph over its words.
struct PanelTile: View {
    let tile: PanelTileAction
    let ink: PanelInk
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            PanelTileFace(tile: tile, words: tile.title, caption: nil, ink: ink)
                .background(ink.card, in: .rect(cornerRadius: 14))
                .overlay { RoundedRectangle(cornerRadius: 14).strokeBorder(ink.rule, lineWidth: 1) }
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tile.title)
        .accessibilityHint(tile.hint)
        .accessibilityIdentifier("tray.tile")
    }
}

/// A destructive action, held to confirm: the bar along its foot fills while it is held, and letting go first keeps
/// everything as it was. VoiceOver and Switch Control confirm it with a named action that says the same consequence.
struct PanelHoldTile: View {
    let tile: PanelTileAction
    let ink: PanelInk
    let confirm: () -> Void
    @State private var holding = false
    @State private var confirmed = 0
    @Environment(\.panelHeldTile) private var heldInCapture

    static let hold: Double = 1.0

    var body: some View {
        face.onAppear { if heldInCapture == tile.title { holding = true } }
    }

    private var face: some View {
        PanelTileFace(tile: tile, words: holding ? "Keep holding" : tile.title,
                      caption: holding ? tile.hint : "hold", ink: ink, bar: holding)
            .background(ink.alert.opacity(holding ? 0.18 : 0.1), in: .rect(cornerRadius: 14))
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

/// A tile's glyph, words and caption, with room kept at its foot for a hold's bar so neither ever covers the words.
private struct PanelTileFace: View {
    let tile: PanelTileAction
    let words: String
    let caption: String?
    let ink: PanelInk
    var bar = false
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(spacing: 6) {
            Image(systemName: tile.symbol).font(.title3).accessibilityHidden(true)
            // Beside each other, every tile keeps two lines for its words, so a row of tiles is one height whichever
            // wraps; at Accessibility sizes each tile has the row to itself and takes the lines its words need.
            Text(words).font(.footnote.weight(.medium)).multilineTextAlignment(.center)
                .lineLimit(typeSize.isAccessibilitySize ? 4 : 2, reservesSpace: !typeSize.isAccessibilitySize)
                .fixedSize(horizontal: false, vertical: true)
            if let caption {
                Text(caption).font(.caption2).foregroundStyle(ink.dim).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if tile.destructive {
                // The bar's own strip: the words above it never reach the tile's foot.
                GeometryReader { proxy in
                    Capsule().fill(ink.alert.opacity(0.2))
                        .overlay(alignment: .leading) {
                            Capsule().fill(ink.alert).frame(width: bar ? proxy.size.width : 0)
                                .animation(bar ? .linear(duration: PanelHoldTile.hold) : .easeOut(duration: 0.15),
                                           value: bar)
                        }
                }
                .frame(height: 4)
                .padding(.top, 2)
            }
        }
        .foregroundStyle(tile.destructive ? ink.alert : ink.fg)
        .padding(.horizontal, 8)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 78)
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
            Text("\(toast.subject) · \(toast.outcome?.text ?? "sending \(toast.action)")")
                .font(.subheadline.weight(.medium))
                .foregroundStyle(ink.fg)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("toast.text")
            if canRetry {
                Button(action: retry) {
                    Text("Retry").font(.subheadline.weight(.semibold)).foregroundStyle(Color.panelOrange)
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
        case .declined?: Image(systemName: "hand.raised.fill").foregroundStyle(ink.warn).accessibilityHidden(true)
        case .notSent?: Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(ink.alert).accessibilityHidden(true)
        case .unknown?: Image(systemName: "questionmark.circle.fill").foregroundStyle(ink.warn).accessibilityHidden(true)
        }
    }
}
