// ABOUTME: Which run of the panel's look for the Mac is current, so the reply to a request a run sent changes the
// ABOUTME: panel's state only while that run goes on, never after a lock or the background ended it.
import Foundation

/// The panel's runs, one from each start of its look for the Mac to the lock or background that ends it.
public struct PanelRuns: Sendable {
    /// One run, current from its begin() until the next begin() or end().
    public struct Run: Equatable, Sendable {
        fileprivate let number: Int
    }

    private var begun = 0
    private var current: Run?

    public init() {}

    /// Starts a run -> the run, which is current from now.
    public mutating func begin() -> Run {
        begun += 1
        let run = Run(number: begun)
        current = run
        return run
    }

    /// Ends the current run: none is current until the next begin().
    public mutating func end() {
        current = nil
    }

    public func isCurrent(_ run: Run) -> Bool {
        current == run
    }
}
