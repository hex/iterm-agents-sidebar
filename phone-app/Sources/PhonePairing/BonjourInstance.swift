// ABOUTME: The Mac's Bonjour instances as the panel's search takes them: named the saved key hash, alone or with mDNS's
// ABOUTME: " (n)" suffix from 2, ranked the bare hash first and then by number.
import Foundation

/// The panel's Bonjour browse for the Mac's service: each change of the instance names it sees, until its consumer
/// stops iterating, which ends the browse; a browse that fails throws.
public typealias MacBrowse = @Sendable () -> AsyncThrowingStream<[String], any Error>

/// An instance a browse found that may be the Mac (Settled questions, "The Bonjour service"): mDNS renames the later of
/// two registrants of one name "<name> (2)", so a device that registers the hash first pushes the Mac to a suffixed
/// name. Only the key pin says whether it is the Mac.
public struct BonjourInstance: Hashable, Sendable {
    /// The service the Mac registers, in the domain the app browses.
    public static let serviceType = "_agents-sidebar._tcp"
    public static let domain = "local."
    public let name: String
    /// 1 for the bare hash, n for the suffix " (n)": the order a search dials them in.
    let number: Int

    /// The instance named exactly the key's hash, or the hash, a space and "(n)" for a decimal n from 2 with no leading
    /// zero; nil for any other name.
    public init?(name: String, for key: MacKeyPin) {
        let hash = key.instanceName
        guard name.hasPrefix(hash) else { return nil }
        let rest = name.dropFirst(hash.count)
        if rest.isEmpty {
            number = 1
        } else {
            guard rest.hasPrefix(" ("), rest.hasSuffix(")"), rest.count > 3,
                  let suffix = decimal(rest.dropFirst(2).dropLast(), atMost: Int(Int32.max)), suffix >= 2 else {
                return nil
            }
            number = suffix
        }
        self.name = name
    }

    /// The instances among `names` that may be the Mac, each once, in the order a search dials them.
    static func ranked(_ names: [String], for key: MacKeyPin) -> [BonjourInstance] {
        Set(names.compactMap { BonjourInstance(name: $0, for: key) }).sorted { $0.number < $1.number }
    }
}
