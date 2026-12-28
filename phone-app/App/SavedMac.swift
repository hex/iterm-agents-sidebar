// ABOUTME: The pairing as the phone keeps it: every address of the Mac, its ports and its key pin, read by the panel at an
// ABOUTME: unlock and by a notification's answer in the background.
import Foundation
import PhonePairing

/// Every address the QR gave, saved with the pairing. A pairing saved before version 2 decodes with none of
/// them, and PanelEndpoint refuses it as having no address.
struct SavedMac: Codable {
    private static let key = "paired-mac"

    let local: String?
    let hostname: String?
    let tailnet: String?
    let pairingPort: UInt16
    let panelPort: UInt16
    let macKeySHA256: Data

    init(_ link: PairingLink) {
        local = link.addresses.local?.dotted
        hostname = link.addresses.hostname?.name
        tailnet = link.addresses.tailnet?.dotted
        pairingPort = link.pairingPort
        panelPort = link.panelPort
        macKeySHA256 = link.macKey.sha256
    }

    /// This pairing at the addresses the Mac sent on a /live that passed its key pin; ports and key stay.
    init(_ saved: SavedMac, at addresses: MacAddresses) {
        local = addresses.local?.dotted
        hostname = addresses.hostname?.name
        tailnet = addresses.tailnet?.dotted
        pairingPort = saved.pairingPort
        panelPort = saved.panelPort
        macKeySHA256 = saved.macKeySHA256
    }

    /// The saved pairing; nil when this device has none.
    static func read() throws -> SavedMac? {
        try UserDefaults.standard.data(forKey: key).map { try PropertyListDecoder().decode(SavedMac.self, from: $0) }
    }

    static func remove() {
        UserDefaults.standard.removeObject(forKey: key)
    }

    func save() throws {
        UserDefaults.standard.set(try PropertyListEncoder().encode(self), forKey: Self.key)
    }

    var endpoint: PanelEndpoint {
        get throws(PanelEndpointError) {
            try PanelEndpoint(local: local, hostname: hostname, tailnet: tailnet, port: panelPort,
                              macKeySHA256: macKeySHA256)
        }
    }
}
