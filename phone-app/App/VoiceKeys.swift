// ABOUTME: The app's voice identity works while locked after the first unlock of this device.
import PhonePairing
import Security

@MainActor
enum VoiceKeys {
    private static let items = KeychainItems("voice", prefix: "agents-sidebar.voice",
                                             accessibility: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly)

    static func prepare() throws -> PhoneCertificate {
        try items.stored() ?? replace()
    }

    static func replace() throws -> PhoneCertificate {
        try remove()
        return try items.make()
    }

    static func identity() throws -> sec_identity_t {
        try items.identity()
    }

    static func remove() throws {
        try items.remove()
    }
}
