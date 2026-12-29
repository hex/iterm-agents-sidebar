// ABOUTME: The Mac's activity report as the phone shows it: seven days, and what each project did on each of them, summed
// ABOUTME: over the week or for a day alone, with cache reads counted or left out.
import Foundation

/// Tokens as the Mac counts them: what was sent and written anew, and what was read again from the prompt cache.
public struct PanelTokens: Equatable, Sendable {
    public var uncached: Int
    public var cached: Int

    public init(uncached: Int = 0, cached: Int = 0) {
        self.uncached = uncached
        self.cached = cached
    }

    public func count(withCache: Bool) -> Int { withCache ? uncached + cached : uncached }

    static func += (sum: inout PanelTokens, more: PanelTokens) {
        sum.uncached += more.uncached
        sum.cached += more.cached
    }
}

/// What a project did over a day or the week, but its tokens.
public struct PanelProjectFacts: Equatable, Sendable {
    public var sessions: Int
    /// Nil where git does not count them: a folder that is no checkout, or one git failed on.
    public var commits: Int?
    public var added: Int
    public var removed: Int
    public var pullRequests: Int

    public init(sessions: Int = 0, commits: Int? = nil, added: Int = 0, removed: Int = 0, pullRequests: Int = 0) {
        self.sessions = sessions
        self.commits = commits
        self.added = added
        self.removed = removed
        self.pullRequests = pullRequests
    }

    /// "31 sessions · 118 commits · +9.2k −3.1k · 4 PRs", as page.html's activityFacts gives them.
    public var words: String {
        func counted(_ count: Int, _ noun: String) -> String { "\(PanelWords.short(count)) \(count == 1 ? noun : noun + "s")" }
        var parts = [counted(sessions, "session")]
        if let commits { parts.append(counted(commits, "commit")) }
        if added > 0 || removed > 0 { parts.append("+\(PanelWords.short(added)) −\(PanelWords.short(removed))") }
        if pullRequests > 0 { parts.append(counted(pullRequests, "PR")) }
        return parts.joined(separator: " · ")
    }
}

/// A folder's name, and the parents that tell it from another of the same name.
public struct PanelProjectName: Equatable, Sendable {
    /// "client/", or empty.
    public let parents: String
    public let name: String

    public init(parents: String = "", name: String) {
        self.parents = parents
        self.name = name
    }
}

/// What the page shows: the week, or one of its days.
public struct PanelActivitySpan: Equatable, Sendable {
    public struct Project: Equatable, Sendable {
        /// Its folder; nil for the work no folder holds.
        public let path: String?
        public let name: PanelProjectName
        public let tokens: Int
        public let facts: PanelProjectFacts
    }

    /// Prompts typed in Claude Code and turns run in Codex.
    public let prompts: Int
    public let claude: Int
    public let codex: Int
    /// The projects that took tokens, the one that took the most first.
    public let projects: [Project]
    /// The same for the temporary folders.
    public let scratch: [Project]

    public var tokens: Int { claude + codex }

    /// The projects past the rows the page shows.
    public static let rows = 10
    public var rest: [Project] { Array(projects.dropFirst(Self.rows)) }

    /// "1.3k prompts · 84M tokens", which the page puts after the days it covers.
    public var words: String {
        "\(PanelWords.short(prompts)) \(prompts == 1 ? "prompt" : "prompts") · \(PanelWords.short(tokens)) tokens"
    }
}

/// `activity.report`'s days, the earliest first, and its projects.
public struct PanelActivityWeek: Equatable, Sendable {
    public struct Day: Equatable, Sendable {
        public let date: String
        public let prompts: Int
        public let claude: PanelTokens
        public let codex: PanelTokens

        public func tokens(withCache: Bool) -> Int { claude.count(withCache: withCache) + codex.count(withCache: withCache) }
    }

    private struct Project: Equatable, Sendable {
        var scratch: Bool
        /// Day by day, as `days`.
        var tokens: [PanelTokens]
        var facts: [PanelProjectFacts]
        /// A session of two days counts once here, and a commit of a day the report leaves out does not count.
        var week = PanelProjectFacts()
    }

    public let days: [Day]
    /// The logs the Mac could not read in full, so the figures leave out some of what is in them.
    public let unreadLogs: Int
    private let projects: [String?: Project]
    private let names: [String?: PanelProjectName]

    /// The Mac's report; nil when a day or a project lacks a count the phone shows.
    public init?(_ json: Data) {
        guard let report = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any],
              let days = report["days"] as? [[String: Any]], let weeks = report["projects"] as? [[String: Any]],
              let counted = report["commits"] as? [[String: Any]], let unread = report["unread"] as? [[String: Any]]
        else { return nil }
        var commits: [String: [String: Int]] = [:]
        for project in counted {
            guard let path = project["project"] as? String, let byDay = project["days"] as? [String: Any] else { return nil }
            commits[path] = byDay.compactMapValues { whole($0) }
        }
        let dates = days.reversed().compactMap { $0["date"] as? String }
        guard dates.count == days.count else { return nil }
        var projects: [String?: Project] = [:]
        func add(_ row: [String: Any], on day: Int, _ used: PanelTokens, _ facts: PanelProjectFacts) {
            let path = row["project"] as? String
            let byDay = path.flatMap { commits[$0] }
            var project = projects[path] ?? Project(
                scratch: row["scratch"] as? Bool ?? false, tokens: dates.map { _ in PanelTokens() },
                facts: dates.map { date in PanelProjectFacts(commits: byDay.map { $0[date] ?? 0 }) })
            project.tokens[day] += used
            project.facts[day].sessions += facts.sessions
            project.facts[day].added += facts.added
            project.facts[day].removed += facts.removed
            project.facts[day].pullRequests += facts.pullRequests
            projects[path] = project
        }
        var readDays: [Day] = []
        for (index, day) in days.reversed().enumerated() {
            guard let claude = day["claude"] as? [[String: Any]], let codex = day["codex"] as? [[String: Any]] else { return nil }
            var prompts = 0, claudeTokens = PanelTokens(), codexTokens = PanelTokens()
            for row in claude {
                guard let rowPrompts = whole(row["prompts"]), let conversations = whole(row["conversations"]),
                      let lines = row["lines"] as? [String: Any], let added = whole(lines["added"]),
                      let removed = whole(lines["removed"]), let pullRequests = whole(row["prs"]),
                      let tokens = row["tokens"] as? [String: Any], let input = whole(tokens["input"]),
                      let output = whole(tokens["output"]), let written = whole(tokens["cache_write"]),
                      let read = whole(tokens["cache_read"]) else { return nil }
                prompts += rowPrompts
                let used = PanelTokens(uncached: input + output + written, cached: read)
                claudeTokens += used
                add(row, on: index, used, PanelProjectFacts(sessions: conversations, added: added, removed: removed,
                                                            pullRequests: pullRequests))
            }
            for thread in codex {
                guard let turns = whole(thread["turns"]), let rollouts = whole(thread["rollouts"]),
                      let tokens = thread["tokens"] as? [String: Any], let total = whole(tokens["total"]),
                      let read = whole(tokens["cached_input"]) else { return nil }
                prompts += turns
                let used = PanelTokens(uncached: total - read, cached: read)
                codexTokens += used
                add(thread, on: index, used, PanelProjectFacts(sessions: rollouts))
            }
            readDays.append(Day(date: dates[index], prompts: prompts, claude: claudeTokens, codex: codexTokens))
        }
        for week in weeks {
            guard let sessions = whole(week["sessions"]), let pullRequests = whole(week["prs"]) else { return nil }
            let path = week["project"] as? String
            guard let project = projects[path] else { continue }
            projects[path]?.week = PanelProjectFacts(
                sessions: sessions, commits: path.flatMap { commits[$0] }?.values.reduce(0, +),
                added: project.facts.reduce(0) { $0 + $1.added }, removed: project.facts.reduce(0) { $0 + $1.removed },
                pullRequests: pullRequests)
        }
        self.days = readDays
        self.projects = projects
        names = Self.names(projects.filter { !$0.value.scratch }.keys.compactMap { $0 })
        unreadLogs = Set(unread.compactMap { $0["path"] as? String }).count
    }

    /// The week, or the day at an index of `days` alone.
    public func span(day: Int? = nil, withCache: Bool) -> PanelActivitySpan {
        let shown = day.map { [days[$0]] } ?? days
        let rows = projects.compactMap { path, project -> (scratch: Bool, row: PanelActivitySpan.Project)? in
            let tokens = (day.map { [project.tokens[$0]] } ?? project.tokens).reduce(0) { $0 + $1.count(withCache: withCache) }
            guard tokens > 0 else { return nil }
            let name = names[path] ?? PanelProjectName(name: path.map { ($0 as NSString).lastPathComponent } ?? "No folder")
            return (project.scratch, PanelActivitySpan.Project(path: path, name: name, tokens: tokens,
                                                               facts: day.map { project.facts[$0] } ?? project.week))
        }.sorted { ($1.row.tokens, $0.row.path ?? "") < ($0.row.tokens, $1.row.path ?? "") }
        return PanelActivitySpan(prompts: shown.reduce(0) { $0 + $1.prompts },
                                 claude: shown.reduce(0) { $0 + $1.claude.count(withCache: withCache) },
                                 codex: shown.reduce(0) { $0 + $1.codex.count(withCache: withCache) },
                                 projects: rows.filter { !$0.scratch }.map(\.row), scratch: rows.filter(\.scratch).map(\.row))
    }

    /// What each project is called, by its path: its folder's own name, and, where another ends in the same name, case
    /// aside, as many parents as tell it from every such other (page.html's activityNames). One set of names for the
    /// whole week, so a project is called the same on a day alone.
    private static func names(_ paths: [String]) -> [String?: PanelProjectName] {
        let parts = paths.map { $0.split(separator: "/").map(String.init) }
        var names: [String?: PanelProjectName] = [:]
        for (index, own) in parts.enumerated() {
            guard let name = own.last else {
                names[paths[index]] = PanelProjectName(name: paths[index])
                continue
            }
            let shared = parts.enumerated().filter { $0.offset != index }.map { other in
                zip(own.reversed(), other.element.reversed()).prefix { $0.lowercased() == $1.lowercased() }.count
            }.max() ?? 0
            let parents = shared == 0 ? [] : own.dropLast().suffix(shared)
            names[paths[index]] = PanelProjectName(parents: parents.map { "\($0)/" }.joined(), name: name)
        }
        return names
    }
}
