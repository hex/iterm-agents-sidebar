// ABOUTME: A private P-256 key and its client certificate with the same Keychain accessibility.
// ABOUTME: New items omit the access group so only the app gets them, with no sync or user presence.
import Foundation
import PhonePairing
import Security
import X509

@MainActor
struct KeychainItems {
    let name: String
    let tag: Data
    let label: String
    let accessibility: CFString

    init(_ name: String, prefix: String, accessibility: CFString) {
        self.name = name
        tag = Data(prefix.utf8)
        label = prefix + ".certificate"
        self.accessibility = accessibility
    }

    private var keyQuery: [CFString: Any] {
        [kSecClass: kSecClassKey, kSecAttrApplicationTag: tag]
    }

    private var certificateQuery: [CFString: Any] {
        [kSecClass: kSecClassCertificate, kSecAttrLabel: label]
    }

    func stored() throws -> PhoneCertificate? {
        guard let der = try storedDER() else { return nil }
        return try .restore(der: der)
    }

    func storedDER() throws -> [UInt8]? {
        guard try privateKey() != nil, let item = try read(certificateQuery, "Read the \(name) key's certificate") else {
            return nil
        }
        // Safe: a query for one certificate by reference finds a SecCertificate.
        let certificate = item as! SecCertificate
        return Array(SecCertificateCopyData(certificate) as Data)
    }

    func identity() throws -> sec_identity_t {
        let operation = "Read the \(name) key"
        guard let item = try read([kSecClass: kSecClassIdentity, kSecAttrLabel: label], operation) else {
            throw KeychainFailure(operation: operation, status: errSecItemNotFound)
        }
        // Safe: a query for one identity by reference finds a SecIdentity.
        guard let identity = sec_identity_create(item as! SecIdentity) else {
            throw KeychainFailure(operation: operation, status: errSecInvalidItemRef)
        }
        return identity
    }

    func remove() throws {
        try delete(keyQuery, "Remove the \(name) key")
        try delete(certificateQuery, "Remove the \(name) key's certificate")
    }

    func make() throws -> PhoneCertificate {
        let attributes: [CFString: Any] = [
            kSecAttrKeyType: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeySizeInBits: 256,
            kSecPrivateKeyAttrs: [
                kSecAttrIsPermanent: true,
                kSecAttrApplicationTag: tag,
                kSecAttrAccessible: accessibility,
            ] as [CFString: Any],
        ]
        var error: Unmanaged<CFError>?
        guard SecKeyCreateRandomKey(attributes as CFDictionary, &error) != nil else {
            throw error.map { $0.takeRetainedValue() as any Error }
                ?? KeychainFailure(operation: "Make the \(name) key", status: errSecInternalError)
        }
        guard let key = try privateKey() else {
            throw KeychainFailure(operation: "Read the \(name) key just made", status: errSecItemNotFound)
        }
        let operation = "Save the \(name) key's certificate"
        let signed = try PhoneCertificate.make(signingKey: Certificate.PrivateKey(key), now: Date()).get()
        guard let certificate = SecCertificateCreateWithData(nil, Data(signed.der) as CFData) else {
            throw KeychainFailure(operation: operation, status: errSecDecode)
        }
        let status = SecItemAdd([
            kSecClass: kSecClassCertificate,
            kSecAttrLabel: label,
            kSecAttrAccessible: accessibility,
            kSecValueRef: certificate,
        ] as [CFString: Any] as CFDictionary, nil)
        guard status == errSecSuccess else { throw KeychainFailure(operation: operation, status: status) }
        return signed
    }

    private func privateKey() throws -> SecKey? {
        var query = keyQuery
        query[kSecAttrKeyClass] = kSecAttrKeyClassPrivate
        // Safe: a query for one key by reference finds a SecKey.
        return try read(query, "Read the \(name) key").map { $0 as! SecKey }
    }

    private func read(_ query: [CFString: Any], _ operation: String) throws -> CFTypeRef? {
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query.merging([kSecReturnRef: true]) { $1 } as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw KeychainFailure(operation: operation, status: status) }
        return item
    }

    private func delete(_ query: [CFString: Any], _ operation: String) throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw KeychainFailure(operation: operation, status: status)
        }
    }
}
