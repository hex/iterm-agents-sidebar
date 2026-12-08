// ABOUTME: The terminals one view opens, one run at a time, each run's conversation kept with its own connection, so a
// ABOUTME: read acts only for the run it reads for and what an earlier connection says late changes nothing.
import Foundation

/// A view's runs of its terminal, one from each open to the end, leave or next open that ends it. Only the current
/// run has a conversation; a change asked for any other run finds none and does nothing.
public struct TerminalRuns<Connection> {
    /// One run, current from its begin() until it ends, the owner leaves or the next begin().
    public struct Run: Equatable, Sendable {
        fileprivate let number: Int
    }

    /// What a change to a run's conversation leaves to do.
    public struct Turn {
        /// What the conversation said, in order: each send is for `connection`.
        public let steps: [TerminalStep]
        /// The connection of the run that changed; nil for a run that is not current or has not dialled one.
        public let connection: Connection?
        /// The run's socket is open.
        public let opened: Bool
        /// The run ended with this change: `connection` closes once the sends before have gone.
        public let over: Bool

        fileprivate static var nothing: Turn { Turn(steps: [], connection: nil, opened: false, over: false) }
    }

    private struct Live {
        let run: Run
        var conversation: TerminalConversation?
        var connection: Connection?
    }

    private var begun = 0
    private var live: Live?

    public init() {}

    /// Starts a run, current from now -> the run, and what leaving the run before it leaves to do.
    public mutating func begin() -> (run: Run, left: Turn) {
        let left = leave()
        begun += 1
        let run = Run(number: begun)
        live = Live(run: run)
        return (run, left)
    }

    /// The Mac made `run` a terminal, spoken to through `conversation` -> false when the run is no longer current.
    public mutating func opened(_ conversation: TerminalConversation, for run: Run) -> Bool {
        guard live?.run == run else { return false }
        live?.conversation = conversation
        return true
    }

    /// `connection` is ready for `run`'s socket -> false when the run is no longer current, and the connection is
    /// the caller's to close.
    public mutating func dialled(_ connection: Connection, for run: Run) -> Bool {
        guard live?.run == run else { return false }
        live?.connection = connection
        return true
    }

    /// Applies what `run`'s own connection read, or its end, to `run`'s conversation.
    public mutating func read(_ run: Run, _ change: (inout TerminalConversation) -> [TerminalStep]) -> Turn {
        guard live?.run == run else { return .nothing }
        return act(change)
    }

    /// Applies what the owner did (typing, a new size) to the current run's conversation.
    public mutating func act(_ change: (inout TerminalConversation) -> [TerminalStep]) -> Turn {
        guard let run = live, var talk = run.conversation else { return .nothing }
        let steps = change(&talk)
        let over = talk.state == .ended
        if over { live = nil } else { live?.conversation = talk }
        return Turn(steps: steps, connection: run.connection, opened: talk.state == .open, over: over)
    }

    /// The owner left: the current run ends, its open socket closed with 1000, and no run is current.
    public mutating func leave() -> Turn {
        guard let run = live else { return .nothing }
        live = nil
        guard var talk = run.conversation else { return Turn(steps: [], connection: nil, opened: false, over: true) }
        return Turn(steps: talk.leave(), connection: run.connection, opened: false, over: true)
    }

    /// `run` ended before its conversation could say so, as when its socket's dial failed -> whether it was current.
    public mutating func end(_ run: Run) -> Bool {
        guard live?.run == run else { return false }
        live = nil
        return true
    }
}
