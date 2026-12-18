// ABOUTME: Keeps this installation's client key and certificate in the iOS Keychain.
import Foundation
import LocalAuthentication
import PhonePairing
import Security
import X509

enum PhoneIdentityError: LocalizedError {
    case keychain(operation: String, status: OSStatus)
    case unexpectedItem(operation: String)
    case security(operation: String, detail: String)
    case invalidCertificate(byteCount: Int)
    case unavailableTLSIdentity

    var errorDescription: String? {
        switch self {
        case let .keychain(operation, status):
            let detail = SecCopyErrorMessageString(status, nil) as String? ?? "unknown Keychain error"
            return "\(operation) failed (\(status)): \(detail)"
        case let .unexpectedItem(operation):
            return "\(operation) returned an unexpected Keychain item."
        case let .security(operation, detail):
            return "\(operation) failed: \(detail)"
        case let .invalidCertificate(byteCount):
            return "Security could not read the device’s \(byteCount)-byte certificate."
        case .unavailableTLSIdentity:
            return "Network.framework could not use the device’s Keychain identity."
        }
    }
}

@MainActor
struct PhoneIdentity {
    private let keyTag: Data
    private let certificateLabel: String

    init(installationID: UUID) {
        let namespace = "agents-sidebar.phone.\(installationID.uuidString)"
        keyTag = Data(namespace.utf8)
        certificateLabel = "\(namespace).certificate"
    }

    func prepare(using context: LAContext) throws -> (certificate: PhoneCertificate, identity: sec_identity_t) {
        let certificate: PhoneCertificate
        if let key = try privateKey(using: context) {
            if let saved = try storedCertificate(using: context) {
                certificate = try PhoneCertificate.restore(der: Array(SecCertificateCopyData(saved) as Data))
            } else {
                certificate = try issueCertificate(signingWith: key)
            }
        } else {
            // Without the private key a leftover certificate cannot form this installation's identity.
            try removeCertificate(using: context)
            try createKey(using: context)
            guard let key = try privateKey(using: context) else {
                throw PhoneIdentityError.keychain(operation: "Read the generated device key", status: errSecItemNotFound)
            }
            certificate = try issueCertificate(signingWith: key)
        }
        return (certificate, try clientIdentity(using: context))
    }

    func clientIdentity(using context: LAContext) throws -> sec_identity_t {
        let operation = "Read the device’s TLS identity"
        guard let item = try read(class: kSecClassIdentity, using: context, operation: operation) else {
            throw PhoneIdentityError.keychain(operation: operation, status: errSecItemNotFound)
        }
        guard CFGetTypeID(item) == SecIdentityGetTypeID() else {
            throw PhoneIdentityError.unexpectedItem(operation: operation)
        }
        guard let identity = sec_identity_create(item as! SecIdentity) else {
            throw PhoneIdentityError.unavailableTLSIdentity
        }
        return identity
    }

    private func createKey(using context: LAContext) throws {
        var error: Unmanaged<CFError>?
        guard let access = SecAccessControlCreateWithFlags(
            nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly, .userPresence, &error
        ) else {
            throw securityError("Set device-key access control", error)
        }
        let attributes: [CFString: Any] = [
            kSecAttrKeyType: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeySizeInBits: 256,
            kSecUseAuthenticationContext: context,
            kSecPrivateKeyAttrs: [
                kSecAttrIsPermanent: true,
                kSecAttrApplicationTag: keyTag,
                kSecAttrAccessControl: access,
            ],
        ]
        guard SecKeyCreateRandomKey(attributes as CFDictionary, &error) != nil else {
            throw securityError("Generate the device’s P-256 key", error)
        }
    }

    private func privateKey(using context: LAContext) throws -> SecKey? {
        let operation = "Read the device’s private key"
        let query: [CFString: Any] = [
            kSecClass: kSecClassKey,
            kSecAttrKeyType: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeyClass: kSecAttrKeyClassPrivate,
            kSecAttrApplicationTag: keyTag,
            kSecUseAuthenticationContext: context,
            kSecReturnRef: true,
        ]
        guard let item = try read(query, operation: operation) else { return nil }
        guard CFGetTypeID(item) == SecKeyGetTypeID() else {
            throw PhoneIdentityError.unexpectedItem(operation: operation)
        }
        return (item as! SecKey)
    }

    private func storedCertificate(using context: LAContext) throws -> SecCertificate? {
        let operation = "Read the device’s certificate"
        guard let item = try read(class: kSecClassCertificate, using: context, operation: operation) else {
            return nil
        }
        guard CFGetTypeID(item) == SecCertificateGetTypeID() else {
            throw PhoneIdentityError.unexpectedItem(operation: operation)
        }
        return (item as! SecCertificate)
    }

    private func read(class itemClass: CFString, using context: LAContext, operation: String) throws -> CFTypeRef? {
        try read([
            kSecClass: itemClass,
            kSecAttrLabel: certificateLabel,
            kSecUseAuthenticationContext: context,
            kSecReturnRef: true,
        ], operation: operation)
    }

    private func read(_ query: [CFString: Any], operation: String) throws -> CFTypeRef? {
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else {
            throw PhoneIdentityError.keychain(operation: operation, status: status)
        }
        guard let item else { throw PhoneIdentityError.unexpectedItem(operation: operation) }
        return item
    }

    private func issueCertificate(signingWith key: SecKey) throws -> PhoneCertificate {
        let signingKey = try Certificate.PrivateKey(key)
        let signed = try PhoneCertificate.make(signingKey: signingKey, now: Date()).get()
        guard let certificate = SecCertificateCreateWithData(nil, Data(signed.der) as CFData) else {
            throw PhoneIdentityError.invalidCertificate(byteCount: signed.der.count)
        }
        let item: [CFString: Any] = [
            kSecClass: kSecClassCertificate,
            kSecAttrLabel: certificateLabel,
            kSecAttrAccessible: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            kSecValueRef: certificate,
        ]
        let status = SecItemAdd(item as CFDictionary, nil)
        guard status == errSecSuccess else {
            throw PhoneIdentityError.keychain(operation: "Save the device’s certificate", status: status)
        }
        return signed
    }

    private func removeCertificate(using context: LAContext) throws {
        let query: [CFString: Any] = [
            kSecClass: kSecClassCertificate,
            kSecAttrLabel: certificateLabel,
            kSecUseAuthenticationContext: context,
        ]
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw PhoneIdentityError.keychain(operation: "Remove the certificate with no private key", status: status)
        }
    }

    private func securityError(_ operation: String, _ error: Unmanaged<CFError>?) -> PhoneIdentityError {
        .security(operation: operation, detail: error.map { String(describing: $0.takeRetainedValue()) } ?? "no error detail")
    }
}
