// ABOUTME: Verifies the phone's inactivity deadline using synthetic foreground times.
import Testing
import PhonePairing

@Test func touchingAtFourMinutesAndFiftyNineSecondsRestartsTheDeadline() {
    let start = ContinuousClock().now
    let touch = start + .seconds(299)
    var inactivity = ForegroundInactivity()
    inactivity.unlocked(at: start)
    inactivity.touched(at: touch)

    #expect(!inactivity.hasExpired(at: start + .seconds(300)))
    #expect(!inactivity.hasExpired(at: touch + .seconds(299)))
    #expect(inactivity.hasExpired(at: touch + .seconds(300)))
}

@Test func aTouchAtTheDeadlineCannotExtendTheSession() {
    let start = ContinuousClock().now
    let deadline = start + .seconds(300)
    var inactivity = ForegroundInactivity()
    inactivity.unlocked(at: start)
    inactivity.touched(at: deadline)

    #expect(inactivity.hasExpired(at: deadline))
}

@Test func aSuccessfulUnlockAfterBackgroundRestartsTheFiveMinutes() {
    let start = ContinuousClock().now
    let background = start + .seconds(297)
    let unlock = background + .seconds(3600)
    var inactivity = ForegroundInactivity()
    inactivity.unlocked(at: start)
    #expect(!inactivity.hasExpired(at: background))
    let backgroundDisablesIdleTimer = inactivity.applyScenePhase(.background)

    #expect(!backgroundDisablesIdleTimer)
    #expect(inactivity.deadline == nil)
    #expect(!inactivity.hasExpired(at: unlock))

    let activeDisablesIdleTimer = inactivity.applyScenePhase(.active)
    #expect(activeDisablesIdleTimer)
    #expect(inactivity.deadline == nil)
    inactivity.unlocked(at: unlock)
    #expect(!inactivity.hasExpired(at: unlock + .seconds(299)))
    #expect(inactivity.hasExpired(at: unlock + .seconds(300)))
}

@Test func anInactiveSceneKeepsTheDeadlineAndDisablesTheIdleTimer() {
    let start = ContinuousClock().now
    var inactivity = ForegroundInactivity()
    inactivity.unlocked(at: start)
    let activeDisablesIdleTimer = inactivity.applyScenePhase(.active)
    #expect(activeDisablesIdleTimer)
    #expect(inactivity.deadline == start + .seconds(300))

    let inactiveDisablesIdleTimer = inactivity.applyScenePhase(.inactive)
    #expect(inactiveDisablesIdleTimer)
    #expect(inactivity.deadline == start + .seconds(300))
    #expect(!inactivity.hasExpired(at: start + .seconds(299)))
    #expect(inactivity.hasExpired(at: start + .seconds(300)))
}

@Test func aNewClockHasNoDeadlineAndUnlockStartsFiveMinutes() {
    let prompt = ContinuousClock().now
    let approval = prompt + .seconds(600)
    var inactivity = ForegroundInactivity()

    #expect(inactivity.deadline == nil)
    #expect(!inactivity.hasExpired(at: approval))

    inactivity.unlocked(at: approval)
    #expect(!inactivity.hasExpired(at: approval + .seconds(299)))
    #expect(inactivity.hasExpired(at: approval + .seconds(300)))
}

@Test func aTouchWhileLockedDoesNotStartTheClock() {
    let start = ContinuousClock().now
    var inactivity = ForegroundInactivity()
    inactivity.unlocked(at: start)
    inactivity.lock()

    inactivity.touched(at: start + .seconds(1))

    #expect(inactivity.deadline == nil)
    #expect(!inactivity.hasExpired(at: start + .seconds(301)))
}
