// ABOUTME: Exercises the last poll with synthetic offer, reply and transport timings.
import PhonePairing
import Testing

@Test(arguments: [
    (Duration.milliseconds(400), Duration.milliseconds(7400)),
    (.seconds(8), .seconds(15)),
])
func pendingPollsUseTheOfferGapOnlyForThePendingDeadline(gap: Duration, grace: Duration) {
    let submitted = ContinuousClock().now
    let deadline = submitted + .seconds(120)
    let poll = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: submitted + gap)
    let pending = PairingPollDeadline.Observation.reply(.state(.pending))
    let bound = deadline + grace
    let justBeforeBound = bound - .milliseconds(1)

    #expect(poll.replyTimeout == .seconds(32))
    #expect(poll.decide(after: pending, at: deadline) == .pollAgain(at: deadline))
    #expect(poll.decide(after: pending, at: justBeforeBound) == .pollAgain(at: justBeforeBound))
    #expect(poll.decide(after: pending, at: bound) == .deadlinePassed)
}

@Test func anAllowedReplyWaitsOneSecondCappedAtThePendingDeadline() {
    let submitted = ContinuousClock().now
    let deadline = submitted + .seconds(120)
    let poll = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: submitted + .seconds(8))
    let allowed = PairingPollDeadline.Observation.reply(.state(.allowed))
    let bound = deadline + .seconds(15)

    #expect(poll.decide(after: allowed, at: deadline) == .pollAgain(at: deadline + .seconds(1)))
    #expect(poll.decide(after: allowed, at: bound - .milliseconds(500)) == .pollAgain(at: bound))
    #expect(poll.decide(after: allowed, at: bound) == .deadlinePassed)
}

@Test func finalRepliesWinAfterThePhoneDeadline() {
    let submitted = ContinuousClock().now
    let deadline = submitted + .seconds(120)
    let poll = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: submitted + .seconds(6))
    let reply = deadline + .seconds(6)

    #expect(poll.decide(after: .reply(.state(.expired)), at: reply) == .ended(.expired))
    #expect(poll.decide(after: .reply(.state(.denied)), at: reply) == .ended(.denied))
    #expect(poll.decide(after: .reply(.state(.paired)), at: reply) == .openPanel)
}

@Test func aForgottenRequestChecksThePanelOnlyAtOrAfterThePhoneDeadline() {
    let submitted = ContinuousClock().now
    let deadline = submitted + .seconds(120)
    let poll = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: submitted + .seconds(8))
    let forgotten = PairingPollDeadline.Observation.reply(.refused(.notThisRequest))

    #expect(poll.decide(after: forgotten, at: deadline - .milliseconds(1)) == .refused(.notThisRequest))
    #expect(poll.decide(after: forgotten, at: deadline) == .openPanel)
    #expect(poll.decide(after: forgotten, at: deadline + .seconds(180)) == .openPanel)
    #expect(poll.decide(after: .reply(.refused(.missingPollSecret)), at: deadline) == .refused(.missingPollSecret))
}

@Test func noReplyRetriesBeforeTheDeadlineAndChecksThePanelAtTheDeadline() {
    let submitted = ContinuousClock().now
    let deadline = submitted + .seconds(120)
    let poll = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: submitted + .seconds(6))

    #expect(poll.decide(after: .noReply, at: deadline - .seconds(2))
            == .pollAgain(at: deadline - .seconds(1)))
    #expect(poll.decide(after: .noReply, at: deadline - .milliseconds(500)) == .pollAgain(at: deadline))
    #expect(poll.decide(after: .noReply, at: deadline) == .openPanel)
    #expect(poll.decide(after: .closedBeforeReply, at: deadline - .seconds(10)) == .openPanel)
}

@Test func aPollResumedAfterTheDeadlineCanStillReadAnExplicitAnswer() {
    let submitted = ContinuousClock().now
    let deadline = submitted + .seconds(120)
    let poll = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: submitted + .seconds(6))
    let resumedAt = deadline + .seconds(180)
    let answeredAt = resumedAt + .seconds(1)

    #expect(poll.replyTimeout == .seconds(32))
    #expect(poll.decide(after: .reply(.state(.pending)), at: answeredAt) == .deadlinePassed)
    #expect(poll.decide(after: .noReply, at: resumedAt + .seconds(32)) == .openPanel)
}
