// ABOUTME: The Mac's activity report as the phone shows it: each day's prompts, tokens, lines and pull requests, and each
// ABOUTME: project's tokens and sessions over the week, with cache reads counted or left out.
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

/// `activity.report`'s days, each with its Claude Code rows and its Codex rows summed, and its projects.
public struct PanelActivityWeek: Equatable, Sendable {
    public struct Day: Equatable, Sendable {
        public let date: String
        public let prompts: Int
        public let conversations: Int
        public let added: Int
        public let removed: Int
        public let pullRequests: Int
        public let codexTurns: Int
        public let claude: PanelTokens
        public let codex: PanelTokens
    }

    public struct Project: Equatable, Sendable {
        /// Its folder; nil for the rows no folder holds.
        public let path: String?
        public let sessions: Int
        public let pullRequests: Int
        public let tokens: PanelTokens
    }

    public let days: [Day]
    public let projects: [Project]

    /// The Mac's report; nil when a day or a project lacks a count the phone shows.
    public init?(_ json: Data) {
        guard let report = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any],
              let days = report["days"] as? [[String: Any]], let projects = report["projects"] as? [[String: Any]]
        else { return nil }
        var spent: [String?: PanelTokens] = [:]
        var readDays: [Day] = []
        for day in days {
            guard let date = day["date"] as? String, let claude = day["claude"] as? [[String: Any]],
                  let codex = day["codex"] as? [[String: Any]] else { return nil }
            var prompts = 0, conversations = 0, added = 0, removed = 0, pullRequests = 0, turns = 0
            var claudeTokens = PanelTokens(), codexTokens = PanelTokens()
            for row in claude {
                guard let rowPrompts = whole(row["prompts"]), let rowConversations = whole(row["conversations"]),
                      let lines = row["lines"] as? [String: Any], let rowAdded = whole(lines["added"]),
                      let rowRemoved = whole(lines["removed"]), let rowPRs = whole(row["prs"]),
                      let tokens = row["tokens"] as? [String: Any], let input = whole(tokens["input"]),
                      let output = whole(tokens["output"]), let written = whole(tokens["cache_write"]),
                      let read = whole(tokens["cache_read"]) else { return nil }
                prompts += rowPrompts
                conversations += rowConversations
                added += rowAdded
                removed += rowRemoved
                pullRequests += rowPRs
                let used = PanelTokens(uncached: input + output + written, cached: read)
                claudeTokens += used
                spent[row["project"] as? String, default: PanelTokens()] += used
            }
            for thread in codex {
                guard let threadTurns = whole(thread["turns"]), let tokens = thread["tokens"] as? [String: Any],
                      let total = whole(tokens["total"]), let read = whole(tokens["cached_input"]) else { return nil }
                turns += threadTurns
                let used = PanelTokens(uncached: total - read, cached: read)
                codexTokens += used
                spent[thread["project"] as? String, default: PanelTokens()] += used
            }
            readDays.append(Day(date: date, prompts: prompts, conversations: conversations, added: added, removed: removed,
                                pullRequests: pullRequests, codexTurns: turns, claude: claudeTokens, codex: codexTokens))
        }
        var readProjects: [Project] = []
        for project in projects {
            guard let sessions = whole(project["sessions"]), let pullRequests = whole(project["prs"]) else { return nil }
            let path = project["project"] as? String
            readProjects.append(Project(path: path, sessions: sessions, pullRequests: pullRequests,
                                        tokens: spent[path] ?? PanelTokens()))
        }
        self.days = readDays
        self.projects = readProjects
    }

    /// The projects that took tokens, the one that took the most first.
    public func projects(withCache: Bool) -> [Project] {
        projects.filter { $0.tokens.count(withCache: withCache) > 0 }.enumerated().sorted {
            ($1.element.tokens.count(withCache: withCache), $0.offset) < ($0.element.tokens.count(withCache: withCache), $1.offset)
        }.map(\.element)
    }

    /// The week on one line: "7 days · 1.3k prompts · 84M tokens". A Codex turn is a prompt here, as on the Mac.
    public func summary(withCache: Bool) -> String {
        let prompts = days.reduce(0) { $0 + $1.prompts + $1.codexTurns }
        let tokens = days.reduce(0) { $0 + $1.claude.count(withCache: withCache) + $1.codex.count(withCache: withCache) }
        return ["\(PanelWords.counted(days.count, "day"))", "\(PanelWords.short(prompts)) \(prompts == 1 ? "prompt" : "prompts")",
                "\(PanelWords.short(tokens)) tokens"].joined(separator: " · ")
    }

    /// Whose the week's tokens are, when both agents worked: "Claude 60M · Codex 24M", the larger first.
    public func split(withCache: Bool) -> String? {
        let claude = days.reduce(0) { $0 + $1.claude.count(withCache: withCache) }
        let codex = days.reduce(0) { $0 + $1.codex.count(withCache: withCache) }
        guard claude > 0, codex > 0 else { return nil }
        let shares = [("Claude", claude), ("Codex", codex)]
        return (claude >= codex ? shares : shares.reversed()).map { "\($0.0) \(PanelWords.short($0.1))" }
            .joined(separator: " · ")
    }
}
