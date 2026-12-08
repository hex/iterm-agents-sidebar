// ABOUTME: Verifies reconnect and rescan decisions without opening a socket.
import PhonePairing
import Testing

@Test(arguments: [
    PanelAttemptEnd.timeout,
    .networkFailure,
    .awaitingReply,
    .refused,
    .streamClosed,
    .frameRefused,
])
func recoverablePanelFailuresRetryAfterExactlyTwoSeconds(_ end: PanelAttemptEnd) {
    #expect(end.nextStep == .retry(after: .seconds(2)))
}

@Test func aMacNotFoundLooksAgainAfterExactlyFiveSeconds() {
    #expect(PanelAttemptEnd.macNotFound.nextStep == .retry(after: .seconds(5)))
}

@Test func notPairedEndsPanelRetries() {
    #expect(PanelAttemptEnd.scanAgain(.notPaired).nextStep == .scanAgain(.notPaired))
}
