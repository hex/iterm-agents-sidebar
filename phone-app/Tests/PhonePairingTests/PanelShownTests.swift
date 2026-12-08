// ABOUTME: What the panel shows across a look's end: "Mac not found" keeps the pairing's frame, and a reading that
// ABOUTME: the Mac no longer accepts this device leaves nothing of the pairing or of an earlier reading on screen.

import Testing
@testable import PhonePairing

private struct NotASnapshot: Error {}

/// A panel that proved its pairing, holds a frame, went stale at 100 on a refused frame, and carries both notices.
private func pairedAndStale() throws -> (PanelShown, PanelFrame) {
    guard case let .snapshot(frame) = try PanelEvent.decode("data: {\"groups\": []}\n\n") else {
        throw NotASnapshot()
    }
    var shown = PanelShown()
    shown.frame = frame
    shown.proven = true
    shown.notice = "Mac not found: no address answered with this Mac's key."
    shown.addressesNotice = "The Mac's new addresses could not be saved: the disk is full"
    shown.freshnessExpired = true
    shown.ageClock.refused("The frame was refused.", at: 100)
    return (shown, frame)
}

@Test func aLookThatFindsNoMacKeepsThePairingAndItsFrameOnScreen() throws {
    var (shown, frame) = try pairedAndStale()
    shown.show(MacReachCard(macNotFound: true), at: 110)
    #expect(shown.card == MacReachCard(macNotFound: true))
    #expect(shown.frame == frame)
    #expect(shown.proven == true)
    #expect(shown.notice == "Mac not found: no address answered with this Mac's key.")
    #expect(shown.addressesNotice == "The Mac's new addresses could not be saved: the disk is full")
    #expect(shown.stale == true)
    #expect(shown.ageClock.reading(200) == 100)
}

@Test func aReadingThatTheMacNoLongerAcceptsThisDeviceLeavesNothingOfThePairingOrAnEarlierReading() throws {
    var (shown, _) = try pairedAndStale()
    shown.show(MacReachCard(notAccepted: .notPaired), at: 110)
    #expect(shown.card == MacReachCard(notAccepted: .notPaired))
    // No old frame under "Paired", and no "Mac not found" under the reading decision 16 keeps apart from it.
    #expect(shown.frame == nil)
    #expect(shown.proven == false)
    #expect(shown.notice == nil)
    #expect(shown.addressesNotice == nil)
    #expect(shown.stale == false)
    #expect(shown.ageClock.refusal == nil)
}

@Test func aLockForgetsEverythingTheRunShowedTheCardIncluded() throws {
    var (shown, _) = try pairedAndStale()
    shown.show(MacReachCard(notAccepted: .notPaired), at: 110)
    shown.forget(at: 120)
    #expect(shown.card == .clear)
    #expect(shown.frame == nil)
    #expect(shown.proven == false)
    #expect(shown.stale == false)
}
