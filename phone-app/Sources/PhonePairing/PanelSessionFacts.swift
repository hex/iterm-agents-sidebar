// ABOUTME: The background facts of a session that its Details page lists: how hard it thinks, what it spent and changed,
// ABOUTME: how long it has run, how much of its prompt the cache holds, its colour, its tab's title and its commits.
import Foundation

public struct PanelSessionFacts: Equatable, Sendable {
    /// The model's whole name, its window's size with it, which the card's own leaves out; nil from an agent that names
    /// the model on the card alone.
    public let model: String?
    /// The name the agent gives the session, which the card's own may not be.
    public let sessionName: String?
    /// "low", "medium", "high", "xhigh" or "max", as the agent names it.
    public let effort: String?
    public let thinking: Bool
    public let fast: Bool
    /// The conversation has passed 200k tokens.
    public let beyond200k: Bool
    /// Dollars, as the agent reports them.
    public let cost: Double?
    public let linesAdded: Int
    public let linesRemoved: Int
    /// When its process started, epoch seconds.
    public let startedAt: Double?
    /// When its last turn ended, epoch seconds.
    public let idleSince: Double?
    /// How many of its subagents run now.
    public let agents: Int
    /// How much of the last prompt came from the cache, in percent.
    public let cacheHit: Double?
    /// Until when the cache holds, epoch seconds.
    public let cacheColdAt: Double?
    public let colour: PanelSessionColour?
    /// Its project's commits a day over the last twelve weeks, the last one today; nil while the Mac counts none.
    public let commits: [Int]?

    public init(model: String? = nil, sessionName: String? = nil, effort: String? = nil, thinking: Bool = false, fast: Bool = false, beyond200k: Bool = false,
                cost: Double? = nil, linesAdded: Int = 0, linesRemoved: Int = 0, startedAt: Double? = nil,
                idleSince: Double? = nil, agents: Int = 0,
                cacheHit: Double? = nil, cacheColdAt: Double? = nil, colour: PanelSessionColour? = nil, commits: [Int]? = nil) {
        self.model = model
        self.sessionName = sessionName
        self.effort = effort
        self.thinking = thinking
        self.fast = fast
        self.beyond200k = beyond200k
        self.cost = cost
        self.linesAdded = linesAdded
        self.linesRemoved = linesRemoved
        self.startedAt = startedAt
        self.idleSince = idleSince
        self.agents = agents
        self.cacheHit = cacheHit
        self.cacheColdAt = cacheColdAt
        self.colour = colour
        self.commits = commits
    }
}

/// The colours Claude Code gives a session, as page.html's SESSION_COLOURS.
public enum PanelSessionColour: String, CaseIterable, Sendable {
    case red, orange, yellow, green, cyan, blue, purple, pink

    public var hex: UInt32 {
        switch self {
        case .red: 0xd64545
        case .orange: 0xd97706
        case .yellow: 0xca9a04
        case .green: 0x3f9142
        case .cyan: 0x0e9494
        case .blue: 0x3b74d6
        case .purple: 0x8250c4
        case .pink: 0xc4508f
        }
    }
}

/// A line of the Details page.
public struct PanelDetail: Equatable, Sendable {
    public let name: String
    public let value: String

    public init(name: String, value: String) {
        self.name = name
        self.value = value
    }
}

extension PanelRow {
    /// The name of the folder its session stands in, nil while the Mac has not read the path.
    var folderName: String? { path?.split(separator: "/").last.map(String.init) }

    /// What the Details page lists, a fact the Mac does not have taking no line.
    public func details(now: Double) -> [PanelDetail] {
        var lines: [PanelDetail] = []
        func add(_ name: String, _ value: String?) {
            if let value, !value.isEmpty { lines.append(PanelDetail(name: name, value: value)) }
        }
        if facts.sessionName != label { add("Session name", facts.sessionName) }
        add("Model", facts.model ?? model)
        add("Effort", effortWords)
        add("Cost", facts.cost.map(PanelWords.dollars))
        if facts.linesAdded > 0 || facts.linesRemoved > 0 {
            add("Lines", "+\(Self.grouped(facts.linesAdded)) −\(Self.grouped(facts.linesRemoved))")
        }
        add("Up", facts.startedAt.map { PanelWords.forHumans(now - $0) })
        // Only a session that itself reads Idle: a turn that ended unseen reads Done, unless it failed.
        if CardFace(self, now: now) == .idle { add("Idle", facts.idleSince.map { PanelWords.forHumans(now - $0) }) }
        if facts.agents > 0 { add("Agents", "\(facts.agents) running") }
        add("Prompt cache", facts.cacheHit.map { hit in
            let holds = facts.cacheColdAt.map { $0 > now ? ", warm for \(PanelWords.untilReset(at: $0, now: now))" : ", cold" } ?? ""
            return "\(PanelWords.whole(hit.rounded()))%\(holds)"
        })
        if facts.beyond200k { add("Conversation", "Past 200k tokens") }
        add("Folder", path)
        add("Branch", branch)
        add("Tab title", title)
        return lines
    }

    /// The Details row's figure in the tray: what it spent and how long it has run.
    public func detailsFigure(now: Double) -> String {
        [facts.cost.map(PanelWords.dollars), facts.startedAt.map { PanelWords.reportAge(since: $0, now: now) }]
            .compactMap { $0 }.joined(separator: " · ")
    }

    /// "Extra high, thinking, fast".
    private var effortWords: String? {
        let effort = facts.effort.map { $0 == "xhigh" ? "extra high" : $0 }
        let words = [effort, facts.thinking ? "thinking" : nil, facts.fast ? "fast" : nil].compactMap { $0 }
        guard let first = words.first else { return nil }
        return ([first.prefix(1).uppercased() + first.dropFirst()] + words.dropFirst()).joined(separator: ", ")
    }

    private static func grouped(_ count: Int) -> String { count.formatted(.number.locale(Locale(identifier: "en_US"))) }
}

/// The commits of twelve weeks as a grid: a column a week from Sunday, a square a day.
public struct PanelCommitGrid: Equatable, Sendable {
    /// Week by week, each of seven days: nil for a day outside the twelve weeks.
    public let weeks: [[Int?]]
    public let total: Int

    /// `counts` end on the day of `today`.
    public init(_ counts: [Int], today: Date, calendar: Calendar) {
        let last = calendar.component(.weekday, from: today) - 1
        let lead = ((last - (counts.count - 1)) % 7 + 7) % 7
        var days: [Int?] = Array(repeating: nil, count: lead) + counts
        days += Array(repeating: nil, count: (7 - days.count % 7) % 7)
        weeks = stride(from: 0, to: days.count, by: 7).map { Array(days[$0..<$0 + 7]) }
        total = counts.reduce(0, +)
    }

    /// How dark a day's square is, 0 to 4: fixed steps, so two cards compare (page.html's COMMIT_STEPS).
    public static func level(_ count: Int) -> Int { count == 0 ? 0 : 1 + [5, 15, 40].filter { count >= $0 }.count }
}
