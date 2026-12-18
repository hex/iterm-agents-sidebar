// ABOUTME: The panel's wait between looks for the Mac: a delay, or with none only the owner's Retry, which ends
// ABOUTME: either kind; a Retry made while no wait runs ends the next one at once, unless its run ends first.

import Foundation

/// How a pause ended.
public enum PanelPauseEnd: Equatable, Sendable {
    case elapsed
    case retried
}

/// The panel's pauses and the owner's Retry taps. One panel waits on it at a time. Each pause waits on a
/// continuation of its own: a stream shared by every pause ends for good once a pause that its delay ended cancels
/// its wait, after which every later pause would end at once.
public final class PanelPause: @unchecked Sendable {
    private let lock = NSLock()
    private var waiting: CheckedContinuation<Void, Never>?
    private var pending = false

    public init() {}

    /// Whether a pause is waiting for a Retry now.
    var awaitsRetry: Bool { lock.withLock { waiting != nil } }

    /// The owner's Retry: ends the pause that runs, or else the next one.
    public func retry() {
        let waiter = lock.withLock {
            defer { waiting = nil }
            if waiting == nil { pending = true }
            return waiting
        }
        waiter?.resume()
    }

    /// Forgets a Retry kept for the next pause: the run it was tapped in ended, by a lock or the background, and the
    /// next run looks at once anyway.
    public func forgetKeptRetry() {
        lock.withLock { pending = false }
    }

    /// Waits `delay` on `clock`, or with none until a Retry, which also ends a wait with one -> how it ended.
    public func wait(upTo delay: Duration?, clock: any Clock<Duration> = ContinuousClock()) async throws -> PanelPauseEnd {
        let end = try await withThrowingTaskGroup(of: PanelPauseEnd.self) { group in
            if let delay {
                group.addTask {
                    try await clock.sleep(for: delay)
                    return .elapsed
                }
            }
            group.addTask {
                await self.retried()
                return .retried
            }
            defer { group.cancelAll() }
            return try await group.next()!
        }
        try Task.checkCancellation()
        return end
    }

    /// Returns at the next Retry, at once for one made since the last pause, or when cancelled.
    private func retried() async {
        await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                let now = lock.withLock {
                    if Task.isCancelled { return true }
                    if pending {
                        pending = false
                        return true
                    }
                    waiting = continuation
                    return false
                }
                if now { continuation.resume() }
            }
        } onCancel: {
            let waiter = lock.withLock {
                defer { waiting = nil }
                return waiting
            }
            waiter?.resume()
        }
    }
}
