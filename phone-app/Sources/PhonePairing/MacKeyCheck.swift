// ABOUTME: Checks a server leaf certificate against the Mac's public-key pin from the QR code.
// ABOUTME: Hashes the leaf's whole SubjectPublicKeyInfo DER, as the Mac does, and compares in constant time.
import Crypto
import SwiftASN1
import X509

public enum MacKeyCheck: Equatable, Sendable {
    case matches
    /// The leaf carries another public key: whatever answered is not this Mac, which reads as "Mac not found"
    /// (decision 16).
    case anotherKey
    /// The bytes do not parse as an X.509 certificate with a key swift-certificates reads.
    case notACertificate
}

extension MacKeyPin {
    public func check(leafDER: [UInt8]) -> MacKeyCheck {
        let certificate: Certificate
        do {
            certificate = try Certificate(derEncoded: leafDER)
        } catch {
            return .notACertificate
        }
        var serializer = DER.Serializer()
        try! serializer.serialize(certificate.publicKey)
        let leafPin = Array(SHA256.hash(data: serializer.serializedBytes))
        return constantTimeEqual(leafPin, Array(sha256)) ? .matches : .anotherKey
    }
}

/// Compares two equal-length byte arrays in time that depends only on their length, never on
/// where they first differ. Written out because on Apple platforms Crypto is CryptoKit, whose
/// digest equality documents no timing guarantee.
func constantTimeEqual(_ left: [UInt8], _ right: [UInt8]) -> Bool {
    precondition(left.count == right.count, "constant-time comparison of \(left.count) and \(right.count) bytes")
    var difference: UInt8 = 0
    for index in left.indices {
        difference |= left[index] ^ right[index]
    }
    return difference == 0
}
