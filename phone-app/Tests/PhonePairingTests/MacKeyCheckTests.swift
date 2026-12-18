// ABOUTME: Checks the pin of the Mac's public key against leaf certificates the Mac's own code makes.
// ABOUTME: A leaf matches only when the SHA-256 of its SubjectPublicKeyInfo DER equals the QR's pin.
import Foundation
import Testing
@testable import PhonePairing
import Crypto
import X509

@Test func leafFromThePinnedKeyMatches() throws {
    try MacSide.withScratchFolder { folder in
        let identity = try MacSide.makeIdentity(in: folder)
        let pin = try #require(MacKeyPin(sha256: identity.spkiSHA256))
        let leaf = try MacSide.certificateDER(atPath: identity.certificatePath)
        #expect(pin.check(leafDER: leaf) == .matches)
    }
}

@Test func leafFromAnotherKeyIsAnotherKey() throws {
    try MacSide.withScratchFolder { folder in
        let pinned = try MacSide.makeIdentity(in: folder.appendingPathComponent("pinned"))
        let other = try MacSide.makeIdentity(in: folder.appendingPathComponent("other"))
        #expect(pinned.spkiSHA256 != other.spkiSHA256)
        let pin = try #require(MacKeyPin(sha256: pinned.spkiSHA256))
        let leaf = try MacSide.certificateDER(atPath: other.certificatePath)
        #expect(pin.check(leafDER: leaf) == .anotherKey)
    }
}

@Test(arguments: [[], [0x30, 0x00], Array("not a certificate".utf8)])
func bytesThatAreNotACertificateAreRefused(leaf: [UInt8]) throws {
    let pin = try #require(MacKeyPin(sha256: Data(repeating: 0, count: 32)))
    #expect(pin.check(leafDER: leaf) == .notACertificate)
}

@Test func certificateReissuedForTheSameKeyStillMatches() throws {
    try MacSide.withScratchFolder { folder in
        let identity = try MacSide.makeIdentity(in: folder)
        let reissued = folder.appendingPathComponent("reissued.pem").path
        try MacSide.run([MacSide.openssl, "req", "-new", "-x509", "-key", identity.keyPath, "-days", "36500",
                         "-subj", "/CN=agents-sidebar", "-addext", "basicConstraints=critical,CA:FALSE",
                         "-out", reissued])
        let original = try MacSide.certificateDER(atPath: identity.certificatePath)
        let leaf = try MacSide.certificateDER(atPath: reissued)
        #expect(leaf != original)
        let pin = try #require(MacKeyPin(sha256: identity.spkiSHA256))
        #expect(pin.check(leafDER: leaf) == .matches)
    }
}

/// The pin computed the way phone_identity.py computes it: `openssl x509 -pubkey -noout`,
/// the PEM body base64-decoded, then SHA-256.
func pinAsTheMacComputesIt(certificatePath: String) throws -> (spki: Data, sha256: Data) {
    let pem = String(decoding: try MacSide.run([MacSide.openssl, "x509", "-pubkey", "-noout", "-in", certificatePath]),
                     as: UTF8.self)
    let body = pem.split(separator: "\n").filter { !$0.hasPrefix("-----") }.joined()
    let spki = try #require(Data(base64Encoded: body))
    return (spki, Data(SHA256.hash(data: spki)))
}

@Test func pinMatchesForACertificateOpensslMakesAsTheMacDoes() throws {
    try MacSide.withScratchFolder { folder in
        let key = folder.appendingPathComponent("key.pem").path
        let cert = folder.appendingPathComponent("cert.pem").path
        try MacSide.run([MacSide.openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt",
                         "ec_paramgen_curve:prime256v1", "-pkeyopt", "ec_param_enc:named_curve",
                         "-nodes", "-days", "36500", "-subj", "/CN=agents-sidebar", "-addext",
                         "basicConstraints=critical,CA:FALSE", "-keyout", key, "-out", cert])
        let mac = try pinAsTheMacComputesIt(certificatePath: cert)
        #expect(mac.spki.count == 91)
        let pin = try #require(MacKeyPin(sha256: mac.sha256))
        let leaf = try MacSide.certificateDER(atPath: cert)
        #expect(pin.check(leafDER: leaf) == .matches)

        // The bare 65-byte point, which is what a key export gives, must not pass for the pin.
        let point = try Certificate(derEncoded: leaf).publicKey.subjectPublicKeyInfoBytes
        #expect(point.count == 65)
        #expect(Data(SHA256.hash(data: Array(point))) != mac.sha256)
    }
}
