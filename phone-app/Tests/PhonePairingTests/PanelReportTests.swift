// ABOUTME: Tests of the two reports the phone asks the Mac for: what fills a session's context, with the items inside each
// ABOUTME: category, and the week's activity with its tokens counted with and without cache reads.
import Foundation
@testable import PhonePairing
import Testing

private let context = Data("""
{"used": 122600, "window": 1000000,
 "categories": [
   {"name": "System prompt", "tokens": 3100}, {"name": "Memory files", "tokens": 9000},
   {"name": "Skills", "tokens": 640}, {"name": "Messages", "tokens": 109860},
   {"name": "MCP tools (deferred)", "tokens": 21000}, {"name": "System tools (deferred)", "tokens": 7400},
   {"name": "Compact buffer", "tokens": 33000}, {"name": "Free space", "tokens": 844400}],
 "items": {
   "Memory Files": [
     {"name": "Project", "detail": "/Users/example/code/api/CLAUDE.md", "tokens": 2000},
     {"name": "User", "detail": "/Users/example/.claude/CLAUDE.md", "tokens": 7000}],
   "Skills": {"refused": "unreadable token count 'many' for notes"},
   "MCP Tools": [
     {"name": "search", "detail": "docs", "tokens": 900}, {"name": "draw", "detail": "charts", "tokens": 12000},
     {"name": "read", "detail": "docs", "tokens": 8100}, {"name": "ping", "detail": "docs", "below": 20}]}}
""".utf8)

@Test func aContextReadKeepsWhatIsLoadedOnUseApartFromWhatFillsTheWindow() throws {
    let read = try #require(PanelContextBreakdown(context))
    #expect(read.used == 122_600)
    #expect(read.window == 1_000_000)
    #expect(read.keptFree == 33_000)
    #expect(read.loaded.map(\.name) == ["System prompt", "Memory files", "Skills", "Messages"])
    #expect(read.onUse.map(\.name) == ["MCP tools", "System tools"])
}

@Test func aCategorysItemsAreTheLargestFirstWithMCPToolsUnderTheirServer() throws {
    let read = try #require(PanelContextBreakdown(context))
    #expect(read.loaded[0].items == nil)
    #expect(read.loaded[1].items == .listed([.init(name: "~/.claude/CLAUDE.md", tokens: 7000),
                                             .init(name: "~/code/api/CLAUDE.md", tokens: 2000)]))
    #expect(read.loaded[2].items == .unreadable("unreadable token count 'many' for notes"))
    #expect(read.onUse[0].items == .listed([.init(name: "charts", tools: 1, tokens: 12000),
                                            .init(name: "docs", tools: 3, tokens: 9000)]))
}

@Test func aLongListOfItemsShowsEightAndSumsTheRest() {
    var items = (1...10).map { PanelContextBreakdown.Item(name: "skill \($0)", tokens: 1100 - 100 * $0) }
    items += [.init(name: "tiny", tokens: nil, below: 20), .init(name: "small", tokens: nil, below: 20)]
    let (shown, rest) = items.shown { "\($0)" }
    #expect(shown.map(\.tokens) == [1000, 900, 800, 700, 600, 500, 400, 300])
    #expect(rest == "4 more, 300, 2 under 20 each")
    #expect(Array(items.prefix(8)).shown { "\($0)" }.rest == nil)
}

@Test func aContextReadWithAnItemOfNoCountIsRefused() {
    let json = #"{"used": 1, "window": 2, "categories": [{"name": "Skills", "tokens": 1}], "items": {"Skills": [{"name": "a", "detail": "b"}]}}"#
    #expect(PanelContextBreakdown(Data(json.utf8)) == nil)
}

private let activity = Data("""
{"days": [
   {"date": "2026-12-27", "codex": [],
    "claude": [{"project": "/Users/example/api", "conversations": 2, "prompts": 5, "lines": {"added": 40, "removed": 3},
                "prs": 1, "tokens": {"input": 1000, "output": 2000, "cache_write": 3000, "cache_read": 900000}}]},
   {"date": "2026-12-28",
    "claude": [{"project": "/Users/example/web", "conversations": 1, "prompts": 1, "lines": {"added": 0, "removed": 0},
                "prs": 0, "tokens": {"input": 10000, "output": 0, "cache_write": 0, "cache_read": 500}}],
    "codex": [{"project": "/Users/example/api", "turns": 4, "tokens": {"total": 50000, "cached_input": 47500}}]}],
 "projects": [{"project": "/Users/example/api", "sessions": 3, "prs": 1},
              {"project": "/Users/example/web", "sessions": 1, "prs": 0}, {"project": null, "sessions": 1, "prs": 0}]}
""".utf8)

@Test func aWeekCountsItsTokensWithAndWithoutCacheReads() throws {
    let week = try #require(PanelActivityWeek(activity))
    #expect(week.summary(withCache: false) == "2 days · 10 prompts · 19k tokens")
    #expect(week.summary(withCache: true) == "2 days · 10 prompts · 967k tokens")
    #expect(week.split(withCache: false) == "Claude 16k · Codex 2.5k")
    #expect(week.days[1].codex == PanelTokens(uncached: 2500, cached: 47500))
}

@Test func theProjectThatTookTheMostTokensComesFirst() throws {
    let week = try #require(PanelActivityWeek(activity))
    #expect(week.projects(withCache: false).map(\.path) == ["/Users/example/web", "/Users/example/api"])
    #expect(week.projects(withCache: true).map(\.path) == ["/Users/example/api", "/Users/example/web"])
    #expect(week.projects(withCache: false)[1].tokens == PanelTokens(uncached: 8500, cached: 947_500))
}

@Test(arguments: [(999, "999"), (1000, "1k"), (1249, "1.2k"), (9949, "9.9k"), (9950, "10k"), (999_499, "999k"),
                  (999_500, "1M"), (84_000_000, "84M"), (7_500_000_000, "7.5B")])
func aShortCountKeepsAtMostThreeFigures(count: Int, words: String) {
    #expect(PanelWords.short(count) == words)
}
