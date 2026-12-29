// ABOUTME: What the frame says of the Mac itself: low disk, the machines its panes reach, and its account switches,
// ABOUTME: with the line each puts over the sessions.
import Foundation

/// The Mac's disk is nearly full: what is free, and the sessions whose folders took the most in the last day.
public struct PanelLowDisk: Equatable, Sendable {
    public struct Writer: Equatable, Sendable {
        public let sessionID: String
        public let gigabytes: Double

        public init(sessionID: String, gigabytes: Double) {
            self.sessionID = sessionID
            self.gigabytes = gigabytes
        }
    }

    public let freeGigabytes: Int
    public let writers: [Writer]

    public init(freeGigabytes: Int, writers: [Writer]) {
        self.freeGigabytes = freeGigabytes
        self.writers = writers
    }
}

/// A machine the Mac's panes reach, the Mac itself first. The frame lists them only beside another machine.
public struct PanelMachine: Equatable, Sendable {
    public let name: String
    public let local: Bool
    public let agents: Int
    /// When its sessions last reported, by its own clock.
    public let reportedAt: Double?
    /// Why the Mac cannot reach it now, in the Mac's words; nil while a pane holds the connection.
    public let unreachable: String?

    public init(name: String, local: Bool = false, agents: Int, reportedAt: Double? = nil, unreachable: String? = nil) {
        self.name = name
        self.local = local
        self.agents = agents
        self.reportedAt = reportedAt
        self.unreachable = unreachable
    }

    /// page.html's sentence for it: its agents, then for another machine its connection and its last event's age.
    public func said(now: Double) -> String {
        let count = PanelWords.counted(agents, "agent")
        if local { return "This Mac: \(count)" }
        let link = unreachable.map { $0.prefix(1).uppercased() + $0.dropFirst() } ?? "A pane on this Mac holds the connection"
        return "\(count). \(link)"
            + (reportedAt.map { ". Last event \(PanelWords.reportAge(since: $0, now: now)) ago" } ?? "")
    }
}

/// How the Mac's Claude accounts change: the last switch, where the next would go, the models no account has left, and
/// why the accounts are missing when they are.
public struct PanelSwitching: Equatable, Sendable {
    public struct Last: Equatable, Sendable {
        public let to: String
        public let at: Double
        /// What brought it on; nil for one made by hand.
        public let why: String?
        /// The Mac chose it.
        public let automatic: Bool

        public init(to: String, at: Double, why: String?, automatic: Bool) {
            self.to = to
            self.at = at
            self.why = why
            self.automatic = automatic
        }
    }

    /// The switch the Mac sees coming, by where it would go.
    public enum Coming: Equatable, Sendable {
        case soon(to: String)
        /// Every other account is nearly full too: it waits until this one is about to fill.
        case late(to: String)
        /// The emptier account needs a login first.
        case needsLogin(String)
        case nowhere

        /// The chip's words on page.html.
        public var words: String {
            switch self {
            case let .soon(name): "→ \(name) soon"
            case let .late(name): "→ \(name) near 100%"
            case let .needsLogin(name): "log in to \(name)"
            case .nowhere: "no better account"
            }
        }
    }

    /// The last switch on one line, as page.html's: where to, what brought it on, whether the Mac chose it, how long ago.
    public func lastWords(now: Double) -> String? {
        last.map { last in
            ["Switched to \(last.to)", last.why ?? "by hand", last.automatic ? "auto" : nil,
             "\(PanelWords.reportAge(since: last.at, now: now)) ago"].compactMap { $0 }.joined(separator: " · ")
        }
    }

    /// A model's limit that is full on every account, and the account whose limit comes back first.
    public struct Exhausted: Equatable, Sendable {
        public let model: String
        public let account: String
        public let resetsAt: Double?

        public init(model: String, account: String, resetsAt: Double?) {
            self.model = model
            self.account = account
            self.resetsAt = resetsAt
        }

        public func said(now: Double) -> String {
            "\(model) is at 100% on every account"
                + (resetsAt.map { "; back when \(account) resets in \(PanelWords.forHumans($0 - now))" } ?? "")
        }
    }

    public let last: Last?
    public let coming: Coming?
    /// Why a switch is coming, in the Mac's words.
    public let why: String?
    public let exhausted: [Exhausted]
    /// Why the accounts could not be read.
    public let error: String?

    public init(last: Last? = nil, coming: Coming? = nil, why: String? = nil, exhausted: [Exhausted] = [],
                error: String? = nil) {
        self.last = last
        self.coming = coming
        self.why = why
        self.exhausted = exhausted
        self.error = error
    }
}

/// A one-time hand-off between two cards, from the moment it is asked to its end.
public struct PanelHandOff: Equatable, Sendable {
    public enum State: String, Equatable, Sendable {
        case asked, sent, delivered, refused, expired
    }

    public let from: String
    public let to: String
    public let fromLabel: String
    public let toLabel: String
    public let state: State
    public let reason: String?
    /// The card whose next prompt it waits for.
    public let waitsFor: String?

    public init(from: String, to: String, fromLabel: String, toLabel: String, state: State, reason: String? = nil,
                waitsFor: String? = nil) {
        self.from = from
        self.to = to
        self.fromLabel = fromLabel
        self.toLabel = toLabel
        self.state = state
        self.reason = reason
        self.waitsFor = waitsFor
    }

    /// page.html's line for it on the card `session`; nil where it has nothing to say there.
    public func line(on session: String) -> String? {
        if session == from {
            switch state {
            case .asked: return "Asked to send to “\(toLabel)”" + (waitsFor == from ? "; waits for your next prompt here" : "")
            case .sent: return waitsFor == to ? "Sent; waits for your next prompt in “\(toLabel)”" : "Sent"
            case .delivered: return "Delivered to “\(toLabel)”"
            case .refused: return "Refused: \(reason ?? "no reason given")"
            case .expired: return "Expired"
            }
        }
        return session == to && state == .delivered ? "From “\(fromLabel)”" : nil
    }
}

/// Something of the Mac that needs you, on one line over the sessions; a tap opens the rest of it.
public enum PanelWarning: Equatable, Identifiable, Sendable {
    case lowDisk(PanelLowDisk)
    case unreachable(PanelMachine)
    /// An account whose login was refused.
    case login(PanelAccount)

    /// What it warns of, which stays while its figures move.
    public var id: String {
        switch self {
        case .lowDisk: "disk"
        case let .unreachable(machine): "machine \(machine.name)"
        case let .login(account): "login \(account.id ?? account.name)"
        }
    }

    public var words: String {
        switch self {
        case let .lowDisk(disk): "\(disk.freeGigabytes) GB free on this Mac"
        case let .unreachable(machine): "\(machine.name) is not connected"
        case let .login(account): "Log in to \(account.name) again"
        }
    }
}

extension PanelFrame {
    /// What the Mac warns of, the disk first: it stops every session.
    public var warnings: [PanelWarning] {
        (lowDisk.map { [.lowDisk($0)] } ?? []) + machines.filter { $0.unreachable != nil }.map(PanelWarning.unreachable)
            + (accounts ?? []).filter(\.needsLogin).map(PanelWarning.login)
    }

    /// The sessions whose folders took the most, with what each took; one whose card is gone is left out.
    public var diskWriters: [(row: PanelRow, gigabytes: Double)] {
        (lowDisk?.writers ?? []).compactMap { writer in row(writer.sessionID).map { ($0, writer.gigabytes) } }
    }

    /// The line a card carries about a task between partners or a hand-off, as page.html picks it: the pair's first.
    public func handOff(on session: String) -> String? {
        pairs.lazy.compactMap { $0.lines[session] }.first ?? handOffs.lazy.compactMap { $0.line(on: session) }.first
    }

    /// The row a session has anywhere in the frame.
    public func row(_ session: String) -> PanelRow? {
        groups.lazy.flatMap(\.rows).first { $0.sessionID == session }
    }
}
