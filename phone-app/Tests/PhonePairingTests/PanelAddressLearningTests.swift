// ABOUTME: The panel learning the Mac's addresses from its live stream: dialled from then on, saved once, a failed
// ABOUTME: save tried again, and an event the app cannot read naming why while the saved addresses stay.

import Foundation
import PhonePairing
import Testing

private struct DiskFull: Error, LocalizedError {
    var errorDescription: String? { "the disk is full" }
}

private let saved = try! PanelEndpoint(local: "192.0.2.40", hostname: "example.local", tailnet: "100.64.0.1", port: 47801,
                                       macKeySHA256: Data(repeating: 7, count: 32))

/// The addresses event the gateway sends for these, with the hostname beside a local address.
private func event(local: String?, tailnet: String?) throws -> PanelEvent {
    var fields: [String] = []
    if let local { fields += ["\"l\": \"\(local)\"", "\"h\": \"example.local\""] }
    if let tailnet { fields.append("\"t\": \"\(tailnet)\"") }
    return try PanelEvent.decode("event: addresses\ndata: {\(fields.joined(separator: ", "))}\n\n")
}

@Test
func theSavedAddressesAgainSaveNothingAndNewOnesAreDialledAndSavedOnce() throws {
    var learning = PanelAddressLearning(saved)
    var saves: [MacAddresses] = []
    learning.read(try event(local: "192.0.2.40", tailnet: "100.64.0.1")) { saves.append($0) }
    #expect(saves.isEmpty)
    let moved = try event(local: nil, tailnet: "100.64.0.2")
    learning.read(moved) { saves.append($0) }
    learning.read(moved) { saves.append($0) }
    guard case let .addresses(new) = moved else { Issue.record("not an addresses event"); return }
    #expect(saves == [new])
    #expect(learning.endpoint == saved.moved(to: new))
    #expect(learning.endpoint.addresses.candidates.map(\.host) == ["100.64.0.2"])
    #expect(learning.notice == nil)
}

@Test
func aSaveThatFailedIsSaidAndTriedAgainAtTheNextEventThatCarriesTheAddresses() throws {
    var learning = PanelAddressLearning(saved)
    let moved = try event(local: "192.0.2.41", tailnet: "100.64.0.1")
    var tries = 0
    learning.read(moved) { _ in
        tries += 1
        throw DiskFull()
    }
    #expect(learning.notice == "The Mac's new addresses could not be saved: the disk is full")
    // Dialled all the same for this run: the Mac answered there with its key.
    #expect(learning.endpoint.addresses.candidates.map(\.host) == ["100.64.0.1", "192.0.2.41", "example.local"])
    learning.read(moved) { _ in tries += 1 }
    #expect(tries == 2)
    #expect(learning.notice == nil)
    learning.read(moved) { _ in tries += 1 }
    #expect(tries == 2)
}

@Test
func anEventTheAppCannotReadSaysWhyAndKeepsWhatItDials() throws {
    var learning = PanelAddressLearning(saved)
    learning.read(try PanelEvent.decode("event: addresses\ndata: [1]\n\n")) { _ in Issue.record("saved") }
    #expect(learning.notice == "The Mac's current addresses could not be read, so the saved ones stay: it is not a JSON object.")
    #expect(learning.endpoint == saved)
    learning.read(.heartbeat(fresh: true)) { _ in Issue.record("saved") }
    #expect(learning.notice != nil)
    learning.read(try event(local: "192.0.2.40", tailnet: "100.64.0.1")) { _ in Issue.record("saved") }
    #expect(learning.notice == nil)
}
