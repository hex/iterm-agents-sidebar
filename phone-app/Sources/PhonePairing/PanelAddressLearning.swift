// ABOUTME: The addresses a panel dials, and what the Mac's addresses event does to them: new ones are dialled from then
// ABOUTME: on and saved once, a failed save is tried again, and an event the app cannot read leaves them with why.

/// The addresses one panel run dials, learned from the events of a /live that passed the key pin.
public struct PanelAddressLearning: Sendable {
    /// What the panel dials: the saved addresses, or the newest the Mac sent.
    public private(set) var endpoint: PanelEndpoint
    /// Why the Mac's last addresses event left the saved addresses, if it did.
    public private(set) var notice: String?
    /// What the pairing holds saved now.
    private var saved: MacAddresses

    public init(_ endpoint: PanelEndpoint) {
        self.endpoint = endpoint
        saved = endpoint.addresses
    }

    /// Reads one event of the live stream; any but the addresses events change nothing. New addresses are dialled from
    /// then on and go to `save` unless the pairing holds them already; a save that throws is said and tried again at
    /// the next event that carries them.
    public mutating func read(_ event: PanelEvent, save: (MacAddresses) throws -> Void) {
        switch event {
        case let .addresses(addresses):
            notice = nil
            endpoint = endpoint.moved(to: addresses)
            guard addresses != saved else { return }
            do {
                try save(addresses)
                saved = addresses
            } catch {
                notice = "The Mac's new addresses could not be saved: \(error.localizedDescription)"
            }
        case let .unreadableAddresses(why):
            notice = why
        case .heartbeat, .snapshot, .ignored:
            break
        }
    }
}
