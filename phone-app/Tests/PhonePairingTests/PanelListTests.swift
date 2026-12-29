// ABOUTME: Incoming frames wait for a quiet second. An answer waits for its card to settle in the list.
import Testing
@testable import PhonePairing

@Test func theNewestFrameDrawsOneSecondAfterLift() {
    var hold = PanelListHold<String>()
    let start = ContinuousClock.now
    hold.begin(displaying: "first", at: start)
    let lift = start + .seconds(3)
    #expect(hold.display("second", at: lift) == "first")
    hold.end(at: lift)
    #expect(hold.display("third", at: lift + .milliseconds(999)) == "first")
    #expect(hold.display("third", at: lift + .seconds(1)) == "third")
    hold.expire(at: lift + .seconds(1))
    #expect(hold.release == nil)
    #expect(hold.display("fourth", at: lift + .seconds(2)) == "fourth")
}

@Test func touchingAgainExtendsTheSameHold() {
    var hold = PanelListHold<Int>()
    let start = ContinuousClock.now
    hold.begin(displaying: 1, at: start)
    hold.end(at: start)
    hold.begin(displaying: 2, at: start + .milliseconds(900))
    hold.expire(at: start + .seconds(1))
    #expect(hold.display(3, at: start + .seconds(1)) == 1)
    hold.end(at: start + .seconds(2))
    hold.expire(at: start + .milliseconds(2100))
    #expect(hold.display(3, at: start + .milliseconds(2999)) == 1)
    #expect(hold.display(3, at: start + .seconds(3)) == 3)
}

@Test func anUntouchedListDrawsEachFrameImmediately() {
    let hold = PanelListHold<Int>()
    let now = ContinuousClock.now
    #expect(hold.display(1, at: now) == 1)
    #expect(hold.display(2, at: now) == 2)
}

@Test func aPanelListKeepsThePickUntilBothTheRingAndTheTouchEnd() {
    var hold = PanelListHold<String>()
    let start = ContinuousClock.now
    let end = start + .milliseconds(550)
    #expect(hold.keepsPick(until: end, at: start + .milliseconds(549)))
    #expect(!hold.keepsPick(until: end, at: end))

    hold.begin(displaying: "question", at: start + .milliseconds(200))
    #expect(hold.keepsPick(until: end, at: end))
    hold.end(at: start + .seconds(1))
    #expect(hold.keepsPick(until: end, at: start + .milliseconds(1999)))
    #expect(!hold.keepsPick(until: end, at: start + .seconds(2)))

    // A pick made near the end of the quiet second still gets its whole ring.
    let late = start + .milliseconds(2350)
    #expect(hold.keepsPick(until: late, at: start + .seconds(2)))
    #expect(!hold.keepsPick(until: late, at: late))
}

@Test func aMovedCardSettlesAtSevenHundredMilliseconds() {
    var cards = PanelListPositions()
    let now = ContinuousClock.now
    cards.record("a", top: 10, at: now)
    let move = now + .seconds(1)
    cards.record("a", top: 11, at: move)
    #expect(!cards.settled("a", at: move + .milliseconds(699)))
    #expect(cards.settled("a", at: move + .milliseconds(700)))
}

@Test func aNewCardCountsAsMoved() {
    var cards = PanelListPositions()
    let now = ContinuousClock.now
    #expect(!cards.settled("a", at: now))
    cards.record("a", top: 0, at: now)
    #expect(!cards.settled("a", at: now + .milliseconds(699)))
    cards.keepOnly([])
    cards.record("a", top: 0, at: now + .seconds(1))
    #expect(!cards.settled("a", at: now + .seconds(1)))
}

@Test func aRedrawAtTheSameTopDoesNotRestartTheWait() {
    var cards = PanelListPositions()
    let now = ContinuousClock.now
    cards.record("a", top: 20, at: now)
    cards.record("a", top: 20, at: now + .milliseconds(600))
    cards.record("b", top: 80, at: now + .milliseconds(600))
    #expect(cards.settled("a", at: now + .milliseconds(700)))
    cards.record("a", top: 20.9, at: now + .seconds(1))
    #expect(cards.settled("a", at: now + .seconds(1)))
    #expect(!cards.settled("b", at: now + .seconds(1)))
}
