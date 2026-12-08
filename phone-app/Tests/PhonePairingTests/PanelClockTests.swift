// ABOUTME: Checks the clock a card's ages read: the wall clock while frames arrive, held where it was once they stop.
import Testing
@testable import PhonePairing

@Test func agesCountWhileFramesArriveAndHoldWhileTheFrameIsStale() {
    var clock = PanelClock()
    #expect(clock.reading(1_796_000_000) == 1_796_000_000)
    clock.markStale(at: 1_796_000_010)
    #expect(clock.reading(1_796_000_500) == 1_796_000_010)
    // A second stale mark while already stale keeps the first moment: the frame went stale then.
    clock.markStale(at: 1_796_000_400)
    #expect(clock.reading(1_796_000_500) == 1_796_000_010)
    clock.markFresh()
    #expect(clock.reading(1_796_000_500) == 1_796_000_500)
}

// A refused frame leaves the phone on the frame before it: a fresh heartbeat says the Mac is current, not that frame,
// so the ages stay held until a frame is read. A lock forgets the refusal, so it does not outlive the connection.
@Test func aRefusalHoldsTheAgesUntilAFrameIsReadAndALockForgetsIt() {
    var clock = PanelClock()
    clock.refused("Missing live event field groups.", at: 100)
    #expect(clock.refusal == "Missing live event field groups.")
    clock.heartbeat(fresh: true)
    #expect(clock.reading(200) == 100)
    clock.suspended(at: 300)
    #expect(clock.refusal == nil)
    #expect(clock.reading(400) == 100)
    clock.heartbeat(fresh: true)
    #expect(clock.reading(500) == 500)
    clock.heartbeat(fresh: false, at: 600)
    #expect(clock.reading(700) == 600)
    clock.refused("Bad.", at: 800)
    clock.frameRead()
    #expect(clock.refusal == nil)
    #expect(clock.reading(900) == 900)
}
