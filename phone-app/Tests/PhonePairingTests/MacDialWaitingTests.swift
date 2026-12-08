// ABOUTME: The verdict on a dial Network.framework reports .waiting: a path that may clear waits to the limit, a refusal,
// ABOUTME: a wrong key, a bad leaf or a Local Network denial ends it at once, and after the handshake every wait does.

import PhonePairing
import Testing

@Test(arguments: [MacDialWaiting.Reading.refused, .anotherKey, .invalidLeaf, .other])
func onceTheHandshakeIsDoneAWaitEndsTheConnectionAsItsErrorReads(reads: MacDialWaiting.Reading) {
    #expect(MacDialWaiting(handshook: true, localNetworkDenied: false, reads: reads) == .end(.asTheErrorReads))
    #expect(MacDialWaiting(handshook: true, localNetworkDenied: true, reads: reads) == .end(.asTheErrorReads))
}

@Test(arguments: [MacDialWaiting.Reading.refused, .anotherKey, .invalidLeaf, .other])
func beforeTheHandshakeALocalNetworkDenialEndsTheDialWhateverTheErrorSays(reads: MacDialWaiting.Reading) {
    #expect(MacDialWaiting(handshook: false, localNetworkDenied: true, reads: reads) == .end(.localNetworkDenied))
}

@Test
func beforeTheHandshakeOnlyWhatWaitingCannotChangeEndsTheDial() {
    #expect(MacDialWaiting(handshook: false, localNetworkDenied: false, reads: .refused) == .end(.refused))
    #expect(MacDialWaiting(handshook: false, localNetworkDenied: false, reads: .anotherKey) == .end(.anotherKey))
    #expect(MacDialWaiting(handshook: false, localNetworkDenied: false, reads: .invalidLeaf) == .end(.invalidLeaf))
    // The prompt on screen, a .local name still resolving, a route not up yet: MacDial's limit decides.
    #expect(MacDialWaiting(handshook: false, localNetworkDenied: false, reads: .other) == .waitOn)
}
