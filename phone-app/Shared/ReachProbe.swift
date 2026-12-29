// ABOUTME: Lets the notice E2E read what the app and its notification extension each reach: every Keychain item by class and
// ABOUTME: name, never a value, and every file of the App Group, whose container each leaves its own list in.
#if DEBUG && targetEnvironment(simulator)
import Foundation
import LocalAuthentication
import OSLog
import Security

enum ReachProbe {
    private struct Reach: Encodable {
        let keychain: [String]
        let appGroup: [String]
    }

    private struct NoAppGroup: Error {}

    /// Each Keychain class, and the attributes that name an item of it.
    private static var classes: [(name: String, itemClass: CFString, naming: [CFString])] {
        [
            ("generic password", kSecClassGenericPassword, [kSecAttrService, kSecAttrAccount]),
            ("internet password", kSecClassInternetPassword, [kSecAttrServer, kSecAttrAccount]),
            ("key", kSecClassKey, [kSecAttrApplicationTag]),
            ("certificate", kSecClassCertificate, [kSecAttrLabel]),
            ("identity", kSecClassIdentity, [kSecAttrLabel]),
        ]
    }

    /// Leaves the list of what this process reaches in reach-<who>.json.
    static func write(as who: String) {
        do {
            guard let group = Bundle.main.object(forInfoDictionaryKey: "AppGroup") as? String,
                  let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) else {
                throw NoAppGroup()
            }
            let reach = Reach(keychain: keychain(), appGroup: try files(in: container))
            try JSONEncoder().encode(reach).write(to: container.appendingPathComponent("reach-\(who).json"), options: .atomic)
        } catch {
            Logger(subsystem: "agents-sidebar.phone", category: "reach")
                .error("The \(who, privacy: .public) left no list: \(String(describing: error), privacy: .public)")
        }
    }

    /// Asked with no access group, so it finds what any group of this process holds, and for attributes alone: a class
    /// that cannot be read is listed with its status, never left out.
    private static func keychain() -> [String] {
        let context = LAContext()
        context.interactionNotAllowed = true
        return classes.flatMap { kind -> [String] in
            var found: CFTypeRef?
            let status = SecItemCopyMatching([
                kSecClass: kind.itemClass,
                kSecMatchLimit: kSecMatchLimitAll,
                kSecReturnAttributes: true,
                kSecAttrSynchronizable: kSecAttrSynchronizableAny,
                kSecUseAuthenticationContext: context,
            ] as [CFString: Any] as CFDictionary, &found)
            if status == errSecItemNotFound { return [] }
            guard status == errSecSuccess, let items = found as? [[CFString: Any]] else {
                return ["\(kind.name) unread: \(status)"]
            }
            return items.map { item in ([kind.name] + kind.naming.map { words(item[$0]) }).joined(separator: " ") }
        }.sorted()
    }

    private static func words(_ attribute: Any?) -> String {
        switch attribute {
        case let text as String: text
        case let bytes as Data: String(decoding: bytes, as: UTF8.self)
        default: "unnamed"
        }
    }

    /// The files of the App Group, the probe's own lists aside.
    private static func files(in container: URL) throws -> [String] {
        try FileManager.default.subpathsOfDirectory(atPath: container.path).filter { path in
            var isFolder: ObjCBool = false
            let exists = FileManager.default.fileExists(atPath: container.appendingPathComponent(path).path, isDirectory: &isFolder)
            return exists && !isFolder.boolValue && !path.hasPrefix("reach-")
        }.sorted()
    }
}
#endif
