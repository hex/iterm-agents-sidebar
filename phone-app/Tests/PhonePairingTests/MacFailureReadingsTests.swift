// ABOUTME: What a failed connection to the Mac means: how a panel look ends, what a probe and a pairing poll observed,
// ABOUTME: and which failures send a pairing request again.

import Foundation
import Testing
@testable import PhonePairing

private let macNotFound = "Mac not found: no address answered with this Mac's key. On a guest or IoT Wi-Fi, devices may "
    + "not reach each other. Join the Mac's network or use Tailscale."

@Test(arguments: [
    (MacConnectionError.timedOut as any Error, PanelAttemptEnd.timeout,
     "The Mac did not reply before the connection deadline."),
    (MacDialError.macNotFound, .macNotFound, macNotFound),
    (MacDialError.localNetworkDenied, .macNotFound,
     "Mac not found: Local Network access is off for Agents Sidebar. Turn it on in Settings, Privacy & Security, "
        + "Local Network."),
    // Only a candidate that passed the key pin speaks for the Mac (decision 16): a panel port refused at every
    // address, or at the one the live stream dials, is no Mac found, never the Mac refusing.
    (MacDialError.everyAddressRefused, .macNotFound, macNotFound),
    (MacDialError.provenAddressRefused, .macNotFound, macNotFound),
    (MacConnectionError.anotherKey, .networkFailure, "The address answered with a key other than this Mac's."),
    (MacConnectionError.network("POSIXErrorCode(rawValue: 50): Network is down"), .networkFailure,
     "The connection failed: POSIXErrorCode(rawValue: 50): Network is down."),
])
func aLookThatFailedEndsAndSaysAsItsErrorSays(error: any Error, end: PanelAttemptEnd, notice: String) {
    #expect(PanelLookFailure(error) == PanelLookFailure(end: end, notice: notice))
}

@Test func aProbeTheMacClosedOrAnsweredUnreadablyIsAnObservationAndTheRestEndTheLook() {
    #expect(PanelProbeFailure(MacConnectionError.closedBeforeReply)
            == PanelProbeFailure(observation: .closedAfterHandshake, notice: nil))
    #expect(PanelProbeFailure(HTTPReplyError.duplicateHeader("Date"))
            == PanelProbeFailure(observation: .responseBytes, notice: #"Duplicate HTTP header "Date"."#))
    #expect(PanelProbeFailure(MacConnectionError.interruptedReply(bytes: 12, reason: "The connection failed: reset."))
            == PanelProbeFailure(observation: .responseBytes,
                                 notice: "The reply ended after 12 bytes. The connection failed: reset."))
    #expect(PanelProbeFailure(MacConnectionError.responseTooLarge(9))
            == PanelProbeFailure(observation: .responseBytes, notice: "The Mac’s reply exceeded the limit at 9 bytes."))
    #expect(PanelProbeFailure(MacConnectionError.timedOut) == nil)
    #expect(PanelProbeFailure(MacDialError.macNotFound) == nil)
    #expect(PanelProbeFailure(CancellationError()) == nil)
}

@Test func aReplyHeaderQuotesAtMostEightyBytesOfWhatTheMacSent() {
    let long = String(repeating: "h", count: 100)
    #expect(HTTPReplyError.invalidHeader(long).panelNotice
            == "Invalid HTTP header \"\(String(repeating: "h", count: 80))\"….")
}

@Test(arguments: [
    (MacDialClosedBeforeReply() as any Error, PairingPollDeadline.Observation.closedBeforeReply),
    (MacConnectionError.connectionRefused, .closedBeforeReply),
    (MacConnectionError.closedBeforeReply, .closedBeforeReply),
    (MacDialError.provenAddressRefused, .closedBeforeReply),
    (MacDialError.everyAddressRefused, .closedBeforeReply),
    (MacConnectionError.timedOut, .noReply),
    (MacConnectionError.network("POSIXErrorCode(rawValue: 50): Network is down"), .noReply),
    (MacConnectionError.interruptedReply(bytes: 3, reason: "reset"), .noReply),
    (MacDialError.macNotFound, .noReply),
    (MacDialError.localNetworkDenied, .noReply),
])
func aPollThatFailedObservesAsItsErrorSays(error: any Error, observation: PairingPollDeadline.Observation) {
    #expect(PairingPollDeadline.Observation(pollFailure: error) == observation)
}

@Test(arguments: [MacConnectionError.anotherKey as any Error, MacConnectionError.invalidLeaf,
                  MacConnectionError.responseTooLarge(9), HTTPReplyError.missingHeadEnd, CancellationError()])
func aPollFailureThatIsNoObservationEndsThePairing(error: any Error) {
    #expect(PairingPollDeadline.Observation(pollFailure: error) == nil)
}

@Test(arguments: [
    (MacConnectionError.timedOut as any Error, true),
    (MacConnectionError.connectionRefused, true),
    (MacConnectionError.closedBeforeReply, true),
    (MacConnectionError.network("POSIXErrorCode(rawValue: 50): Network is down"), true),
    (MacConnectionError.interruptedReply(bytes: 3, reason: "reset"), true),
    (MacDialError.macNotFound, true),
    (MacConnectionError.anotherKey, false),
    (MacConnectionError.invalidLeaf, false),
    (MacConnectionError.responseTooLarge(9), false),
    (HTTPReplyError.missingHeadEnd, false),
    (CancellationError(), false),
])
func aPairingRequestGoesOnceMoreOnlyWhenItsReplyMayHaveBeenLost(error: any Error, again: Bool) {
    #expect(PairingExchange.sendsAgain(after: error) == again)
}

@Test func aPairingReplyTheAppCannotReadQuotesAtMostEightyCharactersOfIt() {
    let line = String(repeating: "H", count: 300)
    #expect(HTTPReplyError.invalidStatusLine(line).pairingNotice
            == "The Mac’s HTTP reply was invalid. Invalid HTTP status line \"\(String(repeating: "H", count: 80))\"….")
}
