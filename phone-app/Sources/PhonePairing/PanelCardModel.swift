// ABOUTME: What a session card and the list of cards show, worked out from a /live frame: a card's face, the list's
// ABOUTME: attention buckets, the answers and children under a card, its provider mark, and the Limits sentence.
import Foundation

/// A card's face, by the row's state, as page.html picks the word on a full card.
public enum CardFace: Equatable, Sendable {
    case waiting, working, long(String), done, idle, exited, noReport

    public init?(_ row: PanelRow, now: Double) {
        switch row.state {
        case .blocked?: self = .waiting
        case .working?:
            if let since = row.workingSince, now - since >= 20 * 60 {
                self = .long(PanelWords.duration(now - since))
            } else {
                self = .working
            }
        case .idle?: self = row.unseen ? .done : .idle
        case .exited?: self = .exited
        case .unknown?: self = .noReport
        case nil: return nil
        }
    }

    /// The face's word, as a state chip says it.
    public var word: String {
        switch self {
        case .waiting: "Waiting"
        case .working: "Working"
        case let .long(figure): "Long \(figure)"
        case .done: "Done"
        case .idle: "Idle"
        case .exited: "Exited"
        case .noReport: "No report"
        }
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
    public var id: String { lead.sessionID }

    public init(lead: PanelRow, teammates: [PanelRow], unreadableMates: [PanelUnreadableRow] = [],
                unreadableLead: PanelUnreadableRow? = nil) {
        self.lead = lead
        self.teammates = teammates
        self.unreadableMates = unreadableMates
        self.unreadableLead = unreadableLead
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

    /// The unreadable teammates that say they wait on you.
    public var waitingUnreadableMates: [PanelUnreadableRow] { unreadableMates.filter(\.waiting) }

    /// The teammates waiting on you: each puts who waits and what it asks on the lead's card, as page.html does.
    public var waitingMates: [PanelRow] { teammates.filter { $0.state == .blocked } }

    /// page.html's words for a waiting teammate.
    public static func waitingWords(_ mate: PanelRow) -> String { "\(mate.label) is waiting on you" }

    /// The card's face: its lead's, or Waiting while a teammate waits on you, as page.html's compactState has it.
    public func face(now: Double) -> CardFace? {
        waitingMates.isEmpty && waitingUnreadableMates.isEmpty ? CardFace(lead, now: now) : .waiting
    }
}

/// One answer page.html offers under a waiting card: the key or number that answers, and its label.
public struct PanelAnswer: Equatable, Sendable {
    public let key: String
    public let label: String
}

/// The answers page.html offers under a waiting card: a gate's Yes key and esc, or the question's numbered options.
public func panelAnswers(_ row: PanelRow) -> [PanelAnswer] {
    let provider = row.provider ?? "claude"
    switch row.question {
    case let .gate(_, _, id)? where id != nil:
        let yes: [String: String] = ["claude": "1", "openai": "y"]
        guard let key = yes[provider] else { return [] }
        return [PanelAnswer(key: key, label: "Yes"), PanelAnswer(key: "esc", label: "No")]
    case let .choice(_, options, _, _, _, _)? where ["claude", "openai"].contains(provider):
        return options.enumerated().map { PanelAnswer(key: String($0.offset + 1), label: $0.element) }
    default:
        return []
    }
}

/// The provider's mark in a card's corner.
public enum PanelProviderMark: Equatable, Sendable {
    case claude, openai

    public static func of(_ row: PanelRow) -> PanelProviderMark? {
        // The daemon names every provider but Claude, its default; a row with neither a provider nor a state is a
        // shell, which has none.
        if row.provider == nil, row.state == nil { return nil }
        return switch row.provider ?? "claude" {
        case "claude": .claude
        case "openai": .openai
        default: nil
        }
    }
}

/// One line under a card: a subagent or a teammate.
public struct PanelChild: Equatable, Sendable {
    public enum Kind: Equatable, Sendable {
        case subagent(finished: Bool)
        case teammate(PanelState?)
    }

    public let name: String
    public let model: String?
    /// How long it has run, or ran.
    public let ran: String?
    public let kind: Kind

    public init(name: String, model: String?, ran: String?, kind: Kind) {
        self.name = name
        self.model = model
        self.ran = ran
        self.kind = kind
    }

    public var finished: Bool {
        switch kind {
        case let .subagent(finished): finished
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
            PanelChild(name: sub.name ?? sub.type ?? "subagent", model: model(sub.model),
                       ran: sub.since.map { PanelWords.forHumans((sub.ended ?? now) - $0) },
                       kind: .subagent(finished: sub.ended != nil))
        }
        let mates = teammates.map { mate in
            PanelChild(name: mate.label, model: model(mate.model),
                       ran: mate.state == .working ? mate.workingSince.map { PanelWords.forHumans(now - $0) } : nil,
                       kind: .teammate(mate.state))
        }
        return subagents + mates
    }
}

/// The frame's cards in the attention order: what needs you, what works, what rests, then any rows with no state.
/// As the daemon's placement does, every state but working rests, a session with no report and an exited one too.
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

    public init(_ frame: PanelFrame, now: Double, text: String = "", chip: PanelFindChip = .all) {
        let words = text.lowercased().split(whereSeparator: \.isWhitespace).map(String.init)
        filtering = !words.isEmpty || chip != .all
        var counts = Dictionary(uniqueKeysWithValues: PanelFindChip.allCases.map { ($0, 0) })
        var waiting: [PanelCardRows] = [], working: [PanelCardRows] = [], resting: [PanelCardRows] = []
        var stateless: [(group: String, card: PanelCardRows)] = []
        for group in frame.groups {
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
            for card in cards {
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
                default: resting.append(card)
                }
            }
        }
        var sections = [Section(word: "Needs you", cards: waiting), Section(word: "Working", cards: working),
                        Section(word: "Resting", cards: resting)]
        for name in stateless.map(\.group).reduce(into: [String](), { if !$0.contains($1) { $0.append($1) } }) {
            sections.append(Section(word: name.capitalized, cards: stateless.filter { $0.group == name }.map(\.card)))
        }
        self.counts = counts
        self.sections = sections.filter { !$0.cards.isEmpty }
        unreadable = frame.groups.flatMap(\.unreadable)
    }

    public var isEmpty: Bool { sections.isEmpty }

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
    public func neighbors(of id: String) -> (previous: String?, next: String?) {
        let ids = sections.flatMap(\.cards).map(\.id)
        guard let i = ids.firstIndex(of: id) else { return (nil, nil) }
        return (i > 0 ? ids[i - 1] : nil, i + 1 < ids.count ? ids[i + 1] : nil)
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
            [row.label, row.title, row.path, row.branch, row.model, row.task?.title]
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
                               window: tightest(account.windows, now: now), status: account.status(zone: zone))
        }
        var readings = accounts.filter(\.active).map(account)
        if let codex = frame.codex, !codex.meters.isEmpty {
            readings.append(PanelLimitHeadline(name: "Codex", codex: true, active: false,
                                               window: tightest(codex.meters, now: now)))
        }
        readings += accounts.filter { !$0.active }.map(account)
        return readings.first(where: { $0.window != nil }) ?? readings.first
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
