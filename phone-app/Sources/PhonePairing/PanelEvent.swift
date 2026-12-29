// ABOUTME: Decodes the card fields carried by the panel's single-event WebSocket messages.
import CoreFoundation
import Foundation

public struct PanelFrame: Equatable, Sendable {
    public let groups: [PanelGroup]
    /// The settings that change what a card shows; absent from the frame a stream opens with before the first rebuild.
    public let cardSettings: PanelCardSettings?
    /// The Claude accounts and their windows; absent while the daemon reads no meters.
    public let accounts: [PanelAccount]?
    /// The login Claude Code uses now, by its email, while no stored account is it: the one an add would store.
    public let loginToAdd: String?
    /// Codex's windows and reserve; absent when no rollout holds a reading.
    public let codex: PanelCodex?
    /// The background of the terminal in front as "#rrggbb", when the panel follows it.
    public let terminalBackground: String?
    /// The release the panel offers to update to, by its version; nil when there is none newer.
    public let update: String?
    /// The panel offers to install its statusline bridge: Claude Code's statusLine does not run it.
    public let offersStatusline: Bool
    /// What keeps the panel from writing the status under the tabs; nil while nothing does.
    public let tabStatus: PanelTabStatus?
    /// The partnered cards, each pair once.
    public let pairs: [PanelPair]
    /// The Mac's taskmaster; absent from the frame a stream opens with before the first rebuild.
    public let taskmaster: PanelTaskmaster?
    /// A number that moves when a setting is saved, on the Mac or on a device; nil from a Mac that sends none.
    public let settingsRev: Int?
    /// The windows iTerm2 closed with sessions open, which the Mac offers to restore; nil while it holds none.
    public let closedWindows: PanelClosedWindows?
    /// The Mac's disk is nearly full; nil while there is room.
    public let lowDisk: PanelLowDisk?
    /// The machines the Mac's panes reach, itself first; empty while they reach no other.
    public let machines: [PanelMachine]
    /// How the Claude accounts change; absent while the daemon reads no meters.
    public let switching: PanelSwitching?
    /// The one-time hand-offs between cards.
    public let handOffs: [PanelHandOff]
    /// The sections the app could not read, each with why: the sessions stay live without them.
    public let unreadableSections: [PanelUnreadableSection]
    /// The release the Mac's panel runs; nil for a checkout that is none.
    public let version: String?
    /// The Mac read the font its terminals write in.
    public let readsTerminalFont: Bool
    /// The GitHub page of the panel's own checkout; nil for a checkout that came from elsewhere.
    public let repository: String?

    /// Claude Code has no login the panel could add: it stores no account the sessions run on, and names no other.
    public var lacksLogin: Bool {
        guard let accounts, switching?.error == nil else { return false }
        return loginToAdd == nil && !accounts.contains(where: \.active)
    }

    public init(groups: [PanelGroup], cardSettings: PanelCardSettings? = nil, accounts: [PanelAccount]? = nil,
                loginToAdd: String? = nil, codex: PanelCodex? = nil, terminalBackground: String? = nil, update: String? = nil,
                offersStatusline: Bool = false, tabStatus: PanelTabStatus? = nil, pairs: [PanelPair] = [],
                taskmaster: PanelTaskmaster? = nil, settingsRev: Int? = nil, closedWindows: PanelClosedWindows? = nil,
                lowDisk: PanelLowDisk? = nil, machines: [PanelMachine] = [], switching: PanelSwitching? = nil,
                handOffs: [PanelHandOff] = [], unreadableSections: [PanelUnreadableSection] = [], version: String? = nil,
                readsTerminalFont: Bool = false, repository: String? = nil) {
        self.groups = groups
        self.cardSettings = cardSettings
        self.accounts = accounts
        self.loginToAdd = loginToAdd
        self.codex = codex
        self.terminalBackground = terminalBackground
        self.update = update
        self.offersStatusline = offersStatusline
        self.tabStatus = tabStatus
        self.pairs = pairs
        self.taskmaster = taskmaster
        self.settingsRev = settingsRev
        self.closedWindows = closedWindows
        self.lowDisk = lowDisk
        self.machines = machines
        self.switching = switching
        self.handOffs = handOffs
        self.unreadableSections = unreadableSections
        self.version = version
        self.readsTerminalFont = readsTerminalFont
        self.repository = repository
    }
}

/// The windows iTerm2 closed while their sessions ran: how many, how many panes they held, and the offer a Restore or a
/// Dismiss names.
public struct PanelClosedWindows: Equatable, Sendable {
    public let windows: Int
    public let panes: Int
    public let offer: PanelWindowOfferID

    public init(windows: Int, panes: Int, offer: PanelWindowOfferID) {
        self.windows = windows
        self.panes = panes
        self.offer = offer
    }

    /// page.html's words for the offer: "6 sessions in 2 windows were open when iTerm2 closed".
    public var title: String {
        "\(PanelWords.counted(panes, "session")) in \(PanelWords.counted(windows, "window")) "
            + "\(panes == 1 ? "was" : "were") open when iTerm2 closed"
    }
}

/// Two partnered cards, by session id, whether a task is open between them, which a review waits out, and the line each
/// carries about the last one.
public struct PanelPair: Equatable, Sendable {
    public let upper: String
    public let lower: String
    public let taskOpen: Bool
    /// By session id, in the Mac's words.
    public let lines: [String: String]

    public init(upper: String, lower: String, taskOpen: Bool, lines: [String: String] = [:]) {
        self.upper = upper
        self.lower = lower
        self.taskOpen = taskOpen
        self.lines = lines
    }
}

/// The Mac's taskmaster, which answers a waiting question with its recommended option: whether it is on, how many
/// minutes a question waits for it first, with 0 for at once, and the session id of the card it decides for now.
public struct PanelTaskmaster: Equatable, Sendable {
    /// The option chosen for a question, a set's first, and whether its key went in.
    public struct Choice: Equatable, Sendable {
        public let session: String
        public let question: String
        public let pick: PanelOption
        public let typed: Bool
    }

    public let on: Bool
    public let wait: Int
    public let deciding: String?
    public let choice: Choice?

    public init(on: Bool, wait: Int, deciding: String?, choice: Choice? = nil) {
        self.on = on
        self.wait = wait
        self.deciding = deciding
        self.choice = choice
    }
}

/// An answer the taskmaster gave in a session since its owner's last prompt there.
public struct PanelTaskmasterAnswer: Equatable, Sendable, Identifiable {
    public struct Question: Equatable, Sendable {
        public let question: String
        /// The option it picked, as the agent labelled it.
        public let option: String
        /// How sure the model was, in percent.
        public let sure: Int
        /// The sentence of the owner's extra prompt that allowed it; nil when it needed none.
        public let rule: String?

        public init(question: String, option: String, sure: Int, rule: String? = nil) {
            self.question = question
            self.option = option
            self.sure = sure
            self.rule = rule
        }
    }

    /// The tool call that asked, which a Go back names.
    public let id: String
    /// When it was given, epoch seconds.
    public let at: Double
    public let questions: [Question]
    /// Why the model took the option, in its words.
    public let reason: String

    public init(id: String, at: Double, questions: [Question], reason: String) {
        self.id = id
        self.at = at
        self.questions = questions
        self.reason = reason
    }
}

/// Why the status under the tabs is not the panel's: iTerm2's own hooks write it, which the panel offers to take over
/// from, or this Mac's iTerm2 is too old to show one.
public enum PanelTabStatus: String, Equatable, Sendable {
    case contested, unavailable
}

/// One of a card's listeners: the listener a Stop or an Open names, and what the card calls its process.
public struct PanelPort: Equatable, Sendable {
    public let listener: PanelListener
    public let program: String?
    /// Where it listens, as lsof prints it: "*" is every interface.
    public let addresses: [String]
    public let kind: Kind

    /// The language its program runs in, as the Mac tells it from its process.
    public enum Kind: String, Sendable {
        case js, python, ruby, other
    }

    public init(listener: PanelListener, program: String?, addresses: [String], kind: Kind = .other) {
        self.listener = listener
        self.program = program
        self.addresses = addresses
        self.kind = kind
    }

    /// Where another machine can reach it: "all interfaces", or the addresses it listens on; nil while it listens on
    /// this Mac alone (page.html's portExposed).
    public var exposedOn: String? {
        guard addresses.contains(where: { !$0.hasPrefix("127.") && $0 != "[::1]" }) else { return nil }
        return addresses.map { $0 == "*" ? "all interfaces" : $0 }.joined(separator: ", ")
    }

    /// How long it has run, as the Mac's list says it.
    public func up(now: Double) -> String { PanelWords.forHumans(now - Double(listener.startedAt)) }
}

/// A section of the frame beside the sessions (accounts, codex, card_settings, terminal_background, taskmaster,
/// closed_windows) that
/// the app could not read, by its key in the frame, and why.
public struct PanelUnreadableSection: Equatable, Sendable {
    public let name: String
    public let refusal: PanelEventRefusal

    public init(name: String, refusal: PanelEventRefusal) {
        self.name = name
        self.refusal = refusal
    }
}

public struct PanelCardSettings: Equatable, Sendable {
    public let contextThreshold: Double
    public let showBranch: Bool
    public let showModel: Bool
    public let showTask: Bool
    public let showTaskActivity: Bool
    public let showTaskAge: Bool
    public let showTaskBar: Bool
    public let showAgents: Bool
    /// A session that finished unseen comes before the working ones.
    public let finishedFirst: Bool
    public let finishedWash: Bool
    public let projectCommands: PanelProjectCommandsPlace
    public let showTaskList: Bool
    public let showShells: Bool
    /// The Mac changes accounts by itself, so a coming change is worth a word.
    public let autoSwitch: Bool

    public init(contextThreshold: Double, showBranch: Bool, showModel: Bool, showTask: Bool, showTaskActivity: Bool,
                showTaskAge: Bool, showTaskBar: Bool, showAgents: Bool, finishedWash: Bool,
                projectCommands: PanelProjectCommandsPlace, showTaskList: Bool = true, showShells: Bool = true,
                autoSwitch: Bool = false, finishedFirst: Bool = true) {
        self.contextThreshold = contextThreshold
        self.showBranch = showBranch
        self.showModel = showModel
        self.showTask = showTask
        self.showTaskActivity = showTaskActivity
        self.showTaskAge = showTaskAge
        self.showTaskBar = showTaskBar
        self.showAgents = showAgents
        self.finishedFirst = finishedFirst
        self.finishedWash = finishedWash
        self.projectCommands = projectCommands
        self.showTaskList = showTaskList
        self.showShells = showShells
        self.autoSwitch = autoSwitch
    }

    /// The panel's defaults, which page.html also uses before its settings arrive.
    public static let panelDefaults = PanelCardSettings(
        contextThreshold: 40, showBranch: true, showModel: true, showTask: true, showTaskActivity: true,
        showTaskAge: true, showTaskBar: true, showAgents: true, finishedWash: true, projectCommands: .both)
}

public struct PanelAccount: Equatable, Sendable {
    /// What the Mac's store keeps it under, which a switch or a rename names; nil when the frame names none.
    public let id: String?
    /// Its nickname, which a rename starts from; nil when it has none.
    public let alias: String?
    public let name: String
    public let active: Bool
    public let fiveHour: PanelWindow?
    public let sevenDay: PanelWindow?
    public let models: [PanelWindow]
    /// The account's login was refused: its figures are old, and it is no account to move to.
    public let needsLogin: Bool
    /// How the last reading went: "ok", or why it failed ("failed", "rate_limited", "refresh_failed", …).
    public let outcome: String?
    /// When the figures were read, epoch seconds; none before the first reading.
    public let fetchedAt: Double?

    public init(id: String? = nil, alias: String? = nil, name: String, active: Bool, fiveHour: PanelWindow?,
                sevenDay: PanelWindow?, models: [PanelWindow], needsLogin: Bool = false, outcome: String? = nil,
                fetchedAt: Double? = nil) {
        self.id = id
        self.alias = alias
        self.name = name
        self.active = active
        self.fiveHour = fiveHour
        self.sevenDay = sevenDay
        self.models = models
        self.needsLogin = needsLogin
        self.outcome = outcome
        self.fetchedAt = fetchedAt
    }
}

/// Codex's windows, and the reserve it draws on once they are used up, as codex.read_limits reads them.
public struct PanelCodex: Equatable, Sendable {
    public let windows: [PanelWindow]
    public let reserve: PanelWindow?
    /// The model a new Codex session starts on, with its effort: "gpt-5.6 high".
    public let model: String?

    public init(windows: [PanelWindow], reserve: PanelWindow?, model: String? = nil) {
        self.windows = windows
        self.reserve = reserve
        self.model = model
    }

    /// page.html's note over the reserve's row.
    public var reserveNote: String? {
        guard reserve != nil else { return nil }
        return windows.isEmpty ? "on reserve, plan usage unread" : "plan usage used up, on reserve"
    }

    /// The rows Codex draws: its windows, then the reserve under its short name, as page.html's codexWindows.
    public var meters: [PanelWindow] {
        guard let reserve else { return windows }
        let short = reserve.label == "Luna Reserve" ? "Luna" : reserve.label
        return windows + [PanelWindow(label: short, used: reserve.used, resetsAt: reserve.resetsAt,
                                      paceExpected: reserve.paceExpected, aheadOfPace: reserve.aheadOfPace)]
    }
}

/// One limit window: how much of it is used, when it resets (epoch seconds), and where an even spend would be now.
public struct PanelWindow: Equatable, Sendable {
    public let label: String
    public let used: Double
    public let resetsAt: Double?
    public let paceExpected: Double?
    /// Whether the use runs far enough past its pace for the Mac to warn of it.
    public let aheadOfPace: Bool

    public init(label: String, used: Double, resetsAt: Double?, paceExpected: Double?, aheadOfPace: Bool = false) {
        self.label = label
        self.used = used
        self.resetsAt = resetsAt
        self.paceExpected = paceExpected
        self.aheadOfPace = aheadOfPace
    }
}

/// What a waiting session asks: a tool's permission gate, or a question with options. A question from this Mac's own
/// hook also says whether it takes ticks (`multi`) and, for a set of questions, each of them in order (`set`), which
/// an answer's ticks and step follow; empty for a lone question. Its id is the one the hook gave it, nil from a Mac
/// that gives none.
public enum PanelQuestion: Equatable, Sendable {
    /// `reason` is why the agent wants to run it, in its own words, when it said.
    case gate(tool: String, summary: String?, id: String?, reason: String? = nil)
    /// `header` is the few words the agent names the question by.
    case choice(question: String?, options: [String], more: Int?, multi: Bool = false, set: [PanelSetQuestion] = [],
                id: String? = nil, header: String? = nil)

    public var id: String? {
        switch self {
        case let .gate(_, _, id, _), let .choice(_, _, _, _, _, id, _): id
        }
    }
}

/// One question of a set, as the card walks it: its text, its options and whether it takes ticks.
public struct PanelSetQuestion: Equatable, Sendable {
    public let question: String?
    public let options: [String]
    public let multi: Bool
    public let header: String?

    public init(question: String?, options: [String], multi: Bool, header: String? = nil) {
        self.question = question
        self.options = options
        self.multi = multi
        self.header = header
    }
}

public struct PanelSubagent: Equatable, Sendable {
    public let name: String?
    public let type: String?
    public let model: String?
    public let since: Double?
    public let ended: Double?
    /// Who runs it, when not Claude: a Codex job a Claude session started.
    public let provider: String?
    /// How far a Codex job got: "failed" and "cancelled" are ends that did not finish.
    public let phase: String?
    /// How deep it sits under the session's own subagents: 1 for one that a subagent started.
    public let depth: Int
    /// What an omp subagent's own log says of it: how full its context is, what it spent, and what it does now.
    public let context: Double?
    public let cost: Double?
    public let doing: String?

    public init(name: String?, type: String?, model: String?, since: Double?, ended: Double?, provider: String? = nil,
                phase: String? = nil, depth: Int = 0, context: Double? = nil, cost: Double? = nil, doing: String? = nil) {
        self.name = name
        self.type = type
        self.model = model
        self.since = since
        self.ended = ended
        self.provider = provider
        self.phase = phase
        self.depth = depth
        self.context = context
        self.cost = cost
        self.doing = doing
    }
}

/// A slash command the card's project defines: typed as "/" and its name.
public struct PanelCommand: Equatable, Sendable {
    public let name: String
    public let description: String?

    public init(name: String, description: String?) {
        self.name = name
        self.description = description
    }

    /// What is typed for it.
    public var typed: String { "/" + name }
    /// What it does and where a tap types it, as page.html's tip says it.
    public func hint(typedInto label: String) -> String {
        let types = "Runs \(typed) in \(label)."
        guard let description, !description.isEmpty else { return types }
        return description + (description.hasSuffix(".") ? " " : ". ") + types
    }
}

extension [PanelCommand] {
    /// The commands whose name, slash and all, or description holds `text`, in any letter case.
    public func matching(_ text: String) -> [PanelCommand] {
        let sought = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !sought.isEmpty else { return self }
        return filter { $0.typed.lowercased().contains(sought) || ($0.description ?? "").lowercased().contains(sought) }
    }
}

/// The states the daemon emits for an agent row.
public enum PanelState: String, CaseIterable, Equatable, Sendable {
    case working, blocked, idle, unknown, exited
}

public struct PanelGroup: Equatable, Sendable {
    public let name: String
    public let rows: [PanelRow]
    /// The rows the app could not read, each with why: the rest of the frame stays live without them.
    public let unreadable: [PanelUnreadableRow]

    public init(name: String, rows: [PanelRow], unreadable: [PanelUnreadableRow] = []) {
        self.name = name
        self.rows = rows
        self.unreadable = unreadable
    }
}

/// A row of the frame the app could not read: as much of it as reads (its session, its label, its depth, whether it
/// says it waits on you), where it stood among its group's rows as sent, and the refusal.
public struct PanelUnreadableRow: Equatable, Sendable {
    public let sessionID: String?
    public let label: String?
    /// A teammate (depth 1) still belongs to the card above it; a row whose depth does not read ends that card.
    public let depth: Int?
    /// Its state reads "blocked": a teammate waiting on you holds its lead in Needs you.
    public let waiting: Bool
    public let position: Int
    public let refusal: PanelEventRefusal

    public init(sessionID: String?, label: String? = nil, depth: Int? = nil, waiting: Bool = false, position: Int,
                refusal: PanelEventRefusal) {
        self.sessionID = sessionID
        self.label = label
        self.depth = depth
        self.waiting = waiting
        self.position = position
        self.refusal = refusal
    }
}

/// A camera shot in the frame. Only a stopped shot carries the Mac's explanation.
public struct PanelShot: Equatable, Sendable {
    public enum State: Equatable, Sendable {
        case working, answered, queued
        case stopped(String)
    }

    public let photo: ShotName
    public let state: State
    public let at: Double

    public init(photo: ShotName, state: State, at: Double) {
        self.photo = photo
        self.state = state
        self.at = at
    }
}

public enum PanelPhotoSend: Equatable, Sendable {
    case waiting
    case notSent(String)

    public var line: String {
        switch self {
        case .waiting: "Phone photo sends when the turn ends"
        case let .notSent(reason): "Phone photo not sent: \(reason)"
        }
    }
}

public struct PanelRow: Equatable, Sendable {
    public let sessionID: String
    public let depth: Int
    public let label: String
    public let title: String?
    public let path: String?
    public let state: PanelState?
    public let task: PanelTask?
    public let model: String?
    public let context: Double?
    public let branch: String?
    public let provider: String?
    public let question: PanelQuestion?
    public let subagents: [PanelSubagent]
    /// The turn ended while you looked elsewhere: the panel's Done.
    public let unseen: Bool
    public let workingSince: Double?
    /// Since when it waits on you.
    public let blockedSince: Double?
    /// What its last turn failed on; nil for one that ended well.
    public let stopError: String?
    /// The Mac can resume this exited session where it ran.
    public let resumable: Bool
    /// The slash commands its project defines, the most used first.
    public let commands: [PanelCommand]
    /// The Mac can read what fills its context window.
    public let contextReadable: Bool
    /// What it has under way beside its turn.
    public let work: PanelWork
    /// The session id of the card this one is partnered with.
    public let partner: String?
    /// The listeners the card's processes hold, by port.
    public let ports: [PanelPort]
    /// Why this card cannot be linked to another, in the Mac's words; nil when it can.
    public let linkRefusal: String?
    /// The pane of this Mac's tmux a terminal opens on; nil when the session runs in none (spec decision 6).
    public let tmuxPane: PanelPane?
    /// The other machine the session runs on, over ssh or et; nil for one on this Mac.
    public let host: String?
    /// The program in front of the agent in its pane (an editor, the shell of a suspended agent); nil for none.
    public let inFront: String?
    public let vim: String?
    public let photoSend: PanelPhotoSend?
    public let shots: [PanelShot]
    public let shotReplies: Bool
    /// What the taskmaster answered here since the owner's last prompt.
    public let taskmasterAnswers: [PanelTaskmasterAnswer]
    /// The taskmaster stays out of this card's folder: its questions wait for the owner.
    public let leftToOwner: Bool
    public let facts: PanelSessionFacts
    /// Claude Code's Remote Control is on in this session.
    public let remoteControl: Bool
    /// How long it has rested, in the Mac's steps: 0 for a while, 1 for long, 2 for very long.
    public let rested: Int
    /// The Mac lifts its card for its state, a question or a turn that ended unseen, out of the order it has otherwise.
    public let isLifted: Bool

    public init(sessionID: String, depth: Int, label: String, state: PanelState?, task: PanelTask?, model: String?,
                context: Double?, branch: String?, provider: String?, question: PanelQuestion? = nil,
                subagents: [PanelSubagent] = [], unseen: Bool = false, workingSince: Double? = nil,
                partner: String? = nil, ports: [PanelPort] = [], linkRefusal: String? = nil, tmuxPane: PanelPane? = nil,
                host: String? = nil, inFront: String? = nil, vim: String? = nil, photoSend: PanelPhotoSend? = nil,
                shots: [PanelShot] = [], shotReplies: Bool = false, title: String? = nil, path: String? = nil,
                taskmasterAnswers: [PanelTaskmasterAnswer] = [], leftToOwner: Bool = false, blockedSince: Double? = nil,
                stopError: String? = nil, resumable: Bool = false, commands: [PanelCommand] = [],
                contextReadable: Bool = false, work: PanelWork = PanelWork(), facts: PanelSessionFacts = PanelSessionFacts(),
                remoteControl: Bool = false, rested: Int = 0, isLifted: Bool = false) {
        self.sessionID = sessionID
        self.depth = depth
        self.label = label
        self.title = title
        self.path = path
        self.state = state
        self.task = task
        self.model = model
        self.context = context
        self.branch = branch
        self.provider = provider
        self.question = question
        self.subagents = subagents
        self.unseen = unseen
        self.workingSince = workingSince
        self.blockedSince = blockedSince
        self.stopError = stopError
        self.resumable = resumable
        self.commands = commands
        self.contextReadable = contextReadable
        self.work = work
        self.partner = partner
        self.ports = ports
        self.linkRefusal = linkRefusal
        self.tmuxPane = tmuxPane
        self.host = host
        self.inFront = inFront
        self.vim = vim
        self.photoSend = photoSend
        self.shots = shots
        self.shotReplies = shotReplies
        self.taskmasterAnswers = taskmasterAnswers
        self.leftToOwner = leftToOwner
        self.facts = facts
        self.remoteControl = remoteControl
        self.rested = rested
        self.isLifted = isLifted
    }

    public var offersCamera: Bool { takesPhoto && shotReplies }

    /// The Mac can type a photo's path into a local Claude Code prompt outside vim NORMAL mode,
    /// with no program in front, while the session is neither waiting on its owner nor exited.
    /// The Mac checks again before it types.
    public var takesPhoto: Bool {
        (provider ?? "claude") == "claude" && host == nil && state != .blocked && state != .exited && inFront == nil
            && vim != "NORMAL"
    }
}

/// A tmux pane id as a row names it and `POST /term` takes it: % and 1 to 10 ASCII digits, the gateway's `PANE_ID`.
public struct PanelPane: Equatable, Sendable {
    public let id: String

    public init?(_ id: String) {
        let digits = id.utf8.dropFirst()
        guard id.utf8.first == UInt8(ascii: "%"), (1...10).contains(digits.count), digits.allSatisfy(isASCIIDigit) else {
            return nil
        }
        self.id = id
    }
}

public struct PanelTask: Equatable, Sendable {
    /// None when the note names no title: the card shows the rest of it, as page.html does.
    public let title: String?
    public let activity: String?
    public let percent: Int?
    public let done: Bool?
    /// When the session last reported, epoch seconds.
    public let reportedAt: Double?
    /// The words are read off the agent as it works, not reported by it, so they never go stale.
    public let isLive: Bool

    public init(title: String?, activity: String?, percent: Int?, done: Bool?, reportedAt: Double? = nil, isLive: Bool = false) {
        self.title = title
        self.activity = activity
        self.percent = percent
        self.done = done
        self.reportedAt = reportedAt
        self.isLive = isLive
    }

    /// Whether nothing was reported for five minutes, so the words may no longer stand for the work going on (page.html's
    /// TASK_STALE_AFTER).
    public func isStale(now: Double) -> Bool { !isLive && done != true && (reportedAt.map { now - $0 >= 300 } ?? true) }

    /// What it said it was doing, named as its last words once the report is stale; nil without any.
    public func activityWords(now: Double) -> String? {
        guard let activity, activity.contains(where: { !$0.isWhitespace }) else { return nil }
        return isStale(now: now) ? "Last: \(activity)" : activity
    }
}

public enum PanelEventRefusal: Error, Equatable, Sendable {
    case unexpectedLine(number: Int, text: String)
    case invalidJSON(line: Int, text: String, reason: String)
    case missingField(String)
    case wrongType(path: String, expected: String, value: String)

    /// The refusal in a sentence a person can act on.
    public var notice: String {
        switch self {
        case let .unexpectedLine(number, text):
            let prefix = text.utf8.prefix(33)
            if let colon = prefix.firstIndex(of: 58), colon != prefix.startIndex,
               prefix[..<colon].allSatisfy({ (65...90).contains($0) || (97...122).contains($0) || $0 == 45 }) {
                let field = String(decoding: prefix[..<colon], as: UTF8.self)
                return "Unexpected field \(field) on live event line \(number)."
            }
            return "Expected an event or data field on live event line \(number)."
        case let .invalidJSON(line, _, reason):
            return "Invalid JSON in the data field on live event line \(line). \(reason)"
        case let .missingField(path):
            return "Missing live event field \(path)."
        case let .wrongType(path, expected, value):
            return "Expected \(expected) at live event field \(path). Received \(value)."
        }
    }
}

public enum PanelEvent: Equatable, Sendable {
    case heartbeat(fresh: Bool)
    case snapshot(PanelFrame)
    /// The Mac's current addresses, which the gateway sends first on every /live (Settled questions, "The app's
    /// search"), to save in place of the saved ones.
    case addresses(MacAddresses)
    /// An addresses event the app could not read, with why: the saved addresses stay.
    case unreadableAddresses(String)
    case ignored

    public static func decode(_ message: String) throws(PanelEventRefusal) -> Self {
        let lines = message.components(separatedBy: "\n")
        let eventIndex = lines.lastIndex(where: { $0.hasPrefix("event: ") })
        let dataIndex = lines.lastIndex(where: { $0.hasPrefix("data: ") })
        switch eventIndex.map({ lines[$0] }) {
        case "event: heartbeat":
            return decodeHeartbeat(dataIndex.map { lines[$0] })
        case "event: addresses":
            return decodeAddresses(lines.filter { $0.hasPrefix("data: ") })
        case "event: message", nil:
            break
        default:
            return .ignored
        }
        guard let dataIndex else {
            let expectedIndex = eventIndex.map { $0 + 1 } ?? 0
            let line = lines.indices.contains(expectedIndex) ? lines[expectedIndex] : ""
            throw .unexpectedLine(number: expectedIndex + 1, text: line)
        }
        let dataLine = lines[dataIndex]
        let json: Any
        do {
            json = try JSONSerialization.jsonObject(with: Data(dataLine.dropFirst(6).utf8), options: .fragmentsAllowed)
        } catch {
            let parserError = error as NSError
            let reason = parserError.userInfo[NSDebugDescriptionErrorKey] as? String
                ?? "JSON parser error \(parserError.code)."
            throw .invalidJSON(line: dataIndex + 1, text: dataLine, reason: reason)
        }
        let root = try FrameJSON(value: json, path: "").object()
        let groups = try root.required("groups").array().map { (value) throws(PanelEventRefusal) in
            let group = try value.object()
            // One row the app cannot read leaves the others live: it is set aside with why, and the frame stands.
            var rows: [PanelRow] = []
            var unreadable: [PanelUnreadableRow] = []
            for (position, value) in try group.required("rows").array().enumerated() {
                do throws(PanelEventRefusal) {
                    rows.append(try value.row())
                } catch {
                    unreadable.append(value.unreadableRow(position: position, refusal: error))
                }
            }
            return PanelGroup(name: try group.required("name").string(), rows: rows, unreadable: unreadable)
        }
        // A section that cannot be read is left out and named, and the sessions stay live: refusing the frame would
        // reconnect every 2 s for as long as the Mac kept sending it. A rebuild writes JSON null for a reading it
        // could not take.
        var unreadableSections: [PanelUnreadableSection] = []
        func section<Value>(_ name: String, nullIsAbsent: Bool = false,
                            _ read: (FrameJSON) throws(PanelEventRefusal) -> Value) -> Value? {
            guard let field = root.optional(name, nullIsAbsent: nullIsAbsent) else { return nil }
            do throws(PanelEventRefusal) {
                return try read(field)
            } catch {
                unreadableSections.append(PanelUnreadableSection(name: name, refusal: error))
                return nil
            }
        }
        let cardSettings = section("card_settings") { (field) throws(PanelEventRefusal) in try field.cardSettings() }
        let store = section("accounts") { (field) throws(PanelEventRefusal) in
            let fields = try field.object()
            let accounts = try fields.required("accounts").array().map { (value) throws(PanelEventRefusal) in
                try value.account()
            }
            // page.html offers to add the login only while no stored account is it.
            let live = try fields.optional("live", nullIsAbsent: true)?.string()
            return (accounts: accounts, loginToAdd: accounts.contains(where: \.active) ? nil : live,
                    switching: try field.switching())
        }
        let codex = section("codex", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            let fields = try field.object()
            return PanelCodex(windows: try fields.required("windows").array()
                                .map { (value) throws(PanelEventRefusal) in try value.window(label: nil) },
                              reserve: try fields.optional("reserve", nullIsAbsent: true)?.window(label: nil),
                              model: try fields.optional("model", nullIsAbsent: true)?.codexModel())
        }
        let background = section("terminal_background", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            try field.hexColour()
        }
        let update = section("update", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in try field.string() }
        // Each offer's word is one of a few: only the one that makes the offer is read.
        let statusline = section("statusline", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            try field.string() == "missing"
        }
        let tabStatus = section("tab_status", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            PanelTabStatus(rawValue: try field.string())
        }
        let pairs = section("partners") { (field) throws(PanelEventRefusal) in
            try field.array().map { (value) throws(PanelEventRefusal) in try value.pair() }
        }
        let taskmaster = section("taskmaster") { (field) throws(PanelEventRefusal) in try field.taskmaster() }
        let settingsRev = section("settings_rev") { (field) throws(PanelEventRefusal) in try field.integer() }
        let closed = section("closed_windows", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            try field.closedWindows()
        }
        let lowDisk = section("disk", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in try field.lowDisk() }
        let machines = section("hosts", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            try field.array().map { (value) throws(PanelEventRefusal) in try value.machine() }
        }
        let handOffs = section("links", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in
            try field.array().map { (value) throws(PanelEventRefusal) in try value.handOff() }
        }
        let version = section("version", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in try field.string() }
        let font = section("terminal_font", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in try field.string() }
        let repository = section("repository", nullIsAbsent: true) { (field) throws(PanelEventRefusal) in try field.string() }
        return .snapshot(PanelFrame(groups: groups, cardSettings: cardSettings, accounts: store?.accounts,
                                    loginToAdd: store?.loginToAdd, codex: codex,
                                    terminalBackground: background, update: update,
                                    offersStatusline: statusline ?? false, tabStatus: tabStatus ?? nil,
                                    pairs: pairs ?? [], taskmaster: taskmaster, settingsRev: settingsRev,
                                    closedWindows: closed, lowDisk: lowDisk, machines: machines ?? [],
                                    switching: store?.switching, handOffs: handOffs ?? [],
                                    unreadableSections: unreadableSections, version: version,
                                    readsTerminalFont: font != nil, repository: repository))
    }

    /// The gateway's addresses event, `{"l": ..., "h": ..., "t": ...}` with the QR's fields and rules, each field once
    /// on one data line, and only addresses the Mac can listen on: a set the app cannot read is named and set aside,
    /// never a refused frame, which would reconnect for as long as the Mac sent it.
    private static func decodeAddresses(_ dataLines: [String]) -> Self {
        func unreadable(_ reason: String) -> Self {
            .unreadableAddresses("The Mac's current addresses could not be read, so the saved ones stay: \(reason).")
        }
        guard dataLines.count <= 1 else { return unreadable("it carries more than one data line") }
        guard let data = dataLines.first?.dropFirst(6),
              let json = try? JSONSerialization.jsonObject(with: Data(data.utf8), options: .fragmentsAllowed),
              let fields = json as? [String: Any], let keys = topLevelKeys(data) else {
            return unreadable("it is not a JSON object")
        }
        // JSONSerialization keeps one value of a key given twice; the event says each field once.
        var seen: Set<String> = []
        if let twice = keys.first(where: { !seen.insert($0).inserted }) {
            return unreadable("it carries \(echoed(twice)) twice")
        }
        let known: [PairingLinkField] = [.local, .hostname, .tailnet]
        if let unknown = fields.keys.sorted().first(where: { key in !known.contains { $0.rawValue == key } }) {
            return unreadable("it carries the unknown field \(echoed(unknown))")
        }
        var texts: [PairingLinkField: Substring] = [:]
        for field in known {
            guard let value = fields[field.rawValue] else { continue }
            guard let text = value as? String else { return unreadable("\(field.rawValue) is not text") }
            texts[field] = text[...]
        }
        var dotted: [PairingLinkField: DottedIPv4] = [:]
        for field in [PairingLinkField.local, .tailnet] {
            guard let text = texts[field] else { continue }
            guard let address = DottedIPv4(dotted: text) else {
                return unreadable("\(field.rawValue) is not an IPv4 address")
            }
            guard address.canBeListenedOn else {
                return unreadable("\(field.rawValue) is not an address the Mac can listen on")
            }
            dotted[field] = address
        }
        var hostname: LocalHostname?
        if let text = texts[.hostname] {
            guard let name = LocalHostname(text) else { return unreadable("h is not a .local hostname") }
            hostname = name
        }
        do throws(MacAddressesProblem) {
            return .addresses(try MacAddresses(local: dotted[.local], hostname: hostname, tailnet: dotted[.tailnet]))
        } catch {
            switch error {
            case .localAndHostnameApart: return unreadable("its local address and hostname come apart")
            case .noAddress: return unreadable("it names no address")
            }
        }
    }

    /// The keys at the top level of a JSON object's text, in order and decoded, each as often as the text gives it;
    /// nil for text that ends inside a string. Read from the text, since a parsed object holds one value per key.
    private static func topLevelKeys(_ text: Substring) -> [String]? {
        // Bytes, not Characters: a quote followed by a combining mark is one Character but still a quote to JSON.
        let bytes = Array(text.utf8)
        var keys: [String] = []
        var depth = 0
        var keyNext = false
        var index = 0
        while index < bytes.count {
            switch bytes[index] {
            case UInt8(ascii: "{"):
                depth += 1
                keyNext = depth == 1
            case UInt8(ascii: "["):
                depth += 1
            case UInt8(ascii: "}"), UInt8(ascii: "]"):
                depth -= 1
            case UInt8(ascii: ",") where depth == 1:
                keyNext = true
            case UInt8(ascii: "\""):
                let start = index
                index += 1
                while index < bytes.count, bytes[index] != UInt8(ascii: "\"") {
                    if bytes[index] == UInt8(ascii: "\\") {
                        index += 1
                        guard index < bytes.count else { return nil }
                    }
                    index += 1
                }
                guard index < bytes.count else { return nil }
                if keyNext, depth == 1 {
                    guard let key = try? JSONSerialization.jsonObject(with: Data(bytes[start...index]),
                                                                      options: .fragmentsAllowed) as? String
                    else { return nil }
                    keys.append(key)
                    keyNext = false
                }
            default:
                break
            }
            index += 1
        }
        return keys
    }

    private static func decodeHeartbeat(_ dataLine: String?) -> Self {
        guard let data = dataLine,
              let json = try? JSONSerialization.jsonObject(with: Data(data.dropFirst(6).utf8), options: .fragmentsAllowed),
              let fields = json as? [String: Any],
              let fresh = fields["fresh"] as? NSNumber, CFGetTypeID(fresh) == CFBooleanGetTypeID()
        else { return .heartbeat(fresh: true) }
        return .heartbeat(fresh: fresh.boolValue)
    }
}

struct FrameFields {
    let values: [String: Any]
    let path: String

    func required(_ key: String) throws(PanelEventRefusal) -> FrameJSON {
        guard let field = optional(key) else { throw .missingField(fieldPath(key)) }
        return field
    }

    func optional(_ key: String, nullIsAbsent: Bool = false) -> FrameJSON? {
        guard let value = values[key], !(nullIsAbsent && value is NSNull) else { return nil }
        return FrameJSON(value: value, path: fieldPath(key))
    }

    private func fieldPath(_ key: String) -> String { path.isEmpty ? key : "\(path).\(key)" }
}

struct FrameJSON {
    let value: Any
    let path: String

    func object() throws(PanelEventRefusal) -> FrameFields {
        guard let fields = value as? [String: Any] else { throw wrongType("object") }
        return FrameFields(values: fields, path: path)
    }

    func array() throws(PanelEventRefusal) -> [FrameJSON] {
        guard let items = value as? [Any] else { throw wrongType("array") }
        return items.enumerated().map { FrameJSON(value: $0.element, path: "\(path)[\($0.offset)]") }
    }

    func string() throws(PanelEventRefusal) -> String {
        guard let string = value as? String else { throw wrongType("string") }
        return string
    }

    func boolean() throws(PanelEventRefusal) -> Bool {
        guard let number = value as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() else {
            throw wrongType("boolean")
        }
        return number.boolValue
    }

    func number() throws(PanelEventRefusal) -> NSNumber {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.doubleValue.isFinite else {
            throw wrongType("number")
        }
        return number
    }

    func double() throws(PanelEventRefusal) -> Double { try number().doubleValue }

    /// A number the card turns into words and bars: a finite one outside its range traps the first Int() that takes
    /// it, so it is refused here with its row or section.
    private func double(in range: ClosedRange<Double>, _ expected: String) throws(PanelEventRefusal) -> Double {
        let value = try double()
        guard range.contains(value) else { throw wrongType(expected) }
        return value
    }

    /// Epoch seconds, from 1970 to 2100.
    func time() throws(PanelEventRefusal) -> Double {
        try double(in: 0...4_102_444_800, "epoch seconds from 1970 to 2100")
    }

    /// A setting's share of a context window, 0 to 100.
    func percentage() throws(PanelEventRefusal) -> Double { try double(in: 0...100, "a percentage from 0 to 100") }

    /// A context figure: the Mac prints whatever it reads, past 100 too, so only a negative one is refused. Every
    /// word for it goes through PanelWords.whole, which holds it within ±10^15.
    func figure() throws(PanelEventRefusal) -> Double {
        try double(in: 0...Double.greatestFiniteMagnitude, "a number from 0 up")
    }

    /// A task's estimate: a whole percentage, 0 to 100.
    func wholePercentage() throws(PanelEventRefusal) -> Int {
        let value = try integer()
        guard (0...100).contains(value) else { throw wrongType("a percentage from 0 to 100") }
        return value
    }

    /// A limit window's use, which a reading can put over its allowance: 0 to 1000.
    func usage() throws(PanelEventRefusal) -> Double { try double(in: 0...1000, "a percentage from 0 to 1000") }

    func hexColour() throws(PanelEventRefusal) -> String {
        guard let text = value as? String, text.utf8.count == 7, text.first == "#",
              text.dropFirst().allSatisfy(\.isHexDigit), text.dropFirst().allSatisfy(\.isASCII) else {
            throw wrongType("#rrggbb")
        }
        return text
    }

    func row() throws(PanelEventRefusal) -> PanelRow {
        let row = try object()
        return PanelRow(sessionID: try row.required("session_id").string(),
                        depth: try row.required("depth").integer(),
                        label: try row.required("label").string(),
                        state: try row.optional("state")?.state(),
                        task: try row.optional("task")?.task(),
                        model: try row.optional("model")?.string(),
                        context: try row.optional("context")?.figure(),
                        branch: try row.optional("branch")?.string(),
                        provider: try row.optional("provider")?.string(),
                        question: try row.optional("question")?.question(),
                        subagents: try row.optional("subagents")?.array().map { (value) throws(PanelEventRefusal) in
                            try value.subagent()
                        } ?? [],
                        unseen: try row.optional("unseen")?.boolean() ?? false,
                        workingSince: try row.optional("working_since")?.time(),
                        partner: try row.optional("partner", nullIsAbsent: true)?.object().required("with").string(),
                        ports: try row.optional("ports")?.array().map { (value) throws(PanelEventRefusal) in
                            try value.port()
                        } ?? [],
                        linkRefusal: try row.optional("link_refusal", nullIsAbsent: true)?.string(),
                        tmuxPane: try row.optional("tmux_pane")?.pane(),
                        host: try row.optional("host", nullIsAbsent: true)?.string(),
                        inFront: try row.optional("in_front", nullIsAbsent: true)?.string(),
                        vim: try row.optional("vim", nullIsAbsent: true)?.string(),
                        photoSend: row.optional("photo_send")?.photoSend(),
                        shots: (try? row.optional("shots")?.array())?.compactMap { $0.shot() } ?? [],
                        shotReplies: (try? row.optional("shot_replies")?.boolean()) ?? false,
                        title: try? row.optional("title")?.string(),
                        path: try? row.optional("path")?.string(),
                        taskmasterAnswers: try row.optional("taskmaster")?.taskmasterAnswers() ?? [],
                        leftToOwner: try row.optional("taskmaster_left")?.boolean() ?? false,
                        blockedSince: try row.optional("blocked_since", nullIsAbsent: true)?.time(),
                        stopError: try row.optional("stop_error", nullIsAbsent: true)?.string(),
                        resumable: try row.optional("resumable")?.boolean() ?? false,
                        commands: try row.optional("commands", nullIsAbsent: true)?.array()
                            .map { (value) throws(PanelEventRefusal) in try value.command() } ?? [],
                        contextReadable: try row.optional("context_readable")?.boolean() ?? false,
                        work: try row.work(),
                        facts: try row.sessionFacts(),
                        remoteControl: try row.optional("remote", nullIsAbsent: true)?.string() == "on",
                        rested: try row.optional("rested")?.integer() ?? 0,
                        isLifted: row.optional("band") != nil)
    }

    private func photoSend() -> PanelPhotoSend? {
        guard let fields = try? object(), let state = try? fields.required("state").string() else { return nil }
        switch state {
        case "waiting" where fields.optional("reason") == nil: return .waiting
        case "not sent":
            guard let reason = try? fields.required("reason").string() else { return nil }
            return .notSent(reason)
        default: return nil
        }
    }

    /// An unreadable shot leaves the card and every other shot on it available.
    private func shot() -> PanelShot? {
        guard let fields = try? object(),
              let text = try? fields.required("photo").string(), let photo = ShotName(text),
              let at = try? fields.required("at").time(),
              let state = try? fields.required("state").string(),
              let reason = fields.optional("reason") else { return nil }
        let reading: PanelShot.State
        switch state {
        case "working" where reason.value is NSNull: reading = .working
        case "answered" where reason.value is NSNull: reading = .answered
        case "queued" where reason.value is NSNull: reading = .queued
        case "stopped":
            guard let words = try? reason.string() else { return nil }
            reading = .stopped(words)
        default: return nil
        }
        return PanelShot(photo: photo, state: reading, at: at)
    }

    func pane() throws(PanelEventRefusal) -> PanelPane {
        guard let pane = (value as? String).flatMap(PanelPane.init) else {
            throw wrongType("a tmux pane id: % and 1 to 10 digits")
        }
        return pane
    }

    /// A listener as the card shows it, read by what a Stop or an Open names; one the Mac would refuse to name
    /// (PanelListener) is no listener a card can show.
    func port() throws(PanelEventRefusal) -> PanelPort {
        let fields = try object()
        guard let listener = PanelListener(pid: try fields.required("pid").integer(),
                                           port: try fields.required("port").integer(),
                                           startedAt: try fields.required("started_at").integer()) else {
            throw wrongType("a listener with a pid above 1 and a port from 1 to 65535")
        }
        return PanelPort(listener: listener, program: try fields.optional("program", nullIsAbsent: true)?.string(),
                         addresses: try fields.required("addresses").array()
                             .map { (value) throws(PanelEventRefusal) in try value.string() },
                         kind: PanelPort.Kind(rawValue: try fields.required("kind").string()) ?? .other)
    }

    func taskmaster() throws(PanelEventRefusal) -> PanelTaskmaster {
        let fields = try object()
        return PanelTaskmaster(on: try fields.required("on").boolean(), wait: try fields.required("wait").integer(),
                               deciding: try fields.optional("deciding", nullIsAbsent: true)?.string(),
                               choice: try fields.optional("choice", nullIsAbsent: true)?.taskmasterChoice())
    }

    func taskmasterChoice() throws(PanelEventRefusal) -> PanelTaskmaster.Choice {
        let fields = try object()
        let pick = try fields.required("pick")
        guard let option = PanelOption(try pick.integer()) else { throw pick.wrongType("an option number from 1") }
        return PanelTaskmaster.Choice(session: try fields.required("session").string(),
                                      question: try fields.required("question").string(), pick: option,
                                      typed: try fields.required("typed").boolean())
    }

    func taskmasterAnswers() throws(PanelEventRefusal) -> [PanelTaskmasterAnswer] {
        try object().required("answers").array().map { (value) throws(PanelEventRefusal) in
            let fields = try value.object()
            return PanelTaskmasterAnswer(
                id: try fields.required("id").string(), at: try fields.required("at").time(),
                questions: try fields.required("questions").array().map { (value) throws(PanelEventRefusal) in
                    let asked = try value.object()
                    return PanelTaskmasterAnswer.Question(question: try asked.required("question").string(),
                                                          option: try asked.required("option").string(),
                                                          sure: try asked.required("sure").integer(),
                                                          rule: try asked.optional("rule")?.string())
                },
                reason: try fields.required("reason").string())
        }
    }

    /// A pair of partnered cards; its open task is read only for whether there is one.
    func pair() throws(PanelEventRefusal) -> PanelPair {
        let fields = try object()
        var lines: [String: String] = [:]
        if let given = try fields.optional("lines", nullIsAbsent: true)?.object() {
            for session in given.values.keys { lines[session] = try given.required(session).string() }
        }
        return PanelPair(upper: try fields.required("upper").string(), lower: try fields.required("lower").string(),
                         taskOpen: fields.optional("open", nullIsAbsent: true) != nil, lines: lines)
    }

    /// What reads of a row the app could not read.
    func unreadableRow(position: Int, refusal: PanelEventRefusal) -> PanelUnreadableRow {
        let fields = value as? [String: Any]
        let depth = (fields?["depth"] as? NSNumber).flatMap { number in
            CFGetTypeID(number) == CFBooleanGetTypeID() ? nil : number as? Int
        }
        return PanelUnreadableRow(sessionID: fields?["session_id"] as? String, label: fields?["label"] as? String,
                                  depth: depth, waiting: fields?["state"] as? String == "blocked", position: position,
                                  refusal: refusal)
    }

    func cardSettings() throws(PanelEventRefusal) -> PanelCardSettings {
        let fields = try object()
        return PanelCardSettings(contextThreshold: try fields.required("context_threshold").percentage(),
                                 showBranch: try fields.required("show_branch").boolean(),
                                 showModel: try fields.required("show_model").boolean(),
                                 showTask: try fields.required("show_task").boolean(),
                                 showTaskActivity: try fields.required("show_task_activity").boolean(),
                                 showTaskAge: try fields.required("show_task_age").boolean(),
                                 showTaskBar: try fields.required("show_task_bar").boolean(),
                                 showAgents: try fields.required("show_agents").boolean(),
                                 finishedWash: try fields.required("finished_wash").boolean(),
                                 projectCommands: try fields.required("project_commands").projectCommandsPlace(),
                                 showTaskList: try fields.required("show_task_list").boolean(),
                                 showShells: try fields.required("show_shells").boolean(),
                                 autoSwitch: try fields.required("auto_switch").boolean(),
                                 finishedFirst: try fields.required("finished_first").boolean())
    }

    func projectCommandsPlace() throws(PanelEventRefusal) -> PanelProjectCommandsPlace {
        guard let place = PanelProjectCommandsPlace(rawValue: try string()) else {
            throw wrongType("off, menu, card or both")
        }
        return place
    }

    func command() throws(PanelEventRefusal) -> PanelCommand {
        let fields = try object()
        return PanelCommand(name: try fields.required("name").string(),
                            description: try fields.optional("description", nullIsAbsent: true)?.string())
    }

    func closedWindows() throws(PanelEventRefusal) -> PanelClosedWindows {
        let fields = try object()
        return PanelClosedWindows(windows: try fields.required("windows").integer(),
                                  panes: try fields.required("panes").integer(),
                                  offer: try fields.required("offer").windowOffer())
    }

    func windowOffer() throws(PanelEventRefusal) -> PanelWindowOfferID {
        guard let offer = PanelWindowOfferID(try string()) else { throw wrongType("64 hex digits") }
        return offer
    }

    /// A permission gate names its tool; a question lists its options. One with neither asks nothing a card can show.
    func question() throws(PanelEventRefusal) -> PanelQuestion {
        let fields = try object()
        if let options = fields.optional("options") {
            let steps = try fields.optional("set", nullIsAbsent: true)?.array() ?? []
            return .choice(question: try fields.optional("question", nullIsAbsent: true)?.string(),
                           options: try options.array().map { (value) throws(PanelEventRefusal) in try value.string() },
                           more: try fields.optional("more")?.integer(),
                           multi: try fields.optional("multi")?.boolean() ?? false,
                           set: try steps.map { (step) throws(PanelEventRefusal) in try step.setQuestion() },
                           id: try fields.optional("id", nullIsAbsent: true)?.string(),
                           header: try fields.optional("header", nullIsAbsent: true)?.string())
        }
        return .gate(tool: try fields.required("tool").string(),
                     summary: try fields.optional("summary", nullIsAbsent: true)?.string(),
                     id: try fields.optional("id", nullIsAbsent: true)?.string(),
                     reason: try fields.optional("reason", nullIsAbsent: true)?.string())
    }

    /// One question of a set: its options, and whether it takes ticks.
    func setQuestion() throws(PanelEventRefusal) -> PanelSetQuestion {
        let fields = try object()
        return PanelSetQuestion(question: try fields.optional("question", nullIsAbsent: true)?.string(),
                                options: try fields.required("options").array().map { (value) throws(PanelEventRefusal) in
                                    try value.string()
                                },
                                multi: try fields.optional("multi")?.boolean() ?? false,
                                header: try fields.optional("header", nullIsAbsent: true)?.string())
    }

    /// The daemon writes null for a subagent field it could not read.
    func subagent() throws(PanelEventRefusal) -> PanelSubagent {
        let fields = try object()
        return PanelSubagent(name: try fields.optional("name", nullIsAbsent: true)?.string(),
                             type: try fields.optional("type", nullIsAbsent: true)?.string(),
                             model: try fields.optional("model", nullIsAbsent: true)?.string(),
                             since: try fields.optional("since", nullIsAbsent: true)?.time(),
                             ended: try fields.optional("ended", nullIsAbsent: true)?.time(),
                             provider: try fields.optional("provider", nullIsAbsent: true)?.string(),
                             phase: try fields.optional("phase", nullIsAbsent: true)?.string(),
                             depth: try fields.optional("depth", nullIsAbsent: true)?.integer() ?? 0,
                             context: try fields.optional("context", nullIsAbsent: true)?.figure(),
                             cost: try fields.optional("cost", nullIsAbsent: true)?.figure(),
                             doing: try fields.optional("doing", nullIsAbsent: true)?.string())
    }

    func account() throws(PanelEventRefusal) -> PanelAccount {
        let fields = try object()
        return PanelAccount(
            id: try fields.optional("id", nullIsAbsent: true)?.string(),
            alias: try fields.optional("alias", nullIsAbsent: true)?.string(),
            name: try fields.required("name").string(),
            active: try fields.required("active").boolean(),
            fiveHour: try fields.optional("five_hour", nullIsAbsent: true)?.window(label: "5-hour"),
            sevenDay: try fields.optional("seven_day", nullIsAbsent: true)?.window(label: "Weekly"),
            models: try fields.optional("models")?.array().map { (value) throws(PanelEventRefusal) in
                try value.window(label: nil, labelKey: "name")
            } ?? [],
            needsLogin: try fields.optional("needs_login")?.boolean() ?? false,
            outcome: try fields.optional("outcome", nullIsAbsent: true)?.string(),
            fetchedAt: try fields.optional("fetched_at", nullIsAbsent: true)?.time())
    }

    /// An account window is named by where it sits, a model's by its name, a Codex window by its label.
    func window(label: String?, labelKey: String = "label") throws(PanelEventRefusal) -> PanelWindow {
        let fields = try object()
        let pace = try fields.optional("pace", nullIsAbsent: true)?.object()
        let name: String
        if let label { name = label } else { name = try fields.required(labelKey).string() }
        return PanelWindow(label: name,
                           used: try fields.required("used").usage(),
                           resetsAt: try fields.optional("resets_at", nullIsAbsent: true)?.time(),
                           paceExpected: try pace?.required("expected").usage(),
                           aheadOfPace: try pace?.required("ahead").boolean() ?? false)
    }

    func integer() throws(PanelEventRefusal) -> Int {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.doubleValue.isFinite, let integer = number as? Int else { throw wrongType("integer") }
        return integer
    }

    func state() throws(PanelEventRefusal) -> PanelState {
        guard let text = value as? String, let state = PanelState(rawValue: text) else {
            throw wrongType("one of " + PanelState.allCases.map(\.rawValue).joined(separator: ", "))
        }
        return state
    }

    func task() throws(PanelEventRefusal) -> PanelTask {
        let fields = try object()
        // Task reports use JSON null until they have an activity or estimate.
        return PanelTask(title: try fields.optional("title", nullIsAbsent: true)?.string(),
                         activity: try fields.optional("activity", nullIsAbsent: true)?.string(),
                         percent: try fields.optional("percent", nullIsAbsent: true)?.wholePercentage(),
                         done: try fields.optional("done")?.boolean(),
                         reportedAt: try fields.optional("reported_at", nullIsAbsent: true)?.time())
    }

    func wrongType(_ expected: String) -> PanelEventRefusal {
        .wrongType(path: path.isEmpty ? "$" : path, expected: expected, value: diagnosticValue)
    }

    private var diagnosticValue: String {
        switch value {
        case is NSNull:
            return "null"
        case let string as String:
            return echoed(string)
        case let number as NSNumber:
            if CFGetTypeID(number) == CFBooleanGetTypeID() { return number.boolValue ? "true" : "false" }
            let double = number.doubleValue
            if double.isNaN { return "NaN" }
            if double.isInfinite { return double.sign == .minus ? "-infinity" : "infinity" }
            return number.stringValue
        case let items as [Any]:
            return "array with \(items.count) items"
        case let fields as [String: Any]:
            return "object with \(fields.count) fields"
        default:
            return "unrecognized value"
        }
    }
}

/// Text from the network as a notice quotes it, so whatever the Mac or a device in the path sends can neither fill the
/// screen nor hide or reorder what the notice says: in quotes, with quotes, backslashes, control characters and every
/// invisible formatting character (bidi overrides and isolates, zero-width ones, line separators) escaped, and at most
/// 80 characters shown, an escape counted as shown and never cut, "…" after it when the text goes on.
func echoed(_ text: String) -> String {
    let limit = 80
    var shown = ""
    var count = 0
    for scalar in text.unicodeScalars {
        let piece = escaped(scalar)
        guard count + piece.unicodeScalars.count <= limit else { return "\"" + shown + "\"…" }
        shown += piece
        count += piece.unicodeScalars.count
    }
    return "\"" + shown + "\""
}

/// One scalar as `echoed` shows it.
private func escaped(_ scalar: Unicode.Scalar) -> String {
    switch scalar {
    case "\"": return #"\""#
    case "\\": return #"\\"#
    case "\n": return #"\n"#
    case "\r": return #"\r"#
    case "\t": return #"\t"#
    case "\0": return #"\0"#
    default:
        switch scalar.properties.generalCategory {
        case .control, .format, .lineSeparator, .paragraphSeparator, .privateUse, .surrogate, .unassigned:
            return "\\u{\(String(scalar.value, radix: 16, uppercase: true))}"
        default:
            return String(scalar)
        }
    }
}
