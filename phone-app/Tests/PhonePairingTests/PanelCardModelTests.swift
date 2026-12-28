// ABOUTME: Checks what a card and the list of cards show from a frame: faces, attention buckets, provider marks,
// ABOUTME: children and waiting teammates, and the Limits sentence, against page.html's own rules.
import Foundation
import Testing
@testable import PhonePairing

private let now = 1_796_000_000.0

private func agent(_ id: String, _ state: PanelState?, depth: Int = 0, provider: String? = nil, unseen: Bool = false,
                   workingSince: Double? = nil, question: PanelQuestion? = nil,
                   subagents: [PanelSubagent] = [], task: PanelTask? = nil, blockedSince: Double? = nil,
                   stopError: String? = nil, resumable: Bool = false,
                   commands: [PanelCommand] = []) -> PanelRow {
    PanelRow(sessionID: id, depth: depth, label: id, state: state, task: task, model: "Opus 5", context: nil, branch: nil,
             provider: provider, question: question, subagents: subagents, unseen: unseen,
             workingSince: workingSince, blockedSince: blockedSince, stopError: stopError,
             resumable: resumable, commands: commands)
}

private func frame(_ rows: [PanelRow], group: String = "AGENTS", shells: [PanelRow] = []) -> PanelFrame {
    PanelFrame(groups: [PanelGroup(name: group, rows: rows), PanelGroup(name: "SESSIONS", rows: shells)])
}

@Test func aCardsFaceFollowsItsStateAndHowLongItsTurnHasRun() {
    #expect(CardFace(agent("a", .blocked), now: now) == .waiting(nil))
    #expect(CardFace(agent("a", .blocked, blockedSince: now - 250), now: now) == .waiting("4m"))
    #expect(CardFace(agent("a", .working, workingSince: now - 1199), now: now) == .working)
    #expect(CardFace(agent("a", .working, workingSince: now - 1200), now: now) == .long("20m"))
    #expect(CardFace(agent("a", .idle, unseen: true), now: now) == .done)
    #expect(CardFace(agent("a", .idle), now: now) == .idle)
    #expect(CardFace(agent("a", .exited), now: now) == .exited)
    #expect(CardFace(agent("a", .unknown), now: now) == .noReport)
    #expect(CardFace(agent("a", nil), now: now) == nil)
}

// The pill counts from the longest wait on the card, whoever waits.
@Test func aCardCountsFromTheOldestWaitOnIt() {
    let card = PanelCardRows(lead: agent("lead", .blocked, blockedSince: now - 90),
                             teammates: [agent("mate", .blocked, depth: 1, blockedSince: now - 7300),
                                         agent("done", .idle, depth: 1, blockedSince: now - 90_000)])
    #expect(card.face(now: now) == .waiting("2h"))
}

// A turn that failed is no Done: the card rests with the error under its name, until the next turn starts.
@Test func aTurnThatFailedLeavesItsCardIdleWithTheError() {
    let failed = agent("a", .idle, unseen: true, stopError: "overloaded_error")
    #expect(CardFace(failed, now: now) == .idle)
    #expect(failed.failedTurn == "Turn failed: overloaded_error")
    #expect(agent("a", .working, stopError: "overloaded_error").failedTurn == nil)
    #expect(agent("a", .idle).failedTurn == nil)
}

// page.html's codexJobFailed: a job that failed or was cancelled ended, but did not finish.
@Test func aCodexJobThatFailedIsNoFinishedChild() {
    let job = { (phase: String, ended: Double?) in
        PanelSubagent(name: nil, type: "review", model: nil, since: now - 200, ended: ended, provider: "codex", phase: phase)
    }
    let card = PanelCardRows(lead: agent("lead", .working, subagents: [
        job("failed", now - 20), job("cancelled", now - 20), job("done", now - 20), job("reviewing", nil)]), teammates: [])
    let children = card.children(settings: .panelDefaults, now: now)
    #expect(children.map(\.kind) == [.subagent(.failed("failed")), .subagent(.failed("cancelled")), .subagent(.finished),
                                     .subagent(.running)])
    #expect(children.map(\.name) == ["Codex review", "Codex review", "Codex review", "Codex review"])
    #expect(children.map(\.finished) == [false, false, true, false])
}

// The Mac resumes only an exited session it marks so.
@Test func resumeIsOfferedOnlyWhereTheMacTakesIt() {
    #expect(agent("a", .exited, resumable: true).offersResume)
    #expect(!agent("a", .exited).offersResume)
    #expect(!agent("a", .idle, resumable: true).offersResume)
}

@Test func aRestingCardOffersItsProjectsCommandsWhereTheOwnerWantsThem() {
    let commands = ["test", "deploy", "lint", "seed", "docs"].map { PanelCommand(name: $0, description: nil) }
    let resting = agent("a", .idle, commands: commands)
    #expect(resting.cardCommands(.both) == commands)
    #expect(resting.cardCommands(.card) == commands)
    #expect(resting.cardCommands(.menu) == [])
    #expect(resting.cardCommands(.off) == [])
    #expect(agent("a", .working, commands: commands).cardCommands(.both) == [])
    #expect(agent("a", .working, commands: commands).menuCommands(.menu) == commands)
    #expect(resting.menuCommands(.card) == [])
}

// sidebar.placement: blocked is among the working there, a card that waits on you heads the phone's list, the longest
// wait first; then what finished unseen; every state but working and blocked rests, unknown and exited included.
@Test func theBucketsPutWhatWaitsFirstAndRestEveryStateButAWorkingOne() {
    let rows = [agent("lead", .working), agent("mate", .blocked, depth: 1), agent("w", .working),
                agent("u", .unknown), agent("x", .exited), agent("i", .idle), agent("d", .idle, unseen: true),
                agent("b", .blocked, blockedSince: now - 60), agent("oldest", .blocked, blockedSince: now - 900),
                agent("failed", .idle, unseen: true, stopError: "overloaded_error")]
    let shell = agent("zsh", nil)
    let buckets = PanelBuckets(frame(rows, shells: [shell]), now: now)
    #expect(buckets.sections.map(\.word) == ["Needs you", "Done", "Working", "Resting", "Sessions"])
    #expect(buckets.sections.map { $0.cards.map(\.id) } == [["oldest", "b", "lead"], ["d", "failed"], ["w"],
                                                            ["u", "x", "i"], ["zsh"]])
    #expect(buckets.card("lead")?.teammates.map(\.sessionID) == ["mate"])
}

@Test func aFinishedCardRestsWithTheOthersWhileTheMacDoesNotLiftIt() {
    let still = PanelCardSettings(contextThreshold: 40, showBranch: true, showModel: true, showTask: true,
                                  showTaskActivity: true, showTaskAge: true, showTaskBar: true, showAgents: true,
                                  finishedWash: true, projectCommands: .both, finishedFirst: false)
    let rows = [agent("i", .idle), agent("d", .idle, unseen: true)]
    let buckets = PanelBuckets(PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: rows)], cardSettings: still), now: now)
    #expect(buckets.sections.map(\.word) == ["Resting"])
    #expect(buckets.sections[0].cards.map(\.id) == ["i", "d"])
}

// The tray's arrows go down a card's teammates only from one of them; the cards' own order is the list's.
@Test func aTeammateHasATrayOfItsOwnBesideItsLeads() {
    let rows = [agent("atlas", .working), agent("tests", .working, depth: 1), agent("docs", .idle, depth: 1), agent("api", .idle)]
    let buckets = PanelBuckets(frame(rows), now: now)
    #expect(buckets.tray("docs")?.rows.lead.sessionID == "docs")
    #expect(buckets.tray("docs")?.teammateOf == "atlas")
    #expect(buckets.tray("atlas")?.rows.teammates.map(\.sessionID) == ["tests", "docs"])
    #expect(buckets.tray("atlas")?.teammateOf == nil)
    #expect(buckets.tray("gone") == nil)
    #expect(buckets.neighbors(of: "atlas") == (nil, "api"))
    #expect(buckets.neighbors(of: "tests") == ("atlas", "docs"))
    #expect(buckets.neighbors(of: "docs") == ("tests", "api"))
    #expect(buckets.neighbors(of: "api") == ("atlas", nil))
}

// A card that asks draws its question where its report goes, so most of what the settings change shows nothing on it.
@Test func theSettingsPreviewIsTheFirstCardThatShowsAReportElseTheFirstCard() {
    let report = PanelTask(title: "Add cache eviction", activity: nil, percent: nil, done: nil)
    let untitled = PanelTask(title: nil, activity: nil, percent: nil, done: nil)
    let rows = [agent("asks", .blocked, task: report), agent("untitled", .working, task: untitled),
                agent("reports", .idle, task: report)]
    #expect(PanelBuckets(frame(rows), now: now).previewCard?.id == "reports")
    #expect(PanelBuckets(frame(Array(rows.prefix(2))), now: now).previewCard?.id == "asks")
    #expect(PanelBuckets(frame([]), now: now).previewCard == nil)
}

// The daemon leaves provider out for Claude, its default, and for a shell, which has no state.
@Test func onlyARowTheDaemonMarksAsAnAgentGetsAProviderMark() {
    #expect(PanelProviderMark.of(agent("c", .working)) == .claude)
    #expect(PanelProviderMark.of(agent("o", .idle, provider: "openai")) == .openai)
    #expect(PanelProviderMark.of(agent("p", .working, provider: "omp")) == .omp)
    #expect(PanelProviderMark.of(agent("zsh", nil)) == nil)
}

@Test func teammatesAreListedWithTheirStateWhateverShowAgentsSaysAndSubagentsOnlyWithIt() {
    let sub = [PanelSubagent(name: "explorer", type: "Explore", model: "Opus 5", since: now - 180, ended: nil),
               PanelSubagent(name: nil, type: "Explore", model: nil, since: now - 760, ended: now - 40)]
    let card = PanelCardRows(lead: agent("lead", .working, subagents: sub),
                             teammates: [agent("mate", .working, depth: 1, workingSince: now - 60),
                                         agent("idle-mate", .idle, depth: 1)])
    let off = PanelCardSettings(contextThreshold: 40, showBranch: true, showModel: true, showTask: true,
                                showTaskActivity: true, showTaskAge: true, showTaskBar: true, showAgents: false,
                                finishedWash: true, projectCommands: .both)
    #expect(card.children(settings: off, now: now) == [
        PanelChild(name: "mate", model: "Opus 5", ran: "1m", kind: .teammate(.working), session: "mate"),
        PanelChild(name: "idle-mate", model: "Opus 5", ran: nil, kind: .teammate(.idle), session: "idle-mate")])
    #expect(card.children(settings: .panelDefaults, now: now).map(\.kind) == [
        .subagent(.running), .subagent(.finished), .teammate(.working), .teammate(.idle)])
    #expect(card.children(settings: .panelDefaults, now: now)[1].name == "Explore")
}

// page.html's mateGate: "<mate> is waiting on you", then what it asks.
@Test func aLeadWhoseTeammateWaitsSaysWhoWaitsAndForWhat() {
    let gate = PanelQuestion.gate(tool: "Bash", summary: "rm -rf build", id: "g1")
    let card = PanelCardRows(lead: agent("lead", .working),
                             teammates: [agent("mate", .blocked, depth: 1, question: gate), agent("other", .working, depth: 1)])
    #expect(card.waitingMates.map(\.sessionID) == ["mate"])
    #expect(card.waitingMates.first.map(PanelCardRows.waitingWords) == "mate is waiting on you")
    #expect(PanelCardRows(lead: agent("lead", .blocked), teammates: []).waitingMates.isEmpty)
    // page.html's compactState: a card whose teammate waits on you waits with it.
    #expect(card.face(now: now) == .waiting(nil))
    #expect(PanelCardRows(lead: agent("lead", .working), teammates: [agent("other", .working, depth: 1)]).face(now: now)
            == .working)
    #expect(PanelCardRows(lead: agent("zsh", nil), teammates: []).face(now: now) == nil)
}

// A row the app cannot read ends the card above it, so a teammate under it never lands on another session's card.
@Test func anUnreadableRowEndsTheCardAboveItAndIsListedWithWhy() {
    let refusal = PanelEventRefusal.missingField("groups[0].rows[1].label")
    let unreadable = PanelUnreadableRow(sessionID: "lost", position: 1, refusal: refusal)
    let group = PanelGroup(name: "AGENTS", rows: [agent("a", .working), agent("mate", .blocked, depth: 1)],
                           unreadable: [unreadable])
    let buckets = PanelBuckets(PanelFrame(groups: [group]), now: now)
    #expect(buckets.card("a")?.teammates == [])
    #expect(buckets.card("mate")?.teammates == [])
    #expect(buckets.sections.map { $0.cards.map(\.id) } == [["mate"], ["a"]])
    #expect(buckets.unreadable == [unreadable])
}

// A row that cannot be read still says whose it is when its label reads, and a waiting teammate among the unreadable
// keeps its lead in Needs you.
@Test func anUnreadableTeammateWaitingOnYouHoldsItsLeadInNeedsYou() throws {
    let text = "data: " + #"{"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"lead","depth":0,"label":"atlas","state":"working"},"#
        + #"{"session_id":"mate","depth":1,"label":"atlas-tests","state":"blocked","question":{"summary":"x"}},"#
        + #"{"depth":0,"label":"orphan","state":"idle"}]}]}"# + "\n\n"
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    let mate = PanelUnreadableRow(sessionID: "mate", label: "atlas-tests", depth: 1, waiting: true, position: 1,
                                  refusal: .missingField("groups[0].rows[1].question.tool"))
    let orphan = PanelUnreadableRow(sessionID: nil, label: "orphan", depth: 0, waiting: false, position: 2,
                                    refusal: .missingField("groups[0].rows[2].session_id"))
    #expect(frame.groups[0].unreadable == [mate, orphan])
    let buckets = PanelBuckets(frame, now: now)
    #expect(buckets.sections.map(\.word) == ["Needs you"])
    #expect(buckets.card("lead")?.unreadableMates == [mate])
    #expect(buckets.unreadable == [mate, orphan])
}

// A lead the app cannot read that says it waits on you heads Needs you on what reads of it, and the teammates under
// it stay its own, as a waiting teammate the app cannot read holds its lead there.
@Test func anUnreadableLeadWaitingOnYouIsACardInNeedsYouWithItsTeammates() throws {
    let text = "data: " + #"{"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"s1","depth":0,"label":"beacon","state":"blocked","context":-1},"#
        + #"{"session_id":"s2","depth":1,"label":"beacon-tests","state":"working"},"#
        + #"{"session_id":"s3","depth":0,"label":"other","state":"working"}]}]}"# + "\n\n"
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    let buckets = PanelBuckets(frame, now: now)
    #expect(buckets.sections.map { $0.cards.map(\.id) } == [["s1"], ["s3"]])
    #expect(buckets.card("s1")?.teammates.map(\.sessionID) == ["s2"])
    #expect(buckets.card("s1")?.lead.label == "beacon")
    #expect(buckets.card("s1")?.unreadableLead == frame.groups[0].unreadable.first)
    #expect(buckets.card("s1")?.face(now: now) == .waiting(nil))
    #expect(buckets.unreadable.map(\.sessionID) == ["s1"])
}

private func window(_ label: String, _ used: Double, resets: Double?) -> PanelWindow {
    PanelWindow(label: label, used: used, resetsAt: resets, paceExpected: nil)
}

private func account(_ name: String, active: Bool = false, five: PanelWindow? = nil, week: PanelWindow? = nil) -> PanelAccount {
    PanelAccount(name: name, active: active, fiveHour: five, sevenDay: week, models: [], outcome: "ok", fetchedAt: now)
}

@Test func theLimitsSentenceNamesTheTightestWindowStillRunningAndAnAccountWithRoom() {
    let work = account("work", active: true, five: window("5-hour", 91, resets: now + 2280),
                       week: window("Weekly", 64, resets: now + 259_200))
    let spare = account("spare", five: window("5-hour", 18, resets: now + 3600))
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [work, spare]), now: now) == PanelLimitSentence(
        standing: "work has used 91% of its 5-hour window. It resets in 38m.", status: nil,
        room: "spare has room: 18% of its 5-hour window used."))
    // A window whose reset has passed is empty until the next reading: the next tightest stands.
    let passed = account("work", active: true, five: window("5-hour", 95, resets: now - 60),
                         week: window("Weekly", 64, resets: now + 259_200))
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [passed]), now: now) == PanelLimitSentence(
        standing: "work has used 64% of its weekly window. It resets in 3d.", status: nil, room: nil))
}

// accounts.SWITCH_THRESHOLD: an account at 90% or more is no switch target, and one whose plan has no 5-hour
// window has room in it.
@Test func anAccountHasRoomBelowTheSwitchThresholdAndAMissingFiveHourWindowIsRoom() {
    let work = account("work", active: true, five: window("5-hour", 95, resets: now + 600))
    let full = account("full", five: window("5-hour", 90, resets: now + 600))
    let weeklyFull = account("spent", five: window("5-hour", 5, resets: now + 600), week: window("Weekly", 96, resets: now + 9000))
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [work, full, weeklyFull]), now: now)?.room == nil)
    let noFive = account("max", week: window("Weekly", 34, resets: now + 9000))
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [work, full, noFive]), now: now)?.room
            == "max has room: its plan has no 5-hour window.")
    // A window whose reset has passed is no reading to judge by: accounts.binding reads the account again first.
    let reset = account("fresh", five: window("5-hour", 97, resets: now - 60), week: window("Weekly", 20, resets: now + 9000))
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [work, reset]), now: now)?.room == nil)
}

private func running(_ id: String, model: String?, provider: String? = nil, subagents: [PanelSubagent] = []) -> PanelRow {
    PanelRow(sessionID: id, depth: 0, label: id, state: .working, task: nil, model: model, context: nil, branch: nil,
             provider: provider, subagents: subagents)
}

// accounts.scoped: a model's own window binds only while a session runs that model, by sidebar.model_use's
// families; switch_decision reads an account again before it counts one whose reading is past POLL_FLOOR_SECONDS.
@Test func roomIsJudgedOnTheModelsRunningAndOnAReadingAtMostThreeMinutesOld() {
    let work = account("work", active: true, five: window("5-hour", 95, resets: now + 600))
    let spare = PanelAccount(name: "spare", active: false, fiveHour: window("5-hour", 10, resets: now + 600),
                             sevenDay: nil, models: [window("Fable", 97, resets: now + 9000)], outcome: "ok",
                             fetchedAt: now - 180)
    let room = { (rows: [PanelRow], accounts: [PanelAccount]) in
        PanelLimits.sentence(PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: rows)], accounts: accounts),
                             now: now)?.room
    }
    let roomy = "spare has room: 10% of its 5-hour window used."
    #expect(room([running("a", model: "Opus 5")], [work, spare]) == roomy)
    #expect(room([running("a", model: "claude-fable-5-1")], [work, spare]) == nil)
    // A Codex session's model and an exited Claude's count for nothing; with no Claude session no model window binds.
    #expect(room([running("c", model: "fable", provider: "openai")], [work, spare]) == roomy)
    let exited = PanelRow(sessionID: "x", depth: 0, label: "x", state: .exited, task: nil, model: "Fable 5.1",
                          context: nil, branch: nil, provider: nil)
    #expect(room([exited], [work, spare]) == roomy)
    let shell = PanelRow(sessionID: "zsh", depth: 0, label: "zsh", state: nil, task: nil, model: "Fable 5.1",
                         context: nil, branch: nil, provider: nil)
    #expect(room([shell], [work, spare]) == roomy)
    let codexJob = [PanelSubagent(name: "job", type: nil, model: "fable", since: now - 60, ended: nil, provider: "openai")]
    #expect(room([running("a", model: "Opus 5", subagents: codexJob)], [work, spare]) == roomy)
    #expect(room([], [work, spare]) == roomy)
    // A subagent's model counts while it runs and for sidebar.MODEL_HOLD_SECONDS (600 s) after it ended.
    let ended = { (at: Double) in [PanelSubagent(name: "x", type: nil, model: "Fable 5.1", since: now - 900, ended: at)] }
    #expect(room([running("a", model: "Opus 5", subagents: ended(now - 600))], [work, spare]) == nil)
    #expect(room([running("a", model: "Opus 5", subagents: ended(now - 601))], [work, spare]) == roomy)
    // Sessions running that have reported no model yet: every window binds.
    #expect(room([running("a", model: nil)], [work, spare]) == nil)
    let old = PanelAccount(name: "spare", active: false, fiveHour: window("5-hour", 10, resets: now + 600),
                           sevenDay: nil, models: [], outcome: "ok", fetchedAt: now - 181)
    #expect(room([running("a", model: "Opus 5")], [work, old]) == nil)
}

// accounts.py passes over an account that needs its login or whose last reading failed; page.html's accountStatus
// says why an account's figures are not current.
@Test func anAccountLoggedOutOrWhoseReadingFailedHasNoRoomAndSaysHowOldItsFiguresAre() {
    let utc = TimeZone(identifier: "UTC")!
    let five = window("5-hour", 40, resets: now + 600)
    let work = PanelAccount(name: "work", active: true, fiveHour: five, sevenDay: nil, models: [], outcome: "failed",
                            fetchedAt: now - 3600)
    let loggedOut = PanelAccount(name: "home", active: false, fiveHour: window("5-hour", 5, resets: now + 600),
                                 sevenDay: nil, models: [], needsLogin: true, outcome: "ok", fetchedAt: now - 60)
    // A failed reading keeps the time of the last one that worked, so its figures are past POLL_FLOOR_SECONDS.
    let failed = PanelAccount(name: "old", active: false, fiveHour: window("5-hour", 3, resets: now + 600),
                              sevenDay: nil, models: [], outcome: "rate_limited", fetchedAt: now - 3600)
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [work, loggedOut, failed]), now: now, zone: utc)
            == PanelLimitSentence(standing: "work has used 40% of its 5-hour window. It resets in 10m.",
                                  status: "as of 23:53", room: nil))
    #expect(work.status(zone: utc) == "as of 23:53")
    #expect(loggedOut.status(zone: utc) == "log in to home again")
    let refresh = PanelAccount(name: "r", active: false, fiveHour: nil, sevenDay: nil, models: [],
                               outcome: "refresh_failed", fetchedAt: nil)
    #expect(refresh.status(zone: utc) == "can't refresh its login")
    let unread = PanelAccount(name: "u", active: true, fiveHour: nil, sevenDay: nil, models: [], outcome: "failed",
                              fetchedAt: nil)
    #expect(unread.status(zone: utc) == "no reading yet")
    #expect(PanelAccount(name: "n", active: false, fiveHour: nil, sevenDay: nil, models: [], outcome: nil,
                         fetchedAt: nil).status(zone: utc) == "reading...")
    #expect(PanelAccount(name: "ok", active: false, fiveHour: nil, sevenDay: nil, models: [], outcome: "ok",
                         fetchedAt: now).status(zone: utc) == nil)
    // An active account with no figures at all is said by its status alone.
    #expect(PanelLimits.sentence(PanelFrame(groups: [], accounts: [unread]), now: now, zone: utc)
            == PanelLimitSentence(standing: "u: no reading yet", status: nil, room: nil))
}

// The list's limit card says how current its figures are as the Limits page does, to the eye and to VoiceOver.
@Test func theListsLimitCardSaysWhenItsAccountsFiguresAreNotCurrent() {
    let utc = TimeZone(identifier: "UTC")!
    let five = window("5-hour", 40, resets: now + 600)
    let failed = PanelAccount(name: "work", active: true, fiveHour: five, sevenDay: nil, models: [], outcome: "failed",
                              fetchedAt: now - 3 * 3600)
    let headline = PanelLimits.headline(PanelFrame(groups: [], accounts: [failed]), now: now, zone: utc)
    #expect(headline == PanelLimitHeadline(name: "work", codex: false, active: true, window: five, status: "as of 21:53"))
    #expect(headline?.spoken(now: now) == "work, active account, as of 21:53, 5-hour window 40% used, resets in 10m")
    let live = PanelLimits.headline(PanelFrame(groups: [], accounts: [account("work", active: true, five: five)]), now: now)
    #expect(live?.spoken(now: now) == "work, active account, 5-hour window 40% used, resets in 10m")
    let loggedOut = PanelAccount(name: "home", active: true, fiveHour: nil, sevenDay: nil, models: [], needsLogin: true,
                                 outcome: "ok", fetchedAt: now)
    #expect(PanelLimits.headline(PanelFrame(groups: [], accounts: [loggedOut]), now: now)?.spoken(now: now)
            == "home, active account, log in to home again, Limits")
}

// page.html's Codex block: a reserve Codex draws on is its own row, named short, under a note that says it.
@Test func codexOnItsReserveSaysSoAndShowsTheReserveAsAWindowOfItsOwn() throws {
    let reserve = #"{"label":"Luna Reserve","used":12,"resets_at":1796100000,"minutes":10080,"pace":null}"#
    let onlyReserve = "data: " + #"{"groups":[],"codex":{"windows":[],"reserve":"# + reserve + "}}\n\n"
    guard case let .snapshot(frame) = try PanelEvent.decode(onlyReserve), let codex = frame.codex else {
        Issue.record("no codex")
        return
    }
    #expect(codex == PanelCodex(windows: [], reserve: PanelWindow(label: "Luna Reserve", used: 12, resetsAt: 1796100000,
                                                                   paceExpected: nil)))
    #expect(codex.reserveNote == "on reserve, plan usage unread")
    #expect(codex.meters.map(\.label) == ["Luna"])
    let spent = PanelCodex(windows: [window("5-hour", 100, resets: now + 600)], reserve: codex.reserve)
    #expect(spent.reserveNote == "plan usage used up, on reserve")
    #expect(spent.meters.map(\.label) == ["5-hour", "Luna"])
    #expect(PanelCodex(windows: [window("5-hour", 10, resets: now + 600)], reserve: nil).reserveNote == nil)
    #expect(PanelLimits.headline(frame, now: now)
            == PanelLimitHeadline(name: "Codex", codex: true, active: false, window: codex.meters[0]))
}

// The list's limit card: the active account at its tightest running window, else Codex's, else an account or Codex
// with no window to draw.
@Test func theListsLimitCardShowsTheTightestRunningWindowOfTheActiveAccountElseCodex() {
    let week = window("Weekly", 64, resets: now + 9000)
    let work = account("work", active: true, five: window("5-hour", 95, resets: now - 60), week: week)
    let codex = PanelCodex(windows: [window("5-hour", 22, resets: now + 600), window("Weekly", 38, resets: now + 9000)],
                           reserve: nil)
    #expect(PanelLimits.headline(PanelFrame(groups: [], accounts: [work], codex: codex), now: now)
            == PanelLimitHeadline(name: "work", codex: false, active: true, window: week))
    let failed = account("work", active: true)
    #expect(PanelLimits.headline(PanelFrame(groups: [], accounts: [failed, account("spare")], codex: codex), now: now)
            == PanelLimitHeadline(name: "Codex", codex: true, active: false, window: codex.windows[1]))
    #expect(PanelLimits.headline(PanelFrame(groups: [], accounts: [account("spare"), failed]), now: now)
            == PanelLimitHeadline(name: "work", codex: false, active: true, window: nil))
    // Limits opens whenever any account or Codex reading exists, a failed reading and a passed window included.
    #expect(PanelLimits.headline(PanelFrame(groups: [], codex: PanelCodex(windows: [window("5-hour", 22, resets: now - 60)], reserve: nil)), now: now)
            == PanelLimitHeadline(name: "Codex", codex: true, active: false, window: nil))
    #expect(PanelLimits.headline(PanelFrame(groups: [], accounts: [account("spare")]), now: now)
            == PanelLimitHeadline(name: "spare", codex: false, active: false, window: nil))
    #expect(PanelLimits.headline(PanelFrame(groups: [], accounts: [], codex: PanelCodex(windows: [], reserve: nil)), now: now) == nil)
    #expect(PanelLimits.headline(PanelFrame(groups: []), now: now) == nil)
}

@Test func aCommandSaysWhatItDoesAndIsFoundByItsNameOrItsDescription() {
    let test = PanelCommand(name: "test", description: "Runs the unit tests."), seed = PanelCommand(name: "db:seed", description: nil)
    #expect(test.typed == "/test")
    #expect(test.hint(typedInto: "web-shop") == "Runs the unit tests. Runs /test in web-shop.")
    #expect(seed.hint(typedInto: "web-shop") == "Runs /db:seed in web-shop.")
    #expect([test, seed].matching("SEED") == [seed])
    #expect([test, seed].matching("/test") == [test])
    #expect([test, seed].matching(" unit ") == [test])
    #expect([test, seed].matching("") == [test, seed])
    #expect([test, seed].matching("deploy") == [])
}
