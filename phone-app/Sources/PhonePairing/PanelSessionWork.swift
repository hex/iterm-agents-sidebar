// ABOUTME: What a session has under way beside its turn: its open tasks, the commands it left running, its scheduled
// ABOUTME: prompts, what its processes and folders take of the Mac, and its prompt cache, with the card's words for each.
import Foundation

/// A command a session left running in the background: the short form a line shows, and the whole of it.
public struct PanelShell: Equatable, Sendable {
    public let label: String
    public let command: String

    public init(label: String, command: String) {
        self.label = label
        self.command = command
    }
}

/// An open item of the checklist a session keeps.
public struct PanelOpenTask: Equatable, Sendable {
    public let id: String
    public let subject: String
    /// What the session says it does for it; nil when it names nothing.
    public let doing: String?
    public let started: Bool

    public init(id: String, subject: String, doing: String?, started: Bool) {
        self.id = id
        self.subject = subject
        self.doing = doing
        self.started = started
    }

    /// A started item says what is being done, an open one what it is.
    public var words: String { started ? doing ?? subject : subject }
}

/// A prompt a session has scheduled to wake it.
public struct PanelCron: Equatable, Sendable {
    public let id: String
    public let prompt: String
    public let recurring: Bool
    /// When it runs, in the Mac's words: "every 10 min", "once at 13:31", "due".
    public let when: String
    /// Its next run, epoch seconds; nil when the Mac cannot read its schedule.
    public let next: Double?
    /// A one-shot whose run has passed.
    public let due: Bool

    public init(id: String, prompt: String, recurring: Bool, when: String, next: Double?, due: Bool = false) {
        self.id = id
        self.prompt = prompt
        self.recurring = recurring
        self.when = when
        self.next = next
        self.due = due
    }
}

/// What a session's folders took on in the last day: the largest places, and the rest too small to name.
public struct PanelDiskUse: Equatable, Sendable {
    public struct Place: Equatable, Sendable {
        /// Its folder's or file's own name, and the folder that holds it.
        public let name: String
        public let parent: String
        public let gigabytes: Double

        public init(name: String, parent: String, gigabytes: Double) {
            self.name = name
            self.parent = parent
            self.gigabytes = gigabytes
        }
    }

    public let gigabytes: Double
    public let places: [Place]
    public let restGigabytes: Double

    public init(gigabytes: Double, places: [Place], restGigabytes: Double) {
        self.gigabytes = gigabytes
        self.places = places
        self.restGigabytes = restGigabytes
    }
}

/// What the Mac calls heavy about a session, with its figure and the program in its tree that takes the most.
public enum PanelAlarm: Equatable, Sendable {
    case cpu(percent: Int, top: String?)
    case memory(gigabytes: Double, top: String?)
    case disk(PanelDiskUse)

    /// The chip's word on the card.
    public var word: String {
        switch self {
        case .cpu: "CPU"
        case .memory: "Mem"
        case .disk: "Disk"
        }
    }

    /// The chip as VoiceOver reads it.
    public var spoken: String {
        switch self {
        case .cpu: "high CPU"
        case .memory: "high memory"
        case .disk: "a lot written to disk"
        }
    }

    /// Its row's name in the tray.
    public var title: String {
        switch self {
        case .cpu: "CPU"
        case .memory: "Memory"
        case .disk: "Disk"
        }
    }

    /// What its page in the tray opens with.
    public var sentence: String {
        switch self {
        case let .cpu(percent, top):
            "Its processes are using \(percent)% CPU" + (top.map { ", most of it \($0)" } ?? "") + "."
        case let .memory(gigabytes, top):
            "Its processes hold \(PanelWords.gigabytes(gigabytes)) of memory" + (top.map { ", most of it \($0)" } ?? "") + "."
        case let .disk(use):
            "Its folders hold \(PanelWords.gigabytes(use.gigabytes)) written in the last 24 hours."
        }
    }

    /// Its row's figure in the tray: "6.2 GB · node".
    public var figure: String {
        switch self {
        case let .cpu(percent, top): ["\(percent)%", top].compactMap { $0 }.joined(separator: " · ")
        case let .memory(gigabytes, top): [PanelWords.gigabytes(gigabytes), top].compactMap { $0 }.joined(separator: " · ")
        case let .disk(use): PanelWords.gigabytes(use.gigabytes) + " in 24 hours"
        }
    }
}

/// The part of a session's prompt cache a card may have to speak of: when it goes cold, and the tokens the next prompt
/// then sends again.
public struct PanelCache: Equatable, Sendable {
    public let coldAt: Double
    public let rebuildTokens: Double?

    public init(coldAt: Double, rebuildTokens: Double?) {
        self.coldAt = coldAt
        self.rebuildTokens = rebuildTokens
    }

    /// page.html's words once it is cold; a warm cache says nothing.
    public func cold(now: Double) -> String? {
        guard coldAt < now else { return nil }
        guard let rebuildTokens, rebuildTokens > 0 else { return "cold" }
        return "cold, \(PanelWords.tokens(rebuildTokens)) to rebuild"
    }
}

/// What a row carries of all that, and of where its session stands: what the agent calls the session and says it does,
/// the worktree's own session, and what a plain terminal runs.
public struct PanelWork: Equatable, Sendable {
    /// The agent's own name for the session, and what it says it does now; a report of the session's own comes first.
    public var topic: String?
    public var doing: String?
    public var tasks: [PanelOpenTask]
    public var tasksDone: Int
    public var shells: [PanelShell]
    public var crons: [PanelCron]
    /// What the Mac calls heavy about it, in the Mac's order.
    public var alarms: [PanelAlarm]
    public var cache: PanelCache?
    /// Its account's windows as its own status line last read them, for a Mac that stores no account.
    public var fiveHour: PanelWindow?
    public var weekly: PanelWindow?
    /// Why the Mac would not type an answer into its pane, for a session on another machine.
    public var answerRefusal: String?
    /// The session whose repository this one's worktree belongs to.
    public var worktreeOf: String?
    /// The command a plain terminal runs now.
    public var job: String?

    public init(topic: String? = nil, doing: String? = nil, tasks: [PanelOpenTask] = [], tasksDone: Int = 0,
                shells: [PanelShell] = [], crons: [PanelCron] = [], alarms: [PanelAlarm] = [], cache: PanelCache? = nil,
                fiveHour: PanelWindow? = nil, weekly: PanelWindow? = nil, answerRefusal: String? = nil,
                worktreeOf: String? = nil, job: String? = nil) {
        self.topic = topic
        self.doing = doing
        self.tasks = tasks
        self.tasksDone = tasksDone
        self.shells = shells
        self.crons = crons
        self.alarms = alarms
        self.cache = cache
        self.fiveHour = fiveHour
        self.weekly = weekly
        self.answerRefusal = answerRefusal
        self.worktreeOf = worktreeOf
        self.job = job
    }
}

/// One count on a card's quiet line, in the order the line gives them.
public enum PanelWorkCount: Equatable, Sendable {
    case tasks(Int), commands(Int), scheduled(Int)

    public var words: String {
        switch self {
        case let .tasks(count): "\(count) open"
        case let .commands(count): "\(count) running"
        case let .scheduled(count): "\(count) scheduled"
        }
    }

    public var spoken: String {
        switch self {
        case let .tasks(count): PanelWords.counted(count, "open task")
        case let .commands(count): "\(PanelWords.counted(count, "command")) running"
        case let .scheduled(count): PanelWords.counted(count, "scheduled prompt")
        }
    }
}

extension PanelRow {
    /// The open tasks a card and its tray show, the started ones first, each run in the list's own order.
    public func openTasks(_ settings: PanelCardSettings) -> [PanelOpenTask] {
        guard settings.showTask, settings.showTaskList else { return [] }
        return work.tasks.filter(\.started) + work.tasks.filter { !$0.started }
    }

    /// The running commands a card and its tray show.
    public func runningCommands(_ settings: PanelCardSettings) -> [PanelShell] { settings.showShells ? work.shells : [] }

    public func workCounts(_ settings: PanelCardSettings) -> [PanelWorkCount] {
        let tasks = openTasks(settings).count, commands = runningCommands(settings).count
        return (tasks > 0 ? [.tasks(tasks)] : []) + (commands > 0 ? [.commands(commands)] : [])
            + (work.crons.isEmpty ? [] : [.scheduled(work.crons.count)])
    }

    /// The tasks row's figure in the tray: "27 open, 11 started".
    public func tasksFigure(_ settings: PanelCardSettings) -> String {
        let open = openTasks(settings)
        let started = open.filter(\.started).count
        return started > 0 ? "\(open.count) open, \(started) started" : "\(open.count) open"
    }

    /// The scheduled row's figure in the tray: the run that comes first, or how many there are when none can be told.
    public func scheduledFigure(now: Double) -> String {
        if work.crons.contains(where: \.due) { return "due" }
        guard let next = work.crons.compactMap(\.next).min() else { return "\(work.crons.count)" }
        return next > now ? "next in \(PanelWords.untilReset(at: next, now: now))" : "due"
    }
}
