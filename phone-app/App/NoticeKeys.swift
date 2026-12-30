// ABOUTME: The keys notifications need on this phone: the answer key with its certificate, which signs an answer in the
// ABOUTME: background with no Face ID and which only the app can read, and the sealing key. One pairing's keys, never two's.
import CryptoKit
import PhonePairing
import Security

@MainActor
enum NoticeKeys {
    /// It needs an unlocked phone and nothing more: no prompt can show for a notification's button.
    private static let answer = KeychainItems("answer", prefix: "agents-sidebar.notice.answer",
                                              accessibility: kSecAttrAccessibleWhenUnlockedThisDeviceOnly)

    /// What the Mac gets of the keys: the certificate it admits to the answer route, and the key it seals notices to.
    struct Registered {
        let certificate: PhoneCertificate
        let sealTo: P256.KeyAgreement.PublicKey
    }

    /// The keys this phone has, or new ones when any part of them is missing.
    static func prepare() throws -> Registered {
        guard let der = try answer.storedDER(), let sealing = try SealingKey.read() else {
            return try replace()
        }
        return Registered(certificate: try .restore(der: der), sealTo: sealing.publicKey)
    }

    /// New keys, in place of any from before: another pairing's, or a deleted app's, whose Keychain items iOS keeps.
    static func replace() throws -> Registered {
        try remove()
        return Registered(certificate: try answer.make(), sealTo: try SealingKey.make().publicKey)
    }

    /// The answer key with its certificate, as a TLS client shows them.
    static func answerIdentity() throws -> sec_identity_t {
        try answer.identity()
    }

    static func remove() throws {
        try answer.remove()
        try SealingKey.remove()
    }
}
