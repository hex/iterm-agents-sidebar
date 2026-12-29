// ABOUTME: Checks what a frame says of a session's work and of the Mac itself, from its JSON to the card's and the tray's
// ABOUTME: words: tasks, commands, schedules, alarms, the cache, hand-offs, warnings and the coming account switch.
import Foundation
import Testing
@testable import PhonePairing

private let now = 1_796_000_000.0

/// A frame as the daemon sends it, with one agent row carrying `row` and the sections in `beside`.
private func decoded(_ row: String, beside: String = "", more rows: String = "") throws -> PanelFrame {
    let message = """
    data: {"groups": [{"name": "AGENTS", "rows": [{"session_id": "s1", "depth": 0, "label": "cache", \(row)}\(rows)]}]\(beside)}
    """
    // The daemon's message is one line; the JSON here is broken over several to be read.
    guard case let .snapshot(frame) = try PanelEvent.decode(message.replacingOccurrences(of: "\n", with: " ")) else {
        Issue.record("the message is no frame")
        return PanelFrame(groups: [])
    }
    #expect(frame.unreadableSections == [])
    #expect(frame.groups.flatMap(\.unreadable) == [])
    return frame
}

@Test func aRowsWorkIsCountedOnItsCardAndNamedInItsTray() throws {
    let row = try #require(try decoded("""
    "state": "idle", "tasks": [
      {"id": "1", "status": "pending", "subject": "Read the limit from config.toml", "doing": "Reading the limit"},
      {"id": "2", "status": "in_progress", "subject": "Write the eviction tests", "doing": "Writing the eviction tests"},
      {"id": "3", "status": "in_progress", "subject": "Bound the age", "doing": ""}], "tasks_done": 40,
    "shells": [{"label": "npm test", "command": "npm test -- --watch=false"}],
    "crons": [{"id": "a", "schedule": "*/10 * * * *", "recurring": true, "prompt": "check the deploy", "next": 1796000480,
               "when": "every 10 min"},
              {"id": "b", "schedule": "bad", "recurring": false, "prompt": "ring", "next": null, "when": "bad"}]
    """).row("s1"))
    let settings = PanelCardSettings.panelDefaults
    #expect(row.workCounts(settings).map(\.words) == ["3 open", "1 running", "2 scheduled"])
    #expect(row.workCounts(settings).map(\.spoken) == ["3 open tasks", "1 command running", "2 scheduled prompts"])
    #expect(row.openTasks(settings).map(\.words) == ["Writing the eviction tests", "Bound the age",
                                                     "Read the limit from config.toml"])
    #expect(row.tasksFigure(settings) == "3 open, 2 started")
    #expect(row.work.tasksDone == 40)
    #expect(row.work.shells == [PanelShell(label: "npm test", command: "npm test -- --watch=false")])
    #expect(row.scheduledFigure(now: now) == "next in 8m")
    #expect(row.scheduledFigure(now: now + 480) == "due")
}

// The Mac's switches for the task list and the commands take them off the phone too; a schedule has none.
@Test func theMacsSwitchesHideTheTaskListAndTheCommands() {
    let work = PanelWork(tasks: [PanelOpenTask(id: "1", subject: "a", doing: nil, started: false)],
                         shells: [PanelShell(label: "make", command: "make")],
                         crons: [PanelCron(id: "c", prompt: "p", recurring: true, when: "daily at 09:00", next: nil)])
    let row = PanelRow(sessionID: "s1", depth: 0, label: "cache", state: .idle, task: nil, model: nil, context: nil,
                       branch: nil, provider: nil, work: work)
    let off = PanelCardSettings(contextThreshold: 40, showBranch: true, showModel: true, showTask: true,
                                showTaskActivity: true, showTaskAge: true, showTaskBar: true, showAgents: true,
                                finishedWash: true, projectCommands: .both, showTaskList: false, showShells: false)
    #expect(row.workCounts(off) == [.scheduled(1)])
    #expect(row.scheduledFigure(now: now) == "1")
}

@Test func whatIsHeavyAboutASessionNamesItsFigureAndTheProgram() throws {
    let row = try #require(try decoded("""
    "state": "working", "heavy": ["cpu", "memory", "disk"], "usage": {
      "cpu": {"percent": 340, "top": "node"}, "memory": {"gb": 6.2, "top": null},
      "disk": {"gb": 12.3, "top": "target", "rest_gb": 0.4, "paths": [
        {"path": "/Users/alice/web-shop/target", "where": "~/web-shop", "gb": 11.9, "at": 1795990000}]}}
    """).row("s1"))
    #expect(row.work.alarms.map(\.word) == ["CPU", "Mem", "Disk"])
    #expect(row.work.alarms.map(\.figure) == ["340% · node", "6.2 GB", "12.3 GB in 24 hours"])
    #expect(row.work.alarms.last == .disk(PanelDiskUse(
        gigabytes: 12.3, places: [.init(name: "target", parent: "~/web-shop", gigabytes: 11.9)], restGigabytes: 0.4)))
}

// page.html's Cache figure speaks only once the cache is cold, with what the next prompt sends again.
@Test func aColdCacheSaysWhatTheNextPromptRebuilds() throws {
    let cache = { (details: String) in try decoded("\"state\": \"idle\", \"details\": {\(details)}").row("s1")?.work.cache }
    let cold = try cache(#""cache_hit": 93, "cache_cold_at": 1795999000, "recache": 120400"#)
    #expect(cold?.cold(now: now) == "cold, 120k to rebuild")
    #expect(cold?.cold(now: 1_795_998_000) == nil)
    #expect(try cache(#""cache_hit": 93, "cache_cold_at": 1795999000, "recache": null"#)?.cold(now: now) == "cold")
    #expect(try cache(#""cache_hit": null, "cache_cold_at": 1795999000"#) == nil)
}

@Test func aSessionsOwnNameIsTextOrNothing() throws {
    let name = { (value: String) in
        try decoded("\"state\": \"idle\", \"details\": {\"session_name\": \(value)}").row("s1")?.facts.sessionName
    }
    #expect(try name("\"Eviction work\"") == "Eviction work")
    #expect(try name("7") == nil)
}

@Test func aCardWithoutAReportSaysWhatItsAgentCallsTheSessionAndDoes() throws {
    let bare = try #require(try decoded(#""state": "working", "provider": "omp", "topic": "Fix the login", "doing": "Reading auth.ts""#).row("s1"))
    #expect(bare.shownTask == PanelTask(title: "Fix the login", activity: "Reading auth.ts", percent: nil, done: nil, isLive: true))
    #expect(bare.shownTask?.activityWords(now: now) == "Reading auth.ts")
    // Codex's own status line shows its name for the conversation, so its card does too, over the report's title.
    let codex = try #require(try decoded("""
    "state": "working", "provider": "openai", "topic": "Tidy the parser",
    "task": {"title": "Parser", "activity": "Testing", "percent": 40}
    """).row("s1"))
    #expect(codex.shownTask?.title == "Tidy the parser")
    #expect(codex.shownTask?.activity == "Testing")
}

@Test func aQuestionOnAnotherMachineSaysWhyItCannotBeAnsweredHere() throws {
    let gate = #""state": "blocked", "host": "mini", "question": {"tool": "Bash", "summary": "make", "id": "\#(String(repeating: "a", count: 32))"}"#
    let open = try #require(try decoded(gate).row("s1"))
    #expect(open.answerElsewhere == nil)
    #expect(panelAnswers(open).map(\.label) == ["Yes", "No"])
    let refused = try #require(try decoded(gate + #", "remote_refusal": "mini is not connected""#).row("s1"))
    #expect(refused.answerElsewhere == "Answer in the pane: mini is not connected")
    #expect(panelAnswers(refused) == [])
    #expect(PanelAsked.of(refused, steps: 0) == nil)
    #expect(try decoded(#""state": "blocked", "host": "mini""#).row("s1")?.answerElsewhere == "A question is waiting in the pane")
    #expect(try decoded(#""state": "blocked""#).row("s1")?.answerElsewhere == nil)
}

@Test func aCardNamesTheSessionItsWorktreeBelongsToAndItsHandOff() throws {
    let mate = #", {"session_id": "s2", "depth": 0, "label": "web-shop", "state": "idle"}"#
    let link = { (state: String, waits: String) in
        """
        , "partners": [], "links": [{"id": "l1", "from": "s1", "to": "s2", "from_label": "cache", "to_label": "web-shop",
          "state": "\(state)", "reason": \(state == "refused" ? "\"it is busy\"" : "null"), "waits": \(waits)}]
        """
    }
    let cards = { (beside: String) in
        try PanelBuckets(decoded(#""state": "idle", "worktree_of": "s2""#, beside: beside, more: mate), now: now)
    }
    let waiting = try cards(link("sent", "\"s2\""))
    #expect(waiting.card("s1")?.worktreeOf == "web-shop")
    #expect(waiting.card("s2")?.worktreeOf == nil)
    #expect(waiting.card("s1")?.handOff == "Sent; waits for your next prompt in “web-shop”")
    #expect(waiting.card("s2")?.handOff == nil)
    #expect(try cards(link("refused", "null")).card("s1")?.handOff == "Refused: it is busy")
    #expect(try cards(link("delivered", "null")).card("s2")?.handOff == "From “cache”")
    // A task between partners speaks first.
    let pair = link("sent", "null").replacingOccurrences(of: "\"partners\": []", with: """
    "partners": [{"id": "p", "upper": "s1", "lower": "s2", "open": null, "lines": {"s1": "“web-shop” answered"}}]
    """)
    #expect(try cards(pair).card("s1")?.handOff == "“web-shop” answered")
}

@Test func moreThanThreeFinishedSubagentsFoldIntoACountAndAFailedOneStays() {
    let ended = { (n: Int) in
        (0..<n).map { PanelSubagent(name: "job \($0)", type: nil, model: nil, since: now - 90, ended: now - 9) }
    }
    let failed = PanelSubagent(name: nil, type: "review", model: nil, since: now - 90, ended: now - 9, provider: "codex",
                               phase: "failed")
    let lines = { (subagents: [PanelSubagent]) in
        PanelCardRows(lead: PanelRow(sessionID: "s1", depth: 0, label: "cache", state: .working, task: nil, model: nil,
                                     context: nil, branch: nil, provider: nil, subagents: subagents), teammates: [])
            .childLines(settings: .panelDefaults, now: now)
    }
    #expect(lines(ended(3)).shown.count == 3)
    #expect(lines(ended(3)).folded == 0)
    #expect(lines(ended(4) + [failed]).shown.map(\.name) == ["Codex review"])
    #expect(lines(ended(4) + [failed]).folded == 4)
}

@Test func theMacWarnsOfItsDiskAMachineItCannotReachAndALoginInThatOrder() throws {
    let frame = try decoded(#""state": "idle""#, beside: """
    , "disk": {"free_gb": 42, "by": [{"session_id": "s1", "gb": 12.3}, {"session_id": "gone", "gb": 8.1}]},
    "hosts": [{"host": "studio", "local": true, "agents": 3}, {"host": "air", "agents": 1},
              {"host": "mini", "agents": 2, "reported": 1795999940, "reason": "mini is not connected"}],
    "accounts": {"active": "a", "live": null, "error": null, "last_switch": null, "next_switch": null, "exhausted": [],
      "accounts": [{"id": "a", "alias": null, "name": "work", "active": true, "needs_login": false, "models": []},
                   {"id": "b", "alias": null, "name": "home", "active": false, "needs_login": true, "models": []}]}
    """)
    #expect(frame.warnings.map(\.words) == ["42 GB free on this Mac", "mini is not connected", "Log in to home again"])
    #expect(frame.diskWriters.map(\.row.label) == ["cache"])
    #expect(frame.diskWriters.map(\.gigabytes) == [12.3])
    #expect(frame.machines.map { $0.said(now: now) } == [
        "This Mac: 3 agents", "1 agent. A pane on this Mac holds the connection",
        "2 agents. Mini is not connected. Last event 1m ago"])
}

@Test func theAccountsSayTheLastSwitchTheNextOneAndWhichModelIsSpentEverywhere() throws {
    let switching = { (next: String) in
        try decoded(#""state": "idle""#, beside: """
        , "accounts": {"active": "a", "live": null, "error": null, "accounts": [
            {"id": "a", "alias": null, "name": "work", "active": true, "needs_login": false, "outcome": "ok",
             "fetched_at": 1795999990, "five_hour": {"used": 40, "resets_at": 1796007200},
             "models": [{"name": "Fable", "used": 100, "resets_at": 1796007200}]}],
          "last_switch": {"at": 1795999820, "to": "work", "why": "home reached 90%", "auto": true},
          "exhausted": [{"model": "Fable", "resets_at": 1796007200, "account_id": "b", "account": "home"}],
          "next_switch": \(next)}
        """)
    }
    let near = { (rest: String) in "{\"near\": true, \"why\": \"5-hour at 88%\", \(rest)}" }
    let frame = try switching(near(#""to": "home""#))
    #expect(frame.switching?.last == .init(to: "work", at: 1_795_999_820, why: "home reached 90%", automatic: true))
    #expect(frame.switching?.coming?.words == "→ home soon")
    #expect(frame.switching?.lastWords(now: now) == "Switched to work · home reached 90% · auto · 3m ago")
    #expect(frame.switching?.why == "5-hour at 88%")
    #expect(frame.switching?.exhausted.map { $0.said(now: now) } == [
        "Fable is at 100% on every account; back when home resets in 2h"])
    #expect(try switching(near(#""to": null, "later": "home""#)).switching?.coming?.words == "→ home near 100%")
    #expect(try switching(near(#""to": null, "login": "home""#)).switching?.coming?.words == "log in to home")
    #expect(try switching(near(#""to": null"#)).switching?.coming?.words == "no better account")
    #expect(try switching(#"{"near": false, "to": "home", "why": null}"#).switching?.coming == nil)
    // Fable is full everywhere, so the list's card speaks of the window a switch could free.
    #expect(PanelLimits.headline(frame, now: now)?.window?.label == "5-hour")
}

// With no stored account the panel reads the windows off the sessions' own status lines, the highest of them.
@Test func aMacWithNoStoredAccountShowsItsSessionsOwnWindows() throws {
    let details = { (used: Int) in #""details": {"five_hour": \#(used), "five_hour_at": 1796009000, "seven_day": 12, "seven_day_at": null}"# }
    let frame = try decoded(#""state": "idle", "# + details(35),
                            more: #", {"session_id": "s2", "depth": 0, "label": "api", "state": "idle", \#(details(61))}"#)
    let windows = PanelLimits.sessionWindows(frame, now: now)
    #expect(windows.map(\.label) == ["5-hour", "Weekly"])
    #expect(windows.map(\.used) == [61, 12])
    // 9,000 s of 18,000 are left, so half the window has run.
    #expect(windows.map(\.paceExpected) == [50, nil])
    #expect(PanelLimits.headline(frame, now: now)?.name == "Claude")
}
