// ABOUTME: Parses the pairing link from the Mac's QR code, version 2, refusing anything but the exact form.
// ABOUTME: Yields the Mac's local address and .local hostname, its tailnet address, both ports, its key pin and the code.
import Foundation

/// An IPv4 address in dotted decimal, one of the Mac's: on the local network or on the tailnet.
public struct DottedIPv4: Hashable, Sendable {
    public let dotted: String

    init?(dotted text: Substring) {
        let octets = text.split(separator: ".", omittingEmptySubsequences: false)
        guard octets.count == 4, octets.allSatisfy({ decimal($0, atMost: 255) != nil }) else {
            return nil
        }
        dotted = String(text)
    }

    /// The address a connection resolved to, from its 4 bytes in network order.
    public init?(bytes: Data) {
        guard bytes.count == 4 else { return nil }
        dotted = bytes.map(String.init).joined(separator: ".")
    }

    /// Whether a Mac's listener could be at this address: neither the unspecified address, which listens on every
    /// address, nor a multicast or the limited broadcast address, which are none of the Mac's own.
    var canBeListenedOn: Bool {
        let octets = dotted.split(separator: ".").compactMap { UInt8($0) }
        return octets != [0, 0, 0, 0] && !(224...239).contains(octets[0]) && octets != [255, 255, 255, 255]
    }
}

/// The Mac's hostname on the local network: DNS labels ending in .local, at most 253 characters.
public struct LocalHostname: Hashable, Sendable {
    public let name: String

    init?(_ text: Substring) {
        guard text.utf8.count <= 253, text.hasSuffix(".local") else { return nil }
        let labels = text.dropLast(".local".count).split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 1, labels.allSatisfy(Self.isLabel) else { return nil }
        name = String(text)
    }

    /// One DNS label: letters, digits and hyphens, 1 to 63 of them, with no hyphen at either end.
    private static func isLabel(_ label: Substring) -> Bool {
        let bytes = Array(label.utf8)
        let letterOrDigit = { (byte: UInt8) in
            (0x30...0x39).contains(byte) || (0x41...0x5A).contains(byte) || (0x61...0x7A).contains(byte)
        }
        guard (1...63).contains(bytes.count), letterOrDigit(bytes.first!), letterOrDigit(bytes.last!) else {
            return false
        }
        return bytes.allSatisfy { letterOrDigit($0) || $0 == 0x2D }
    }
}

/// A decimal number in its one canonical spelling: ASCII digits, no sign, no leading zero.
func decimal(_ text: Substring, atMost limit: Int) -> Int? {
    guard !text.isEmpty, text.count <= String(limit).count,
          text.utf8.allSatisfy({ (0x30...0x39).contains($0) }),
          text == "0" || !text.hasPrefix("0"),
          let value = Int(text), value <= limit else {
        return nil
    }
    return value
}

/// The SHA-256 of the Mac's SubjectPublicKeyInfo DER, as the QR code carries it.
public struct MacKeyPin: Equatable, Sendable {
    public let sha256: Data

    init?(sha256: Data) {
        guard sha256.count == 32 else {
            return nil
        }
        self.sha256 = sha256
    }

    /// The Mac's Bonjour instance name: the hash in unpadded base64url, all 43 characters, as the QR's k.
    public var instanceName: String { base64urlText(sha256) }
}

/// The Mac's single-use 128-bit pairing code.
public struct PairingCode: Equatable, Sendable {
    public let bytes: Data

    init?(bytes: Data) {
        guard bytes.count == 16 else {
            return nil
        }
        self.bytes = bytes
    }
}

public enum MacAddressesProblem: Error, Equatable {
    case localAndHostnameApart
    case noAddress
}

/// Where the Mac listens, as the QR gives it: its local address with its hostname, both or neither, and its tailnet
/// address, at least one of the two addresses.
public struct MacAddresses: Equatable, Sendable {
    public let local: DottedIPv4?
    public let hostname: LocalHostname?
    public let tailnet: DottedIPv4?

    init(local: DottedIPv4?, hostname: LocalHostname?, tailnet: DottedIPv4?) throws(MacAddressesProblem) {
        guard (local == nil) == (hostname == nil) else { throw .localAndHostnameApart }
        guard local != nil || tailnet != nil else { throw .noAddress }
        self.local = local
        self.hostname = hostname
        self.tailnet = tailnet
    }

    /// The places the app's search dials together: the tailnet address, the local address and the hostname, those
    /// the QR gave.
    public var candidates: [MacCandidate] {
        [tailnet.map(MacCandidate.tailnet), local.map(MacCandidate.local), hostname.map(MacCandidate.hostname)]
            .compactMap { $0 }
    }
}

/// One place the app's search dials the Mac at (Settled questions, "The app's search"): a saved address, the
/// hostname, or, in the panel's search only, an instance Bonjour found under the saved key hash.
public enum MacCandidate: Hashable, Sendable {
    case tailnet(DottedIPv4)
    case local(DottedIPv4)
    /// The Mac's .local hostname, resolved by mDNS to an IPv4 address only (Settled questions, IPv6).
    case hostname(LocalHostname)
    /// A Bonjour instance, dialled at the IPv4 address and port it resolves to.
    case bonjour(BonjourInstance)

    /// What a connection names as its host, and a request in its Host line; a Bonjour instance's name, which no
    /// request carries: a request goes at the address its connection resolved.
    public var host: String {
        switch self {
        case let .tailnet(address), let .local(address): address.dotted
        case let .hostname(name): name.name
        case let .bonjour(instance): instance.name
        }
    }

    /// Whether a dial here crosses the local network, so the first one after install raises iOS's Local Network
    /// prompt: the local address, the hostname and a Bonjour instance do, the tailnet address does not.
    public var onLocalNetwork: Bool {
        switch self {
        case .tailnet: false
        case .local, .hostname, .bonjour: true
        }
    }
}

public enum PairingLinkField: String, CaseIterable, Sendable {
    case version = "v"
    case local = "l"
    case hostname = "h"
    case tailnet = "t"
    case panelPort = "p"
    case pairingPort = "q"
    case macKey = "k"
    case code = "c"
}

public enum PairingLinkRefusal: Error, Equatable {
    case notAPairingLink
    case malformedField
    case unknownField
    case repeatedField(PairingLinkField)
    case missingField(PairingLinkField)
    /// Version 1, which a Mac running an older Agents Sidebar draws: the Mac needs an update.
    case versionOne
    case unsupportedVersion
    case localAndHostnameApart
    case noAddress
    case addressNotDottedIPv4(PairingLinkField)
    /// The address is one no Mac listens on: the unspecified address, a multicast one or the limited broadcast.
    case addressNoMacListensOn(PairingLinkField)
    case hostnameNotLocal
    case portNotIn1025To65535(PairingLinkField)
    case notBase64url(PairingLinkField)
    case wrongDecodedLength(PairingLinkField)
}

public struct PairingLink: Equatable, Sendable {
    public let addresses: MacAddresses
    public let panelPort: UInt16
    public let pairingPort: UInt16
    public let macKey: MacKeyPin
    public let code: PairingCode

    public var panelEndpoint: PanelEndpoint {
        PanelEndpoint(addresses: addresses, port: panelPort, macKey: macKey)
    }

    static let prefix = "agents-sidebar://pair?"
    static let required: [PairingLinkField] = [.version, .panelPort, .pairingPort, .macKey, .code]

    public static func parse(_ text: String) -> Result<PairingLink, PairingLinkRefusal> {
        guard text.utf8.allSatisfy({ $0 < 0x80 }), text.hasPrefix(prefix) else {
            return .failure(.notAPairingLink)
        }
        var fields: [PairingLinkField: Substring] = [:]
        var unknown = false
        for segment in text.dropFirst(prefix.count).split(separator: "&", omittingEmptySubsequences: false) {
            let parts = segment.split(separator: "=", omittingEmptySubsequences: false)
            guard parts.count == 2, !parts[0].isEmpty else {
                return .failure(.malformedField)
            }
            guard let field = PairingLinkField(rawValue: String(parts[0])) else {
                // Refused once the version is known, so a version 1 link reads as one from a Mac to update.
                unknown = true
                continue
            }
            guard fields.updateValue(parts[1], forKey: field) == nil else {
                return .failure(.repeatedField(field))
            }
        }
        guard let version = fields[.version] else {
            return .failure(unknown ? .unknownField : .missingField(.version))
        }
        guard version != "1" else {
            return .failure(.versionOne)
        }
        guard version == "2" else {
            return .failure(.unsupportedVersion)
        }
        guard !unknown else {
            return .failure(.unknownField)
        }
        if let field = required.first(where: { fields[$0] == nil }) {
            return .failure(.missingField(field))
        }
        var dotted: [PairingLinkField: DottedIPv4] = [:]
        for field in [PairingLinkField.local, .tailnet] {
            guard let text = fields[field] else { continue }
            guard let address = DottedIPv4(dotted: text) else {
                return .failure(.addressNotDottedIPv4(field))
            }
            // As the addresses event refuses them: a phone would dial no Mac there.
            guard address.canBeListenedOn else {
                return .failure(.addressNoMacListensOn(field))
            }
            dotted[field] = address
        }
        var hostname: LocalHostname?
        if let text = fields[.hostname] {
            guard let name = LocalHostname(text) else {
                return .failure(.hostnameNotLocal)
            }
            hostname = name
        }
        let addresses: MacAddresses
        do throws(MacAddressesProblem) {
            addresses = try MacAddresses(local: dotted[.local], hostname: hostname, tailnet: dotted[.tailnet])
        } catch {
            switch error {
            case .localAndHostnameApart: return .failure(.localAndHostnameApart)
            case .noAddress: return .failure(.noAddress)
            }
        }
        guard let panelPort = port(fields[.panelPort]!) else {
            return .failure(.portNotIn1025To65535(.panelPort))
        }
        guard let pairingPort = port(fields[.pairingPort]!) else {
            return .failure(.portNotIn1025To65535(.pairingPort))
        }
        guard let macKeyBytes = base64url(fields[.macKey]!) else {
            return .failure(.notBase64url(.macKey))
        }
        guard let macKey = MacKeyPin(sha256: macKeyBytes) else {
            return .failure(.wrongDecodedLength(.macKey))
        }
        guard let codeBytes = base64url(fields[.code]!) else {
            return .failure(.notBase64url(.code))
        }
        guard let code = PairingCode(bytes: codeBytes) else {
            return .failure(.wrongDecodedLength(.code))
        }
        return .success(PairingLink(
            addresses: addresses,
            panelPort: panelPort,
            pairingPort: pairingPort,
            macKey: macKey,
            code: code))
    }

    static func port(_ text: Substring) -> UInt16? {
        guard let value = decimal(text, atMost: 65535), value >= 1025 else {
            return nil
        }
        return UInt16(value)
    }

    static let base64urlAlphabet = Set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_".utf8)

    /// Decodes unpadded base64url, refusing any other alphabet, padding, or a spelling
    /// whose unused trailing bits are set, so each byte string has exactly one accepted text.
    static func base64url(_ text: Substring) -> Data? {
        guard text.utf8.allSatisfy(base64urlAlphabet.contains) else {
            return nil
        }
        var standard = text.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        standard += String(repeating: "=", count: (4 - standard.count % 4) % 4)
        guard let bytes = Data(base64Encoded: standard), bytes.base64EncodedString() == standard else {
            return nil
        }
        return bytes
    }
}

public enum PanelEndpointError: Error, Equatable {
    case invalidAddress(String)
    case invalidHostname(String)
    case invalidAddresses(MacAddressesProblem)
    case invalidPort(UInt16)
    case invalidPinLength(Int)
}

public struct PanelEndpoint: Equatable, Sendable {
    public let addresses: MacAddresses
    public let port: UInt16
    public let macKey: MacKeyPin

    fileprivate init(addresses: MacAddresses, port: UInt16, macKey: MacKeyPin) {
        self.addresses = addresses
        self.port = port
        self.macKey = macKey
    }

    /// This endpoint at the addresses the Mac sent on a connection that passed its key pin; port and pin stay.
    public func moved(to addresses: MacAddresses) -> PanelEndpoint {
        PanelEndpoint(addresses: addresses, port: port, macKey: macKey)
    }

    /// A saved pairing's endpoint: every address the QR gave, the panel port and the key pin.
    public init(local: String?, hostname: String?, tailnet: String?, port: UInt16,
                macKeySHA256: Data) throws(PanelEndpointError) {
        func dotted(_ text: String?) throws(PanelEndpointError) -> DottedIPv4? {
            guard let text else { return nil }
            guard let address = DottedIPv4(dotted: text[...]) else { throw .invalidAddress(text) }
            return address
        }
        let localAddress = try dotted(local)
        let tailnetAddress = try dotted(tailnet)
        var localHostname: LocalHostname?
        if let hostname {
            guard let name = LocalHostname(hostname[...]) else { throw .invalidHostname(hostname) }
            localHostname = name
        }
        let addresses: MacAddresses
        do throws(MacAddressesProblem) {
            addresses = try MacAddresses(local: localAddress, hostname: localHostname, tailnet: tailnetAddress)
        } catch {
            throw .invalidAddresses(error)
        }
        guard port >= 1025 else { throw .invalidPort(port) }
        guard let key = MacKeyPin(sha256: macKeySHA256) else { throw .invalidPinLength(macKeySHA256.count) }
        self.init(addresses: addresses, port: port, macKey: key)
    }
}
