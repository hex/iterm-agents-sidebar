// ABOUTME: Checks the phone's self-signed client certificate against the Mac's own acceptance code
// ABOUTME: and against openssl's reading of its version, extensions, validity and signature.
import Crypto
import Foundation
import SwiftASN1
import Testing
import X509
@testable import PhonePairing

/// phone.check_certificate, the daemon's own check of a pairing request's certificate.
func macVerdict(onPEM pem: String) throws -> [String: String] {
    let program = """
    import json, sys
    import phone
    result = phone.check_certificate(sys.stdin.read())
    if isinstance(result, phone.PhoneCertificate):
        print(json.dumps({"accepted": result.sha256.hex()}))
    else:
        print(json.dumps({"refused": str(result.status) + " " + result.body.decode()}))
    """
    return try MacSide.runPython(program, stdin: Data(pem.utf8))
}

func hex(_ bytes: some Sequence<UInt8>) -> String {
    bytes.map { String(format: "%02x", $0) }.joined()
}

@Test func macAcceptsTheCertificateAndHashesItAsThePhoneDoes() throws {
    let key = Certificate.PrivateKey(P256.Signing.PrivateKey())
    let certificate = try PhoneCertificate.make(signingKey: key, now: Date()).get()
    let verdict = try macVerdict(onPEM: certificate.pem)
    #expect(verdict == ["accepted": hex(SHA256.hash(data: certificate.der))])
}

@Test func restoringACertificateKeepsItsExactPEMAndDER() throws {
    let key = Certificate.PrivateKey(P256.Signing.PrivateKey())
    let certificate = try PhoneCertificate.make(signingKey: key, now: Date()).get()
    let restored = try PhoneCertificate.restore(der: certificate.der)
    let opensslDER = try MacSide.run([MacSide.openssl, "x509", "-outform", "DER"],
                                    stdin: Data(restored.pem.utf8))
    #expect(restored.pem == certificate.pem)
    #expect(Data(restored.der) == opensslDER)
}

/// openssl's text reading of a certificate, each line trimmed.
func opensslReading(ofPEM pem: String) throws -> [String] {
    let text = try MacSide.run([MacSide.openssl, "x509", "-noout", "-text"], stdin: Data(pem.utf8))
    return String(decoding: text, as: UTF8.self).split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }
}

/// The lines following `heading` in openssl's reading, up to the next extension heading.
func extensionLines(_ heading: String, in lines: [String]) -> [String]? {
    guard let start = lines.firstIndex(where: { $0.hasPrefix(heading) }) else {
        return nil
    }
    let rest = lines[(start + 1)...].prefix { !$0.hasPrefix("X509v3 ") && !$0.hasPrefix("Signature Algorithm") }
    return [lines[start]] + rest
}

@Test func certificateIsVersion3WithCriticalNotCAAndClientAuthentication() throws {
    let key = Certificate.PrivateKey(P256.Signing.PrivateKey())
    let lines = try opensslReading(ofPEM: try PhoneCertificate.make(signingKey: key, now: Date()).get().pem)
    #expect(lines.contains("Version: 3 (0x2)"))
    #expect(extensionLines("X509v3 Basic Constraints", in: lines) == ["X509v3 Basic Constraints: critical", "CA:FALSE"])
    #expect(extensionLines("X509v3 Extended Key Usage", in: lines) == ["X509v3 Extended Key Usage:", "TLS Web Client Authentication"])
    #expect(lines.filter { $0.hasPrefix("X509v3 ") }
            == ["X509v3 extensions:", "X509v3 Basic Constraints: critical", "X509v3 Extended Key Usage:"])
}

/// Shows the Mac's check is sensitive to what the phone's certificate claims: the same
/// certificate with CA:TRUE is refused, so the acceptance above is not a check that passes anything.
@Test func macRefusesTheSameCertificateClaimingToBeACertificateAuthority() throws {
    let key = Certificate.PrivateKey(P256.Signing.PrivateKey())
    let name = try DistinguishedName { CommonName("agents-sidebar phone") }
    let authority = try Certificate(
        version: .v3, serialNumber: Certificate.SerialNumber(), publicKey: key.publicKey,
        notValidBefore: Date(), notValidAfter: Date() + 86400, issuer: name, subject: name,
        signatureAlgorithm: .ecdsaWithSHA256,
        extensions: try Certificate.Extensions {
            Critical(BasicConstraints.isCertificateAuthority(maxPathLength: nil))
            try ExtendedKeyUsage([.clientAuth])
        },
        issuerPrivateKey: key)
    let verdict = try macVerdict(onPEM: try authority.serializeAsPEM().pemString)
    #expect(verdict == ["refused": #"400 {"error":"certificate can vouch for others"}"#])
}

/// openssl's notBefore and notAfter lines for a certificate.
func opensslValidity(ofPEM pem: String) throws -> [String] {
    let text = try MacSide.run([MacSide.openssl, "x509", "-noout", "-startdate", "-enddate"], stdin: Data(pem.utf8))
    return String(decoding: text, as: UTF8.self).split(separator: "\n").map(String.init)
}

@Test func certificateIsValidFrom36500DaysFromTheWholeSecondBeforeNow() throws {
    let key = Certificate.PrivateKey(P256.Signing.PrivateKey())
    // 1_793_000_000 is 2026-10-26 07:33:20 UTC, and 36500 days later is 2126-10-02 07:33:20 UTC.
    let now = Date(timeIntervalSince1970: 1_793_000_000.75)
    let validity = try opensslValidity(ofPEM: try PhoneCertificate.make(signingKey: key, now: now).get().pem)
    #expect(validity == ["notBefore=Oct 26 07:33:20 2026 GMT", "notAfter=Oct  2 07:33:20 2126 GMT"])
}

@Test(arguments: [
    Certificate.PrivateKey(P384.Signing.PrivateKey()),
    Certificate.PrivateKey(Curve25519.Signing.PrivateKey()),
])
func keyOtherThanP256IsRefused(key: Certificate.PrivateKey) {
    #expect(PhoneCertificate.make(signingKey: key, now: Date()).map(\.pem) == .failure(.keyIsNotP256))
}

/// A signing key that refuses to sign, as the Keychain key does when its owner cancels Face ID.
struct RefusingKey: CustomPrivateKey {
    struct Cancelled: Error, CustomStringConvertible {
        var description: String { "owner cancelled" }
    }

    let publicKey = Certificate.PrivateKey(P256.Signing.PrivateKey()).publicKey
    var defaultSignatureAlgorithm: Certificate.SignatureAlgorithm { .ecdsaWithSHA256 }
    var supportedSignatureAlgorithms: [Certificate.SignatureAlgorithm] { [.ecdsaWithSHA256] }
    static var defaultPEMDiscriminator: String { "PRIVATE KEY" }

    func signSynchronously(bytes: some DataProtocol, signatureAlgorithm: Certificate.SignatureAlgorithm) throws -> Certificate.Signature {
        throw Cancelled()
    }

    func serialize(into coder: inout DER.Serializer) throws {
        throw Cancelled()
    }
}

@Test func keyThatRefusesToSignFailsTheCertificate() {
    let key = Certificate.PrivateKey(RefusingKey())
    #expect(PhoneCertificate.make(signingKey: key, now: Date()).map(\.pem) == .failure(.signingFailed("owner cancelled")))
}

/// Whether openssl verifies the certificate's self-signature and its fitness as a TLS client certificate.
func opensslVerifiesAsClient(der: [UInt8], in folder: URL) throws -> Bool {
    let path = folder.appendingPathComponent("cert-\(UUID().uuidString).pem").path
    try MacSide.run([MacSide.openssl, "x509", "-inform", "DER", "-out", path], stdin: Data(der))
    do {
        try MacSide.run([MacSide.openssl, "verify", "-check_ss_sig", "-purpose", "sslclient", "-CAfile", path, path])
        return true
    } catch is CommandFailed {
        return false
    }
}

@Test func selfSignatureVerifiesUnderTheCertificatesOwnKey() throws {
    try MacSide.withScratchFolder { folder in
        let key = Certificate.PrivateKey(P256.Signing.PrivateKey())
        let der = try PhoneCertificate.make(signingKey: key, now: Date()).get().der
        #expect(try opensslVerifiesAsClient(der: der, in: folder))

        // The last DER byte sits in the signature; with it flipped, the same check must fail.
        var tampered = der
        tampered[tampered.count - 1] ^= 0x01
        #expect(try !opensslVerifiesAsClient(der: tampered, in: folder))
    }
}
