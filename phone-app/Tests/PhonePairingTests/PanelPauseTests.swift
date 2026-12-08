// ABOUTME: The panel's pause between looks for the Mac: its delay, the owner's Retry, a Retry that comes while no
// ABOUTME: pause runs, and a cancelled pause; every wait here is bounded, so a broken pause fails instead of hanging.

import Foundation
@testable import PhonePairing
import Testing

/// A wait in these tests that took 2 s: the pause under test never ended.
private struct PauseNeverEnded: Error {}

/// A clock whose sleeps end only once the test lets them go, so a pause that ends any other way shows.
private final class HeldClock: Clock, @unchecked Sendable {
    struct Instant: InstantProtocol {
        let offset: Duration
        func advanced(by duration: Duration) -> Instant { Instant(offset: offset + duration) }
        func duration(to other: Instant) -> Duration { other.offset - offset }
        static func < (left: Instant, right: Instant) -> Bool { left.offset < right.offset }
    }

    private let lock = NSLock()
    private var asked = 0
    private var released = 0
    var now: Instant { Instant(offset: .zero) }
    var minimumResolution: Duration { .zero }

    func sleep(until deadline: Instant, tolerance: Duration?) async throws {
        let mine = lock.withLock { asked += 1; return asked }
        while lock.withLock({ released < mine }) { try await Task.sleep(for: .milliseconds(1)) }
    }

    /// Waits up to 2 s for the `count`th sleep to be asked for, then ends it.
    func letGo(_ count: Int) async throws {
        let deadline = ContinuousClock.now + .seconds(2)
        while lock.withLock({ asked < count }) {
            guard ContinuousClock.now < deadline else { throw PauseNeverEnded() }
            try await Task.sleep(for: .milliseconds(1))
        }
        lock.withLock { released = count }
    }
}

/// Waits up to 2 s for `condition`.
private func until(_ condition: () -> Bool) async throws {
    let deadline = ContinuousClock.now + .seconds(2)
    while !condition() {
        guard ContinuousClock.now < deadline else { throw PauseNeverEnded() }
        try await Task.sleep(for: .milliseconds(1))
    }
}

@Test
func aPauseAfterOneThatItsDelayEndedStillWaitsItsWholeDelay() async throws {
    let pause = PanelPause()
    let clock = HeldClock()
    for count in 1...3 {
        let waiting = Task { try await pause.wait(upTo: .seconds(5), clock: clock) }
        try await clock.letGo(count)
        #expect(try await bounded(waiting) == .elapsed)
    }
}

@Test
func aRetryEndsAPauseWithNoDelayEveryTime() async throws {
    let pause = PanelPause()
    let clock = HeldClock()
    let first = Task { try await pause.wait(upTo: .seconds(5), clock: clock) }
    try await clock.letGo(1)
    #expect(try await bounded(first) == .elapsed)
    for _ in 1...2 {
        let waiting = Task { try await pause.wait(upTo: nil, clock: clock) }
        try await until { pause.awaitsRetry }
        pause.retry()
        #expect(try await bounded(waiting) == .retried)
    }
}

@Test
func aRetryMadeWhileNoPauseRunsEndsTheNextPauseAtOnceAndOnlyThatOne() async throws {
    let pause = PanelPause()
    let clock = HeldClock()
    pause.retry()
    pause.retry()
    #expect(try await bounded(Task { try await pause.wait(upTo: .seconds(5), clock: clock) }) == .retried)
    let next = Task { try await pause.wait(upTo: .seconds(5), clock: clock) }
    // The pause above ended before its sleep was let go; this one's sleep is the second asked for.
    try await clock.letGo(2)
    #expect(try await bounded(next) == .elapsed)
}

@Test(arguments: [nil, Duration.seconds(5)])
func aCancelledPauseThrowsTheCancellationAndATapAfterItEndsTheNextPause(delay: Duration?) async throws {
    let pause = PanelPause()
    let clock = HeldClock()
    let waiting = Task { try await pause.wait(upTo: delay, clock: clock) }
    try await until { pause.awaitsRetry }
    waiting.cancel()
    await #expect(throws: CancellationError.self) { try await bounded(waiting) }
    // The cancelled pause took no Retry with it.
    pause.retry()
    #expect(try await bounded(Task { try await pause.wait(upTo: nil, clock: clock) }) == .retried)
}

@Test(arguments: [nil, Duration.seconds(5)])
func aPauseBegunInACancelledTaskThrowsTheCancellationAtOnce(delay: Duration?) async throws {
    let pause = PanelPause()
    let clock = HeldClock()
    let waiting = Task {
        withUnsafeCurrentTask { $0?.cancel() }
        return try await pause.wait(upTo: delay, clock: clock)
    }
    await #expect(throws: CancellationError.self) { try await bounded(waiting) }
    #expect(pause.awaitsRetry == false)
}

@Test
func aForgottenRetryEndsNoPause() async throws {
    let pause = PanelPause()
    let clock = HeldClock()
    pause.retry()
    pause.forgetKeptRetry()
    let waiting = Task { try await pause.wait(upTo: .seconds(5), clock: clock) }
    try await clock.letGo(1)
    #expect(try await bounded(waiting) == .elapsed)
}
