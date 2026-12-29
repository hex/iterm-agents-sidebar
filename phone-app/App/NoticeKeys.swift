// ABOUTME: The keys notifications need on this phone: the answer key with its certificate, which signs an answer in the
// ABOUTME: background with no Face ID and which only the app can read, and the sealing key. One pairing's keys, never two's.
import CryptoKit
import Foundation
import PhonePairing
import Security
import X509

@MainActor
enum NoticeKeys {
    private static let answerTag = Data("agents-sidebar.notice.answer".utf8)
    private static let certificateLabel = "agents-sidebar.notice.answer.certificate"

    /// What the Mac gets of the keys: the certificate it admits to the answer route, and the key it seals notices to.
    struct Registered {
        let certificate: PhoneCertificate
        let sealTo: P256.KeyAgreement.PublicKey
    }

    /// The keys this phone has, or new ones when any part of them is missing.
    static func prepare() throws -> Registered {
        guard try answerKey() != nil, let certificate = try storedCertificate(), let sealing = try SealingKey.read() else {
            return try replace()
        }
        return Registered(certificate: try .restore(der: Array(SecCertificateCopyData(certificate) as Data)),
                          sealTo: sealing.publicKey)
    }

    /// New keys, in place of any from before: another pairing's, or a deleted app's, whose Keychain items iOS keeps.
    static func replace() throws -> Registered {
        try remove()
        try makeAnswerKey()
        guard let key = try answerKey() else {
            throw KeychainFailure(operation: "Read the answer key just made", status: errSecItemNotFound)
        }
        return Registered(certificate: try issueCertificate(signingWith: key), sealTo: try SealingKey.make().publicKey)
    }

    /// The answer key with its certificate, as a TLS client shows them.
    static func answerIdentity() throws -> sec_identity_t {
        let operation = "Read the answer key"
        guard let item = try read([kSecClass: kSecClassIdentity, kSecAttrLabel: certificateLabel], operation) else {
            throw KeychainFailure(operation: operation, status: errSecItemNotFound)
        }
        // Safe: a query for one identity by reference finds a SecIdentity.
        guard let identity = sec_identity_create(item as! SecIdentity) else {
            throw KeychainFailure(operation: operation, status: errSecInvalidItemRef)
        }
        return identity
    }

    static func remove() throws {
        try delete([kSecClass: kSecClassKey, kSecAttrApplicationTag: answerTag], "Remove the answer key")
        try delete([kSecClass: kSecClassCertificate, kSecAttrLabel: certificateLabel], "Remove the answer key's certificate")
        try SealingKey.remove()
    }

    // The queries name no access group, so the items land in the app's own, which the extension cannot read.

    /// It needs an unlocked phone and nothing more: no prompt can show for a notification's button.
    private static func makeAnswerKey() throws {
        let attributes: [CFString: Any] = [
            kSecAttrKeyType: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeySizeInBits: 256,
            kSecPrivateKeyAttrs: [
                kSecAttrIsPermanent: true,
                kSecAttrApplicationTag: answerTag,
                kSecAttrAccessible: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            ] as [CFString: Any],
        ]
        var error: Unmanaged<CFError>?
        guard SecKeyCreateRandomKey(attributes as CFDictionary, &error) != nil else {
            throw error.map { $0.takeRetainedValue() as any Error }
                ?? KeychainFailure(operation: "Make the answer key", status: errSecInternalError)
        }
    }

    private static func answerKey() throws -> SecKey? {
        let query: [CFString: Any] = [kSecClass: kSecClassKey, kSecAttrKeyClass: kSecAttrKeyClassPrivate,
                                      kSecAttrApplicationTag: answerTag]
        // Safe: a query for one key by reference finds a SecKey.
        return try read(query, "Read the answer key").map { $0 as! SecKey }
    }

    private static func storedCertificate() throws -> SecCertificate? {
        // Safe: a query for one certificate by reference finds a SecCertificate.
        try read([kSecClass: kSecClassCertificate, kSecAttrLabel: certificateLabel], "Read the answer key's certificate")
            .map { $0 as! SecCertificate }
    }

    private static func issueCertificate(signingWith key: SecKey) throws -> PhoneCertificate {
        let operation = "Save the answer key's certificate"
        let signed = try PhoneCertificate.make(signingKey: Certificate.PrivateKey(key), now: Date()).get()
        guard let certificate = SecCertificateCreateWithData(nil, Data(signed.der) as CFData) else {
            throw KeychainFailure(operation: operation, status: errSecDecode)
        }
        let status = SecItemAdd([
            kSecClass: kSecClassCertificate,
            kSecAttrLabel: certificateLabel,
            kSecAttrAccessible: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            kSecValueRef: certificate,
        ] as [CFString: Any] as CFDictionary, nil)
        guard status == errSecSuccess else { throw KeychainFailure(operation: operation, status: status) }
        return signed
    }

    private static func read(_ query: [CFString: Any], _ operation: String) throws -> CFTypeRef? {
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query.merging([kSecReturnRef: true]) { $1 } as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw KeychainFailure(operation: operation, status: status) }
        return item
    }

    private static func delete(_ query: [CFString: Any], _ operation: String) throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw KeychainFailure(operation: operation, status: status)
        }
    }
}
