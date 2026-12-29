// ABOUTME: The key the Mac seals notices to, in the Keychain under the App Group: the app makes it, and the notification
// ABOUTME: extension reads it, on a locked phone too.
import CryptoKit
import Foundation
import Security

struct KeychainFailure: LocalizedError {
    let operation: String
    let status: OSStatus

    var errorDescription: String? {
        "\(operation) failed (\(status)): \(SecCopyErrorMessageString(status, nil) as String? ?? "unknown Keychain error")"
    }
}

/// The access group is the App Group's, never a shared Keychain group's: that one would become the app's default, and
/// the key that answers would land where the extension reads.
enum SealingKey {
    private static var item: [CFString: Any] {
        guard let group = Bundle.main.object(forInfoDictionaryKey: "AppGroup") as? String else {
            fatalError("Info.plist gives no AppGroup")
        }
        return [
            kSecClass: kSecClassGenericPassword,
            kSecAttrAccessGroup: group,
            kSecAttrService: "agents-sidebar.notice",
            kSecAttrAccount: "sealing-key",
            kSecAttrSynchronizable: false,
        ]
    }

    static func read() throws -> P256.KeyAgreement.PrivateKey? {
        var found: CFTypeRef?
        let status = SecItemCopyMatching(item.merging([kSecReturnData: true]) { $1 } as CFDictionary, &found)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let bytes = found as? Data else {
            throw KeychainFailure(operation: "Read the key that opens notifications", status: status)
        }
        return try P256.KeyAgreement.PrivateKey(rawRepresentation: bytes)
    }

    /// Makes the key, where there is none.
    static func make() throws -> P256.KeyAgreement.PrivateKey {
        let key = P256.KeyAgreement.PrivateKey()
        let status = SecItemAdd(item.merging([
            kSecValueData: key.rawRepresentation,
            kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]) { $1 } as CFDictionary, nil)
        guard status == errSecSuccess else {
            throw KeychainFailure(operation: "Save the key that opens notifications", status: status)
        }
        return key
    }

    static func remove() throws {
        let status = SecItemDelete(item as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw KeychainFailure(operation: "Remove the key that opens notifications", status: status)
        }
    }
}
