// ABOUTME: The panel's looks for the Mac: the pause after each look, Retry while the Mac is not found or no longer
// ABOUTME: accepts this device, and a card left clear on every way out of the loop, a cancellation included.

import Foundation
@testable import PhonePairing
import Testing

/// A wait in these tests that took 2 s.
private struct NeverCame: Error {}

/// Waits up to 2 s for `condition`.
private func until(isolation: isolated (any Actor)? = #isolation, _ condition: () -> Bool) async throws {
    let deadline = ContinuousClock.now + .seconds(2)
    while !condition() {
        guard ContinuousClock.now < deadline else { throw NeverCame() }
        try await Task.sleep(for: .milliseconds(1))
    }
}

/// A clock that records each sleep asked for and ends it only once the test lets it go.
private final class HeldClock: Clock, @unchecked Sendable {
    struct Instant: InstantProtocol {
        let offset: Duration
        func advanced(by duration: Duration) -> Instant { Instant(offset: offset + duration) }
        func duration(to other: Instant) -> Duration { other.offset - offset }
        static func < (left: Instant, right: Instant) -> Bool { left.offset < right.offset }
    }

    private let lock = NSLock()
    private var asked: [Duration] = []
    private var released = 0
    var requested: [Duration] { lock.withLock { asked } }
    var now: Instant { Instant(offset: .zero) }
    var minimumResolution: Duration { .zero }

    func sleep(until deadline: Instant, tolerance: Duration?) async throws {
        let mine = lock.withLock { asked.append(deadline.offset); return asked.count }
        while lock.withLock({ released < mine }) { try await Task.sleep(for: .milliseconds(1)) }
    }

    func letGo(_ count: Int) { lock.withLock { released = count } }
}

/// One panel loop over a script of look ends, recording what it did; a look past the script does as `after` says.
@MainActor
private final class Loop {
    /// What a look past the script does.
    enum After {
        /// Reaches the Mac, as a probe answered and a live stream that opened do, and holds there until cancelled.
        case reachesAndHolds
        /// Holds, reaching nothing, until cancelled.
        case holds
        /// Ends with this as its task is cancelled, as a look whose last step ignores the cancellation does.
        case endsAsCancelled(PanelAttemptEnd)
    }

    let pause = PanelPause()
    let clock = HeldClock()
    private(set) var looks = 0
    private(set) var cards: [MacReachCard] = []
    private(set) var pauses = 0
    private let ends: [PanelAttemptEnd]
    private let after: After
    private var task: Task<Void, any Error>?

    init(_ ends: [PanelAttemptEnd], after: After = .reachesAndHolds) {
        self.ends = ends
        self.after = after
    }

    var card: MacReachCard? { cards.last }

    func start() {
        task = Task {
            try await PanelLoop.run(pause: pause, clock: clock, attempt: { reached in
                looks += 1
                guard looks <= ends.count else {
                    switch after {
                    case .reachesAndHolds:
                        reached()
                        reached()
                    case .holds:
                        break
                    case let .endsAsCancelled(end):
                        try? await Task.sleep(for: .seconds(60))
                        return end
                    }
                    try await Task.sleep(for: .seconds(60))
                    throw NeverCame()
                }
                return ends[looks - 1]
            }, paused: { pauses += 1 }, card: { self.cards.append($0) })
        }
    }

    /// Cancels the loop and waits up to 2 s for it to end: a loop that outlives its cancellation fails the test.
    func stop() async throws {
        guard let task else { return }
        task.cancel()
        try await bounded(Task<Void, any Error> { _ = await task.result })
    }
}

@Test @MainActor
func aLookTheMacNoLongerAcceptsShowsWhyUntilRetryAndThenLooksAgain() async throws {
    let loop = Loop([.scanAgain(.notPaired), .streamClosed])
    loop.start()
    try await until { loop.card == MacReachCard(notAccepted: .notPaired) }
    #expect(loop.card?.shown(cannotReachMac: false) == true)
    // It waits for the owner, not for a clock.
    try await Task.sleep(for: .milliseconds(50))
    #expect(loop.looks == 1)
    #expect(loop.clock.requested == [])
    try await until { loop.pause.awaitsRetry }
    loop.pause.retry()
    try await until { loop.looks == 2 }
    #expect(loop.card == .clear)
    try await loop.stop()
}

@Test @MainActor
func aCancellationWhileTheMacNoLongerAcceptsThisDeviceLeavesTheCardClear() async throws {
    let loop = Loop([.scanAgain(.notPaired)])
    loop.start()
    try await until { loop.pause.awaitsRetry }
    #expect(loop.card == MacReachCard(notAccepted: .notPaired))
    // A lock or a move to the background cancels the panel's task: the next run starts with nothing on the card.
    try await loop.stop()
    #expect(loop.card == .clear)
}

@Test @MainActor
func aLookThatFindsNoMacOffersRetryAndLooksAgainAfterFiveSecondsOrAtOnceOnRetry() async throws {
    let loop = Loop([.macNotFound, .macNotFound, .streamClosed])
    loop.start()
    try await until { loop.clock.requested == [.seconds(5)] }
    #expect(loop.card == MacReachCard(macNotFound: true))
    #expect(loop.card?.shown(cannotReachMac: false) == true)
    loop.clock.letGo(1)
    try await until { loop.clock.requested == [.seconds(5), .seconds(5)] }
    #expect(loop.looks == 2)
    try await until { loop.pause.awaitsRetry }
    loop.pause.retry()
    // The third look ended the stream: no card, and the next look in 2 s.
    try await until { loop.clock.requested == [.seconds(5), .seconds(5), .seconds(2)] }
    #expect(loop.looks == 3)
    #expect(loop.card == .clear)
    #expect(loop.pauses == 3)
    try await loop.stop()
}

@Test @MainActor
func aCancellationWhileTheMacIsNotFoundLeavesTheCardClear() async throws {
    let loop = Loop([.macNotFound])
    loop.start()
    try await until { loop.clock.requested == [.seconds(5)] }
    #expect(loop.card == MacReachCard(macNotFound: true))
    try await loop.stop()
    #expect(loop.card == .clear)
}

@Test
func theCardIsUpOnlyWhileItHasSomethingToSay() {
    #expect(MacReachCard.clear.shown(cannotReachMac: false) == false)
    #expect(MacReachCard.clear.shown(cannotReachMac: true) == true)
    #expect(MacReachCard(macNotFound: true).shown(cannotReachMac: false) == true)
    #expect(MacReachCard(notAccepted: .notPaired).shown(cannotReachMac: false) == true)
}

@Test @MainActor
func reachingTheMacTakesMacNotFoundOffTheCardOnce() async throws {
    let loop = Loop([.macNotFound])
    loop.start()
    try await until { loop.clock.requested == [.seconds(5)] }
    loop.clock.letGo(1)
    try await until { loop.looks == 2 && loop.card == .clear }
    // Each reply reaches the Mac; only the first changes the card.
    #expect(loop.cards == [MacReachCard(macNotFound: true), .clear])
    try await loop.stop()
    #expect(loop.cards == [MacReachCard(macNotFound: true), .clear])
}

@Test @MainActor
func retryTakesTheNoLongerAcceptsCardDownAtOnceWhileTheNextLookRuns() async throws {
    let loop = Loop([.scanAgain(.notPaired)], after: .holds)
    loop.start()
    try await until { loop.pause.awaitsRetry }
    loop.pause.retry()
    try await until { loop.looks == 2 }
    // The second look has neither reached the Mac nor ended, and the card is already down.
    #expect(loop.card == .clear)
    try await loop.stop()
}

@Test @MainActor
func aLookThatEndsAsTheLoopIsCancelledIsNotFollowedByAPause() async throws {
    let loop = Loop([], after: .endsAsCancelled(.streamClosed))
    loop.start()
    try await until { loop.looks == 1 }
    try await loop.stop()
    // A lock or the background cancelled the panel: nothing marks the frame stale after the lock cleared it.
    #expect(loop.pauses == 0)
    #expect(loop.clock.requested == [])
}

@Test @MainActor
func aRetryKeptFromARunThatEndedDoesNotEndTheNextRunsFirstPause() async throws {
    let loop = Loop([], after: .holds)
    loop.start()
    try await until { loop.looks == 1 }
    // Tapped while the look runs: kept for the pause after it, which a lock never lets come.
    loop.pause.retry()
    try await loop.stop()
    let next = Task { try await loop.pause.wait(upTo: nil, clock: loop.clock) }
    try await until { loop.pause.awaitsRetry }
    loop.pause.retry()
    #expect(try await bounded(next) == .retried)
}
