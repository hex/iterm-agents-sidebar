// ABOUTME: What a session card and the list of cards show, worked out from a /live frame: a card's face, the list's
// ABOUTME: attention buckets, the answers and children under a card, its provider mark, and the Limits sentence.
import Foundation

/// A card's face, by the row's state, as page.html picks the word on a full card.
public enum CardFace: Equatable, Sendable {
    /// Waiting on you, with for how long when the Mac says since when.
    case waiting(String?)
    case working, long(String), done, idle, exited, noReport

    public init?(_ row: PanelRow, now: Double) {
        switch row.state {
        case .blocked?: self = .waiting(row.blockedSince.map { PanelWords.duration(now - $0) })
        case .working?:
            if let since = row.workingSince, now - since >= 20 * 60 {
                self = .long(PanelWords.duration(now - since))
            } else {
                self = .working
            }
        // A turn that failed is not done, seen or not.
        case .idle?: self = row.unseen && row.failedTurn == nil ? .done : .idle
        case .exited?: self = .exited
        case .unknown?: self = .noReport
        case nil: return nil
        }
    }

    /// The face's word, as a state chip says it.
    public var word: String {
        switch self {
        case let .waiting(figure): figure.map { "Waiting \($0)" } ?? "Waiting"
        case .working: "Working"
        case let .long(figure): "Long \(figure)"
        case .done: "Done"
        case .idle: "Idle"
        case .exited: "Exited"
        case .noReport: "No report"
        }
    }

    public var waits: Bool {
        if case .waiting = self { true } else { false }
    }

    /// A resting card: its estimate is of a turn that ended, and its name is grey.
    public var resting: Bool {
        switch self {
        case .done, .idle, .exited: true
        default: false
        }
    }
}

/// A lead row and the teammates nested under it, as one card.
public struct PanelCardRows: Identifiable, Equatable, Sendable {
    public let lead: PanelRow
    public let teammates: [PanelRow]
    /// The teammates under it the app could not read; one that waits on you still holds the card in Needs you.
    public let unreadableMates: [PanelUnreadableRow]
    /// The lead's own row when the app could not read it: the lead is then only what reads of it, a waiting row with
    /// its session id and label, and the card says the phone can't read what it asks.
    public let unreadableLead: PanelUnreadableRow?
    /// The name of the session whose worktree this one runs in, while the frame has its card.
    public let worktreeOf: String?
    /// What the Mac says of a task or a hand-off between this card and another.
    public let handOff: String?
    /// The session it is linked with, by the name its card has.
    public let linkedWith: String?
    public var id: String { lead.sessionID }

    /// What the card's sessions listen on, its teammates' too, by port.
    public var ports: [PanelPort] {
        ([lead] + teammates).flatMap(\.ports).sorted {
            ($0.listener.port, $0.listener.pid) < ($1.listener.port, $1.listener.pid)
        }
    }

    public init(lead: PanelRow, teammates: [PanelRow], unreadableMates: [PanelUnreadableRow] = [],
                unreadableLead: PanelUnreadableRow? = nil, worktreeOf: String? = nil, handOff: String? = nil,
                linkedWith: String? = nil) {
        self.lead = lead
        self.teammates = teammates
        self.unreadableMates = unreadableMates
        self.unreadableLead = unreadableLead
        self.worktreeOf = worktreeOf
        self.handOff = handOff
        self.linkedWith = linkedWith
    }

    /// A card for a lead the app could not read that says it waits on you, so it heads Needs you as it does on the
    /// Mac. A row with no session id is named by where it stood in its group.
    public init(waiting unread: PanelUnreadableRow, group: String) {
        let id = unread.sessionID ?? "\(group)#\(unread.position)"
        self.init(lead: PanelRow(sessionID: id, depth: 0, label: unread.label ?? unread.sessionID ?? "A session",
                                 state: .blocked, task: nil, model: nil, context: nil, branch: nil, provider: nil),
                  teammates: [], unreadableLead: unread)
    }

    fileprivate func adding(teammate: PanelRow? = nil, unreadable: PanelUnreadableRow? = nil) -> PanelCardRows {
        PanelCardRows(lead: lead, teammates: teammates + [teammate].compactMap { $0 },
                      unreadableMates: unreadableMates + [unreadable].compactMap { $0 }, unreadableLead: unreadableLead)
    }

    /// The card with what the rest of its frame says about it.
    fileprivate func placed(in frame: PanelFrame) -> PanelCardRows {
        PanelCardRows(lead: lead, teammates: teammates, unreadableMates: unreadableMates, unreadableLead: unreadableLead,
                      worktreeOf: lead.work.worktreeOf.flatMap { frame.row($0)?.label },
                      handOff: frame.handOff(on: lead.sessionID),
                      linkedWith: lead.partner.flatMap { frame.row($0)?.label })
    }

    /// The unreadable teammates that say they wait on you.
    public var waitingUnreadableMates: [PanelUnreadableRow] { unreadableMates.filter(\.waiting) }

    /// The teammates waiting on you: each puts who waits and what it asks on the lead's card, as page.html does.
    public var waitingMates: [PanelRow] { teammates.filter { $0.state == .blocked } }

    /// page.html's words for a waiting teammate.
    public static func waitingWords(_ mate: PanelRow) -> String { "\(mate.label) is waiting on you" }

    /// The card's face: its lead's, or Waiting while a teammate waits on you, as page.html's compactState has it, counted
    /// from the longest wait on the card.
    public func face(now: Double) -> CardFace? {
        if waitingMates.isEmpty, waitingUnreadableMates.isEmpty { return CardFace(lead, now: now) }
        return .waiting(waitingSince.map { PanelWords.duration(now - $0) })
    }

    /// Since when the longest wait on the card lasts; nil when the Mac gives none.
    public var waitingSince: Double? {
        ([lead] + waitingMates).filter { $0.state == .blocked }.compactMap(\.blockedSince).min()
    }
}

/// One answer page.html offers under a waiting card: the key or number that answers, and its label.
public struct PanelAnswer: Equatable, Sendable {
    public let key: String
    public let label: String
}

/// The answers page.html offers under a waiting card: a gate's Yes key and esc, or the question's numbered options.
public func panelAnswers(_ row: PanelRow) -> [PanelAnswer] {
    // The Mac would refuse the key: the card says to answer in the pane.
    guard row.work.answerRefusal == nil else { return [] }
    let provider = row.provider ?? "claude"
    switch row.question {
    case let .gate(_, _, id, _)? where id != nil:
        let yes: [String: String] = ["claude": "1", "openai": "y"]
        guard let key = yes[provider] else { return [] }
        return [PanelAnswer(key: key, label: "Yes"), PanelAnswer(key: "esc", label: "No")]
    case let .choice(_, options, _, _, _, _, _)? where ["claude", "openai"].contains(provider):
        return options.enumerated().map { PanelAnswer(key: String($0.offset + 1), label: $0.element) }
    default:
        return []
    }
}

/// The provider's mark in a card's corner.
public enum PanelProviderMark: Equatable, Sendable {
    case claude, openai, omp

    public static func of(_ row: PanelRow) -> PanelProviderMark? {
        // The daemon names every provider but Claude, its default; a row with neither a provider nor a state is a
        // shell, which has none.
        if row.provider == nil, row.state == nil { return nil }
        return switch row.provider ?? "claude" {
        case "claude": .claude
        case "openai": .openai
        case "omp": .omp
        default: nil
        }
    }
}

/// One line under a card: a subagent or a teammate.
public struct PanelChild: Equatable, Sendable {
    public enum Kind: Equatable, Sendable {
        case subagent(Run)
        case teammate(PanelState?)
    }

    /// How a subagent stands. A Codex job that failed or was cancelled ended without finishing, and says which.
    public enum Run: Equatable, Sendable {
        case running, finished, failed(String)
    }

    public let name: String
    public let model: String?
    /// How long it has run, or ran.
    public let ran: String?
    public let kind: Kind
    /// A teammate's own session, whose tray its line opens; nil for a subagent, which has none.
    public let session: String?
    /// The colour a teammate gave its session.
    public let colour: PanelSessionColour?
    /// How deep a subagent sits under the session's own.
    public let depth: Int
    /// What an omp subagent says of itself: its context once it passes the card's threshold, its cost, and while it runs
    /// what it does.
    public let context: Double?
    public let cost: String?
    public let doing: String?

    public init(name: String, model: String?, ran: String?, kind: Kind, session: String? = nil,
                colour: PanelSessionColour? = nil, depth: Int = 0, context: Double? = nil, cost: String? = nil,
                doing: String? = nil) {
        self.name = name
        self.model = model
        self.ran = ran
        self.kind = kind
        self.session = session
        self.colour = colour
        self.depth = depth
        self.context = context
        self.cost = cost
        self.doing = doing
    }

    public var finished: Bool {
        switch kind {
        case let .subagent(run): run == .finished
        case let .teammate(state): state != .working && state != .blocked
        }
    }
}

extension PanelCardRows {
    /// The subagents (running and finished, only with show_agents on) and the teammates (always: they are sessions
    /// of their own), each with how long it has run, a teammate with its state.
    public func children(settings: PanelCardSettings, now: Double) -> [PanelChild] {
        let model = { (text: String?) in settings.showModel ? text : nil }
        let subagents = !settings.showAgents ? [] : lead.subagents.map { sub in
            PanelChild(name: sub.title, model: model(sub.model),
                       ran: sub.since.map { PanelWords.forHumans((sub.ended ?? now) - $0) }, kind: .subagent(sub.run),
                       depth: sub.depth, context: sub.context.flatMap { $0 >= settings.contextThreshold ? $0 : nil },
                       cost: sub.cost.flatMap { $0 > 0 ? PanelWords.dollars($0) : nil },
                       doing: settings.showTask && sub.ended == nil ? sub.doing : nil)
        }
        let mates = teammates.map { mate in
            PanelChild(name: mate.label, model: model(mate.model),
                       ran: mate.state == .working ? mate.workingSince.map { PanelWords.forHumans(now - $0) } : nil,
                       kind: .teammate(mate.state), session: mate.sessionID, colour: mate.facts.colour)
        }
        return subagents + mates
    }

    /// page.html's FOLD_FINISHED_OVER: past this many finished subagents a card counts them on one line.
    private static let finishedInSight = 3

    /// The children a card lists, and how many finished subagents it counts instead. One that failed stays listed.
    public func childLines(settings: PanelCardSettings, now: Double) -> (shown: [PanelChild], folded: Int) {
        let all = children(settings: settings, now: now)
        let finished = all.filter { $0.kind == .subagent(.finished) }.count
        guard finished > Self.finishedInSight else { return (all, 0) }
        return (all.filter { $0.kind != .subagent(.finished) }, finished)
    }
}

private extension PanelSubagent {
    /// A Codex job by its kind, any other subagent by the name it was given, else its type.
    var title: String { provider == "codex" ? "Codex \(type ?? "job")" : name ?? type ?? "subagent" }

    var run: PanelChild.Run {
        guard ended != nil else { return .running }
        if provider == "codex", let phase, ["failed", "cancelled"].contains(phase) { return .failed(phase) }
        return .finished
    }
}

extension PanelRow {
    /// What its last turn failed on, as the card says it while the session rests.
    public var failedTurn: String? {
        state == .idle ? stopError.map { "Turn failed: \($0)" } : nil
    }
    /// Why a session on another machine can't be answered here, or that it asks something its Mac could not read.
    public var answerElsewhere: String? {
        guard state == .blocked, host != nil else { return nil }
        guard question != nil else { return "A question is waiting in the pane" }
        return work.answerRefusal.map { "Answer in the pane: \($0)" }
    }

    /// What a card without a report of the session's own says it is on: the agent's name for it, then what it does now.
    public var standIn: PanelTask? {
        guard task == nil, work.topic != nil || work.doing != nil else { return nil }
        return PanelTask(title: work.topic ?? work.doing, activity: work.topic == nil ? nil : work.doing, percent: nil, done: nil,
                         isLive: true)
    }

    /// Its report as the card shows it. Codex's own name for a conversation is what its status line shows, so a Codex
    /// card has it too.
    public var shownTask: PanelTask? {
        guard let task else { return standIn }
        guard provider == "openai", let topic = work.topic else { return task }
        return PanelTask(title: topic, activity: task.activity, percent: task.percent, done: task.done,
                         reportedAt: task.reportedAt)
    }

    /// The Mac resumes an exited session only where it says it can.
    public var offersResume: Bool { state == .exited && resumable }
    /// Its project's commands as a resting card shows them. A working card shows none: what a tap types would wait
    /// behind its turn.
    public func cardCommands(_ place: PanelProjectCommandsPlace) -> [PanelCommand] {
        state == .idle && [.card, .both].contains(place) ? commands : []
    }

    /// Its project's commands as its menu lists them.
    public func menuCommands(_ place: PanelProjectCommandsPlace) -> [PanelCommand] {
        [.menu, .both].contains(place) ? commands : []
    }
}

/// The frame's cards in the attention order: what needs you, what finished unseen, what works, what rests, then any
/// rows with no state. As the daemon's placement does, every state but working rests, a session with no report and an
/// exited one too.
public struct PanelBuckets: Sendable {
    /// Agent cards matching the words, before the state chip narrows the list.
    public let counts: [PanelFindChip: Int]
    public let filtering: Bool
    public struct Section: Equatable, Sendable {
        public let word: String
        public let cards: [PanelCardRows]
    }

    public let sections: [Section]
    /// The rows the app could not read, every group's, each with why.
    public let unreadable: [PanelUnreadableRow]

    public init(_ frame: PanelFrame, now: Double, text: String = "", chip: PanelFindChip = .all,
                holding: PanelCardRows? = nil) {
        let words = text.lowercased().split(whereSeparator: \.isWhitespace).map(String.init)
        filtering = !words.isEmpty || chip != .all
        // With the Mac's Lift its card first off, a finish you have not seen rests with the others.
        let finishedFirst = (frame.cardSettings ?? .panelDefaults).finishedFirst
        var counts = Dictionary(uniqueKeysWithValues: PanelFindChip.allCases.map { ($0, 0) })
        var waiting: [PanelCardRows] = [], finished: [PanelCardRows] = []
        var working: [PanelCardRows] = [], resting: [PanelCardRows] = []
        var stateless: [(group: String, card: PanelCardRows)] = []
        var groups = frame.groups
        if holding != nil, !groups.contains(where: { $0.name == "AGENTS" }) {
            groups.append(PanelGroup(name: "AGENTS", rows: []))
        }
        for group in groups {
            // A teammate (depth 1) belongs to the lead row above it. A row that could not be read stays with that
            // card when its depth reads as a teammate's. A lead that could not be read and says it waits on you is a
            // card of its own, its teammates under it; any other ends the card, since the teammates under it may be
            // the unread row's.
            let unread = Dictionary(uniqueKeysWithValues: group.unreadable.map { ($0.position, $0) })
            var cards: [PanelCardRows] = []
            var position = 0
            var open = false
            func skipUnread() {
                while let row = unread[position] {
                    if let depth = row.depth, depth > 0, open, let card = cards.popLast() {
                        cards.append(card.adding(unreadable: row))
                    } else if row.depth == 0, row.waiting {
                        cards.append(PanelCardRows(waiting: row, group: group.name))
                        open = true
                    } else {
                        open = false
                    }
                    position += 1
                }
            }
            for row in group.rows {
                skipUnread()
                if row.depth > 0, open, let card = cards.popLast() {
                    cards.append(card.adding(teammate: row))
                } else {
                    cards.append(PanelCardRows(lead: row, teammates: []))
                    open = true
                }
                position += 1
            }
            skipUnread()
            // Keep the answering card in its waiting bucket while the pick pulses, even if its session closes.
            if let holding, group.name == "AGENTS", !cards.contains(where: { $0.id == holding.id }) {
                cards.append(holding)
            }
            for current in cards {
                let card: PanelCardRows
                if let holding, holding.id == current.id {
                    guard group.name == "AGENTS" else { continue }
                    card = holding
                } else {
                    card = current.placed(in: frame)
                }
                guard words.isEmpty || card.matches(words) else { continue }
                // A lead whose teammate waits on you waits with it.
                let face = card.face(now: now)
                if group.name == "AGENTS" {
                    counts[.all, default: 0] += 1
                    let bucket = PanelFindChip(face)
                    if let bucket { counts[bucket, default: 0] += 1 }
                    guard chip == .all || chip == bucket else { continue }
                } else if chip != .all {
                    continue
                }
                switch face {
                case .waiting?: waiting.append(card)
                case .working?, .long?: working.append(card)
                case nil: stateless.append((group.name, card))
                default: if card.lead.unseen, finishedFirst { finished.append(card) } else { resting.append(card) }
                }
            }
        }
        // The longest wait first, as page.html's queue; one the Mac gives no time for goes last.
        let line = waiting.enumerated().sorted {
            ($0.element.waitingSince ?? .infinity, $0.offset) < ($1.element.waitingSince ?? .infinity, $1.offset)
        }.map(\.element)
        var sections = [Section(word: "Needs you", cards: line), Section(word: "Done", cards: finished),
                        Section(word: "Working", cards: working), Section(word: "Resting", cards: resting)]
        for name in stateless.map(\.group).reduce(into: [String](), { if !$0.contains($1) { $0.append($1) } }) {
            sections.append(Section(word: name.capitalized, cards: stateless.filter { $0.group == name }.map(\.card)))
        }
        self.counts = counts
        self.sections = sections.filter { !$0.cards.isEmpty }
        unreadable = frame.groups.flatMap(\.unreadable)
    }

    public var isEmpty: Bool { sections.isEmpty }

    /// How many cards stand under Needs you.
    public var waiting: Int { sections.first { $0.word == "Needs you" }?.cards.count ?? 0 }

    /// The card the settings' preview draws: the first that shows its own report, which a card that asks does not;
    /// without one, the first card.
    public var previewCard: PanelCardRows? {
        let cards = sections.flatMap(\.cards)
        return cards.first { $0.lead.state != .blocked && $0.lead.task?.title != nil } ?? cards.first
    }

    /// Counts follow the search words, before the state filter, just like the Filter menu.
    public var summary: String {
        let total = counts[.all, default: 0]
        let waiting = counts[.blocked, default: 0]
        let sessions = total == 1 ? "1 session" : "\(total) sessions"
        guard waiting > 0 else { return sessions }
        return sessions + (waiting == 1 ? " · 1 needs you" : " · \(waiting) need you")
    }

    /// Step across section boundaries in visible order. A filtered-out card has no neighbors.
    /// The trays before and after `id`'s: the cards', and from a teammate's its lead and the teammates beside it.
    public func neighbors(of id: String) -> (previous: String?, next: String?) {
        let cards = sections.flatMap(\.cards)
        guard let i = cards.firstIndex(where: { card in card.id == id || card.teammates.contains { $0.sessionID == id } }) else {
            return (nil, nil)
        }
        let after = i + 1 < cards.count ? cards[i + 1].id : nil
        let mates = cards[i].teammates.map(\.sessionID)
        guard cards[i].id != id, let j = mates.firstIndex(of: id) else { return (i > 0 ? cards[i - 1].id : nil, after) }
        return (j > 0 ? mates[j - 1] : cards[i].id, j + 1 < mates.count ? mates[j + 1] : after)
    }

    /// What the tray of `session` shows: its card, or a teammate's own row and the name of the card it is on.
    public func tray(_ session: String) -> (rows: PanelCardRows, teammateOf: String?)? {
        if let card = card(session) { return (card, nil) }
        guard let lead = card(holding: session),
              let mate = lead.teammates.first(where: { $0.sessionID == session }) else { return nil }
        return (PanelCardRows(lead: mate, teammates: []), lead.lead.label)
    }

    public func card(_ id: String) -> PanelCardRows? {
        sections.lazy.flatMap(\.cards).first(where: { $0.id == id })
    }

    /// The card that shows `session`: its own, or the one it is a teammate on.
    public func card(holding session: String) -> PanelCardRows? {
        card(session) ?? sections.lazy.flatMap(\.cards).first { card in
            card.teammates.contains { $0.sessionID == session } || card.unreadableMates.contains { $0.sessionID == session }
        }
    }
}

extension PanelFrame {
    /// The sessions that ask something they did not in `before`, in the frame's order: a second question after the first
    /// is a new one, which the state alone does not show.
    public func asksAnew(since before: PanelFrame) -> [String] {
        func asks(_ frame: PanelFrame) -> [(id: String, question: PanelQuestion?)] {
            frame.groups.flatMap(\.rows).filter { $0.state == .blocked }.map { ($0.sessionID, $0.question) }
        }
        let known = asks(before)
        return asks(self).filter { ask in !known.contains { $0.id == ask.id && $0.question == ask.question } }.map(\.id)
    }
}

public enum PanelFindChip: String, CaseIterable, Sendable {
    case all, blocked, working, idle, exited

    fileprivate init?(_ face: CardFace?) {
        switch face {
        case .waiting: self = .blocked
        case .working, .long: self = .working
        case .idle: self = .idle
        case .exited: self = .exited
        case .done, .noReport, nil: return nil
        }
    }
}

private extension PanelCardRows {
    func matches(_ words: [String]) -> Bool {
        let fields = ([lead] + teammates).flatMap { row in
            [row.label, row.title, row.folderName, row.branch, row.model, row.task?.title]
        }
        let text = (fields.compactMap { $0 } + unreadableMates.compactMap(\.label))
            .joined(separator: "\n").lowercased()
        return words.allSatisfy { text.contains($0) }
    }
}

extension PanelAccount {
    /// Every window the account reports.
    public var windows: [PanelWindow] { [fiveHour, sevenDay].compactMap { $0 } + models }

    /// Whether its card on Limits offers the held Switch, as page.html's account strip does: to a stored account (one
    /// the frame names by id) other than the one sessions run on, whose login was not refused, while one of
    /// `accounts` is active.
    public func offersSwitch(among accounts: [PanelAccount]) -> Bool {
        id != nil && !active && !needsLogin && accounts.contains(where: \.active)
    }
}

/// The list's limit card: whose window it draws, the window, or none when the reading has no running window, and why
/// the account's figures are not current when they are not, as the Limits page says it.
public struct PanelLimitHeadline: Equatable, Sendable {
    public let name: String
    public let codex: Bool
    public let active: Bool
    public let window: PanelWindow?
    public let status: String?

    public init(name: String, codex: Bool, active: Bool, window: PanelWindow?, status: String? = nil) {
        self.name = name
        self.codex = codex
        self.active = active
        self.window = window
        self.status = status
    }

    /// The card as VoiceOver reads it: whose it is, how current, then the window.
    public func spoken(now: Double) -> String {
        let who = codex ? "Codex" : active ? "\(name), active account" : name
        let head = [who, status].compactMap { $0 }.joined(separator: ", ")
        guard let window else { return "\(head), Limits" }
        return "\(head), \(window.label) window \(PanelWords.whole(window.used.rounded()))% used"
            + (window.resetsAt.map { ", " + PanelWords.resetsIn(at: $0, now: now) } ?? "")
    }
}

/// The Limits page's sentence: where the account sessions run on stands, why its figures are not current when they
/// are not, and which other account has room.
public struct PanelLimitSentence: Equatable, Sendable {
    public let standing: String
    public let status: String?
    public let room: String?
}

extension PanelAccount {
    /// Why the account's figures are not current, in page.html's accountStatus words, or nil when they are.
    public func status(zone: TimeZone = .current) -> String? {
        let clock = { (at: Double) in PanelWords.clock(at, in: zone) }
        if needsLogin { return "log in to \(name) again" }
        // The token refresh failed without the server refusing the login, so it tries again.
        if outcome == "refresh_failed" {
            return fetchedAt.map { "as of \(clock($0)), can't refresh its login" } ?? "can't refresh its login"
        }
        guard let fetchedAt else { return outcome == nil ? "reading..." : "no reading yet" }
        if let outcome, outcome != "ok" { return "as of \(clock(fetchedAt))" }
        return nil
    }

    /// The windows that bind for the model families running, as accounts.scoped: the 5-hour and the weekly always,
    /// a model's own only while a session runs it; every one when the models are not known.
    public func windows(for families: Set<String>?) -> [PanelWindow] {
        guard let families else { return windows }
        return [fiveHour, sevenDay].compactMap { $0 } + models.filter { families.contains($0.label.lowercased()) }
    }
}

public enum PanelLimits {
    /// accounts.SWITCH_THRESHOLD: from here an account is no target for a switch, so it has no room to offer.
    public static let fullFrom = 90.0
    /// accounts.POLL_FLOOR_SECONDS: a reading older than this is read again before it counts as room.
    public static let freshFor = 180.0
    /// sidebar.MODEL_HOLD_SECONDS: a finished subagent's model counts this long after it ended.
    public static let modelHold = 600.0

    /// accounts.family: "Fable 5.1" and "claude-fable-5-1" are both "fable".
    public static func family(_ model: String) -> String {
        var name = model.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
        if name.hasPrefix("claude-") { name = String(name.dropFirst("claude-".count)) }
        return name.replacingOccurrences(of: "-", with: " ").split(whereSeparator: \.isWhitespace).first.map(String.init) ?? ""
    }

    /// The model families the frame's Claude sessions and their subagents use, as sidebar.model_use and held_models
    /// count them: a running agent's model, and a finished subagent's for modelHold after it ended. Nil when a
    /// running agent has reported no model and none has, so every window binds; empty when no Claude session runs.
    /// The Mac also holds a model for modelHold after its session stops using it, which a frame does not carry.
    public static func runningModels(_ frame: PanelFrame, now: Double) -> Set<String>? {
        var used = Set<String>()
        var unknown = false
        let claude = { (provider: String?) in provider == nil || provider == "claude" }
        for row in frame.groups.flatMap(\.rows) where row.state != nil && row.state != .exited && claude(row.provider) {
            let agents = [(row.model, nil as Double?)] + row.subagents.filter { claude($0.provider) }.map { ($0.model, $0.ended) }
            for (model, ended) in agents {
                if let model, !model.isEmpty {
                    if now - (ended ?? now) <= modelHold { used.insert(family(model)) }
                } else if ended == nil {
                    unknown = true
                }
            }
        }
        return unknown && used.isEmpty ? nil : used
    }

    /// The windows still running: one whose reset has passed is empty until the next reading says otherwise.
    public static func running(_ windows: [PanelWindow], now: Double) -> [PanelWindow] {
        windows.filter { $0.resetsAt.map { $0 > now } ?? true }
    }

    /// The running window closest to full.
    public static func tightest(_ windows: [PanelWindow], now: Double) -> PanelWindow? {
        running(windows, now: now).max(by: { $0.used < $1.used })
    }

    /// The active account at its tightest running window, else Codex at its own, else the first reading there is.
    public static func headline(_ frame: PanelFrame, now: Double, zone: TimeZone = .current) -> PanelLimitHeadline? {
        let accounts = frame.accounts ?? []
        let account = { (account: PanelAccount) in
            PanelLimitHeadline(name: account.name, codex: false, active: account.active,
                               window: tightest(standing(account.windows, frame), now: now), status: account.status(zone: zone))
        }
        var readings = accounts.filter(\.active).map(account)
        if accounts.isEmpty, let window = tightest(sessionWindows(frame, now: now), now: now) {
            readings.append(PanelLimitHeadline(name: "Claude", codex: false, active: false, window: window))
        }
        if let codex = frame.codex, !codex.meters.isEmpty {
            readings.append(PanelLimitHeadline(name: "Codex", codex: true, active: false,
                                               window: tightest(codex.meters, now: now)))
        }
        readings += accounts.filter { !$0.active }.map(account)
        if readings.isEmpty, let error = frame.switching?.error {
            readings.append(PanelLimitHeadline(name: "Claude", codex: false, active: false, window: nil,
                                               status: "accounts hidden: \(error)"))
        }
        return readings.first(where: { $0.window != nil }) ?? readings.first
    }

    /// The windows that can still tell accounts apart: a model's limit that is full on every account is the same on each
    /// bar and no switch frees it, so the rest speak, unless nothing else is left.
    private static func standing(_ windows: [PanelWindow], _ frame: PanelFrame) -> [PanelWindow] {
        let gone = Set((frame.switching?.exhausted ?? []).map(\.model))
        let rest = windows.filter { !gone.contains($0.label) }
        return rest.isEmpty ? windows : rest
    }

    /// Claude's windows as the sessions' own status lines read them, for a Mac that stores no account: the figures are
    /// the account's on every session, so the highest is the safe one. Each carries the pace its clock has reached.
    public static func sessionWindows(_ frame: PanelFrame, now: Double) -> [PanelWindow] {
        guard (frame.accounts ?? []).isEmpty, frame.switching?.error == nil else { return [] }
        let work = frame.groups.flatMap(\.rows).map(\.work)
        let fiveHour = highest(work.compactMap(\.fiveHour), lasting: 5 * 3600, now: now)
        let weekly = highest(work.compactMap(\.weekly), lasting: 7 * 86400, now: now)
        return [fiveHour, weekly].compactMap { $0 }
    }

    private static func highest(_ read: [PanelWindow], lasting length: Double, now: Double) -> PanelWindow? {
        guard let window = read.max(by: { $0.used < $1.used }) else { return nil }
        let pace: Double? = window.resetsAt.map { reset in
            let run = 1 - (reset - now) / length
            return min(max(run, 0), 1) * 100
        }
        return PanelWindow(label: window.label, used: window.used, resetsAt: window.resetsAt, paceExpected: pace,
                           aheadOfPace: pace.map { window.used > $0 && window.used >= 80 } ?? false)
    }

    public static func sentence(_ frame: PanelFrame, now: Double, zone: TimeZone = .current) -> PanelLimitSentence? {
        guard let account = frame.accounts?.first(where: \.active) else { return nil }
        let status = account.status(zone: zone)
        guard let window = tightest(account.windows, now: now) else {
            return status.map { PanelLimitSentence(standing: "\(account.name): \($0)", status: nil, room: nil) }
        }
        let name = window.label == "Weekly" ? "weekly" : window.label
        let reset = window.resetsAt.map { " It resets in \(PanelWords.untilReset(at: $0, now: now))." } ?? ""
        let standing = "\(account.name) has used \(PanelWords.whole(window.used.rounded()))% of its \(name) window.\(reset)"
        // An account with room, as accounts.switch_decision takes a candidate: another account whose login holds,
        // read at most freshFor ago, whose windows that bind for the models running (accounts.binding) exist, have
        // none whose reset has passed, and sit below the switch threshold. A plan with no 5-hour window has the
        // whole of one.
        let families = runningModels(frame, now: now)
        let roomy = (frame.accounts ?? []).filter { other in
            guard !other.active, !other.needsLogin, let fetched = other.fetchedAt, now - fetched <= freshFor else {
                return false
            }
            let windows = other.windows(for: families)
            return !windows.isEmpty && running(windows, now: now).count == windows.count
                && windows.allSatisfy { $0.used < fullFrom }
        }
        let room = roomy.min(by: { ($0.fiveHour?.used ?? 0) < ($1.fiveHour?.used ?? 0) }).map { other in
            guard let five = other.fiveHour else { return "\(other.name) has room: its plan has no 5-hour window." }
            return "\(other.name) has room: \(PanelWords.whole(five.used.rounded()))% of its 5-hour window used."
        }
        return PanelLimitSentence(standing: standing, status: status, room: room)
    }
}
