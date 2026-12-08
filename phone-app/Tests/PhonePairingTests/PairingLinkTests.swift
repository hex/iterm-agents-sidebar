// ABOUTME: Checks the strict parser for the pairing link the Mac's QR code carries, version 2.
// ABOUTME: Each test names one way a scanned string can be refused, or the fields a good one yields.
import Foundation
import Testing
@testable import PhonePairing

let keyText = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
let codeText = "8PHy8_T19vf4-fr7_P3-_w"
let query = "v=2&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)"
let goodLink = "agents-sidebar://pair?\(query)"

@Test func goodLinkYieldsEveryField() throws {
    let link = try PairingLink.parse(goodLink).get()
    #expect(link.addresses.local?.dotted == "192.0.2.40")
    #expect(link.addresses.hostname?.name == "example.local")
    #expect(link.addresses.tailnet?.dotted == "100.64.0.1")
    #expect(link.panelPort == 47801)
    #expect(link.pairingPort == 47802)
    #expect(link.macKey.sha256 == Data(0..<32))
    #expect(link.code.bytes == Data(0xf0...0xff))
}

/// The string tests/test_phone_qr.py keeps equal to what the Mac's phone_qr.pairing_string writes: a field renamed on
/// either side breaks one of the two tests.
@Test func theStringTheMacWritesParses() throws {
    let fixture = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/pairing-string.txt")
    let text = String(decoding: try Data(contentsOf: fixture), as: UTF8.self)
    let link = try PairingLink.parse(text).get()
    #expect(link.addresses.local?.dotted == "192.0.2.40")
    #expect(link.addresses.hostname?.name == "example.local")
    #expect(link.addresses.tailnet?.dotted == "100.64.0.1")
    #expect(link.panelPort == 49152)
    #expect(link.pairingPort == 49153)
    #expect(link.macKey.sha256 == Data(0..<32))
    #expect(link.code.bytes == Data(repeating: 0xa5, count: 16))
}

@Test(arguments: [
    "",
    "https://pair?\(query)",
    "AGENTS-SIDEBAR://pair?\(query)",
    "agents-sidebar://PAIR?\(query)",
    "agents-sidebar:/pair?\(query)",
    "agents-sidebar://pair/?\(query)",
    "agents-sidebar://user\u{40}pair?\(query)",
    "agents-sidebar://pair\(query)",
    " agents-sidebar://pair?\(query)",
    "agents-sidebar://pair\u{FF1F}\(query)",
    "agents-sidebar://pair?\(query)\u{301}",
    "agents-sidebar://pair?v=2\u{301}&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
])
func otherSchemeOrHostIsNotAPairingLink(text: String) {
    #expect(PairingLink.parse(text) == .failure(.notAPairingLink))
}

@Test(arguments: [
    "agents-sidebar://pair?",
    "agents-sidebar://pair?\(query)&",
    "agents-sidebar://pair?&\(query)",
    "agents-sidebar://pair?v=2&&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
    "agents-sidebar://pair?v&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
    "agents-sidebar://pair?v=2=2&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
    "agents-sidebar://pair?=2&\(query)",
    "agents-sidebar://pair?\(query)==",
    "agents-sidebar://pair?v=2&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)=&c=\(codeText)",
])
func segmentThatIsNotOneNameAndValueIsMalformed(text: String) {
    #expect(PairingLink.parse(text) == .failure(.malformedField))
}

@Test(arguments: [
    "agents-sidebar://pair?\(query)&x=1",
    "agents-sidebar://pair?V=2&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
    "agents-sidebar://pair?\(query)&v%3D=1",
    "agents-sidebar://pair?\(query)&a=100.64.0.1",
    "agents-sidebar://pair?\(query)&L=192.0.2.40",
])
func fieldOutsideTheEightIsUnknown(text: String) {
    #expect(PairingLink.parse(text) == .failure(.unknownField))
}

@Test(arguments: PairingLinkField.allCases)
func fieldGivenTwiceIsRepeated(field: PairingLinkField) throws {
    let segment = try #require(query.split(separator: "&").first { $0.hasPrefix("\(field.rawValue)=") })
    #expect(PairingLink.parse("agents-sidebar://pair?\(query)&\(segment)") == .failure(.repeatedField(field)))
}

func without(_ fields: PairingLinkField...) -> String {
    let names = Set(fields.map { "\($0.rawValue)=" })
    let rest = query.split(separator: "&").filter { segment in !names.contains { segment.hasPrefix($0) } }
    return "agents-sidebar://pair?" + rest.joined(separator: "&")
}

@Test(arguments: [PairingLinkField.version, .panelPort, .pairingPort, .macKey, .code])
func requiredFieldLeftOutIsMissing(field: PairingLinkField) {
    #expect(PairingLink.parse(without(field)) == .failure(.missingField(field)))
}

@Test(arguments: [
    "agents-sidebar://pair?v=1&a=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
    "agents-sidebar://pair?a=100.64.0.1&v=1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
    "agents-sidebar://pair?v=1&l=192.0.2.40&h=example.local&t=100.64.0.1&p=47801&q=47802&k=\(keyText)&c=\(codeText)",
])
func versionOneComesFromAMacToUpdate(text: String) {
    #expect(PairingLink.parse(text) == .failure(.versionOne))
}

func replacing(_ field: PairingLinkField, with value: String) -> String {
    let segments = query.split(separator: "&").map { segment in
        segment.hasPrefix("\(field.rawValue)=") ? "\(field.rawValue)=\(value)" : String(segment)
    }
    return "agents-sidebar://pair?" + segments.joined(separator: "&")
}

@Test(arguments: ["", "3", "0", "02", "+2", "2.0", " 2", "2 ", "11"])
func versionOtherThanTwoIsUnsupported(value: String) {
    #expect(PairingLink.parse(replacing(.version, with: value)) == .failure(.unsupportedVersion))
}

@Test func withoutTailscaleTheLinkCarriesTheLocalAddressAndHostnameAlone() throws {
    let addresses = try PairingLink.parse(without(.tailnet)).get().addresses
    #expect(addresses.local?.dotted == "192.0.2.40")
    #expect(addresses.hostname?.name == "example.local")
    #expect(addresses.tailnet == nil)
}

@Test func withNoTurnedOnNetworkTheLinkCarriesTheTailnetAddressAlone() throws {
    let addresses = try PairingLink.parse(without(.local, .hostname)).get().addresses
    #expect(addresses.local == nil)
    #expect(addresses.hostname == nil)
    #expect(addresses.tailnet?.dotted == "100.64.0.1")
}

@Test func aLocalAddressAndHostnameComeTogether() {
    #expect(PairingLink.parse(without(.hostname)) == .failure(.localAndHostnameApart))
    #expect(PairingLink.parse(without(.local)) == .failure(.localAndHostnameApart))
    #expect(PairingLink.parse(without(.hostname, .tailnet)) == .failure(.localAndHostnameApart))
}

@Test func aLinkWithNeitherAddressIsRefused() {
    #expect(PairingLink.parse(without(.local, .hostname, .tailnet)) == .failure(.noAddress))
}

@Test(arguments: [PairingLinkField.local, .tailnet], [
    "", "100.101.102", "100.101.102.103.104", "100.101.102.256", "100.101.102.1000",
    "100.101.102.03", "100.101..103", "100.101.102.", ".100.101.102", "100.101.102.+3",
    "100.101.102.-3", "100.101.102.0x1", "1684825703", "::1", "[fd7a:115c:a1e0::1]",
    "mac.example.ts.net", "example.local", "100.101.102.103:47801", "100.101.102.10 ",
])
func addressThatIsNotDottedIPv4IsRefused(field: PairingLinkField, value: String) {
    #expect(PairingLink.parse(replacing(field, with: value)) == .failure(.addressNotDottedIPv4(field)))
}

@Test(arguments: ["100.64.0.1", "10.0.0.0", "192.0.2.255", "223.255.255.255", "240.0.0.1"])
func addressAMacCanListenOnIsAccepted(value: String) throws {
    #expect(try PairingLink.parse(replacing(.local, with: value)).get().addresses.local?.dotted == value)
    #expect(try PairingLink.parse(replacing(.tailnet, with: value)).get().addresses.tailnet?.dotted == value)
}

@Test(arguments: [PairingLinkField.local, .tailnet], ["0.0.0.0", "255.255.255.255", "224.0.0.1", "239.255.255.250"])
func addressNoMacListensOnIsRefusedAsTheAddressesEventRefusesIt(field: PairingLinkField, value: String) {
    #expect(PairingLink.parse(replacing(field, with: value)) == .failure(.addressNoMacListensOn(field)))
}

@Test(arguments: [
    "Studio-2.local", "a.local", "mac.studio.local", String(repeating: "a", count: 63) + ".local",
    Array(repeating: String(repeating: "a", count: 63), count: 3).joined(separator: ".") + "."
        + String(repeating: "a", count: 55) + ".local",
])
func hostnameOfDNSLabelsEndingInDotLocalIsAccepted(value: String) throws {
    #expect(try PairingLink.parse(replacing(.hostname, with: value)).get().addresses.hostname?.name == value)
}

@Test(arguments: [
    "", "local", ".local", "example", "examplelocal", "example.local.", "example.LOCAL", "example.localx", "example..local",
    "-example.local", "example-.local", "exa_mple.local", "exa%20mple.local", "exa+mple.local", "192.0.2.40",
    String(repeating: "a", count: 64) + ".local",
    Array(repeating: String(repeating: "a", count: 63), count: 3).joined(separator: ".") + "."
        + String(repeating: "a", count: 56) + ".local",
])
func hostnameThatIsNotDNSLabelsEndingInDotLocalIsRefused(value: String) {
    #expect(PairingLink.parse(replacing(.hostname, with: value)) == .failure(.hostnameNotLocal))
}

@Test(arguments: [PairingLinkField.panelPort, .pairingPort],
      ["", "0", "1", "80", "1024", "65536", "99999", "100000", "047801", "+47801", "-1", "4780 ", "0x1F4", "4.7"])
func portOutside1025To65535IsRefused(field: PairingLinkField, value: String) {
    #expect(PairingLink.parse(replacing(field, with: value)) == .failure(.portNotIn1025To65535(field)))
}

@Test(arguments: ["1025", "65535"])
func portBoundsAreAccepted(value: String) throws {
    let link = try PairingLink.parse(replacing(.panelPort, with: value)).get()
    #expect(link.panelPort == UInt16(value))
    let other = try PairingLink.parse(replacing(.pairingPort, with: value)).get()
    #expect(other.pairingPort == UInt16(value))
}

@Test(arguments: [
    (PairingLinkField.macKey, "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh+"),
    (.macKey, "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh/"),
    (.macKey, "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwd%48h8"),
    (.macKey, "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh 8"),
    (.macKey, "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh9"),
    (.macKey, "A"),
    (.code, "8PHy8/T19vf4+fr7/P3+/w"),
    (.code, "8PHy8_T19vf4-fr7_P3-_x"),
    (.code, "8PHy8_T19vf4-fr7_P3-_w#"),
    (.code, "8PHy8_T19vf4-fr7_P3-_w\n"),
])
func valueThatIsNotCanonicalUnpaddedBase64urlIsRefused(field: PairingLinkField, value: String) {
    #expect(PairingLink.parse(replacing(field, with: value)) == .failure(.notBase64url(field)))
}

@Test(arguments: [
    (PairingLinkField.macKey, ""),
    (.macKey, "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"),
    (.macKey, "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"),
    (.macKey, codeText),
    (.code, ""),
    (.code, "AAAAAAAAAAAAAAAAAAAA"),
    (.code, "AAAAAAAAAAAAAAAAAAAAAAA"),
    (.code, keyText),
])
func valueOfTheWrongDecodedLengthIsRefused(field: PairingLinkField, value: String) {
    #expect(PairingLink.parse(replacing(field, with: value)) == .failure(.wrongDecodedLength(field)))
}
