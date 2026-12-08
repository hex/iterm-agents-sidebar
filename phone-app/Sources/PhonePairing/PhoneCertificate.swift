// ABOUTME: Makes the phone's self-signed TLS client certificate for its P-256 key, as the Mac accepts it.
// ABOUTME: The signing key is any Certificate.PrivateKey: a software key in tests, the Keychain key in the app.
import Crypto
import Foundation
import SwiftASN1
import X509

public struct PhoneCertificate: Sendable {
    public let pem: String
    public let der: [UInt8]
}

public enum PhoneCertificateFailure: Error, Equatable {
    case keyIsNotP256
    /// The key would not sign, such as the Keychain key when its owner cancels Face ID; carries the key's error.
    case signingFailed(String)
}

extension PhoneCertificate {
    static let lifetime: TimeInterval = 36500 * 86400

    public static func restore(der: [UInt8]) throws -> PhoneCertificate {
        let certificate = try Certificate(derEncoded: der)
        return PhoneCertificate(pem: try certificate.serializeAsPEM().pemString, der: der)
    }

    public static func make(signingKey: Certificate.PrivateKey, now: Date) -> Result<PhoneCertificate, PhoneCertificateFailure> {
        guard P256.Signing.PublicKey(signingKey.publicKey) != nil else {
            return .failure(.keyIsNotP256)
        }
        // X.509 times hold whole seconds and swift-certificates rounds to the nearest, which could
        // start the validity up to half a second after now; the floor never starts it late.
        let start = Date(timeIntervalSince1970: now.timeIntervalSince1970.rounded(.down))
        let name = try! DistinguishedName { CommonName("agents-sidebar phone") }
        let certificate: Certificate
        do {
            certificate = try Certificate(
                version: .v3,
                serialNumber: Certificate.SerialNumber(),
                publicKey: signingKey.publicKey,
                notValidBefore: start,
                notValidAfter: start + lifetime,
                issuer: name,
                subject: name,
                signatureAlgorithm: .ecdsaWithSHA256,
                extensions: try! Certificate.Extensions {
                    Critical(BasicConstraints.notCertificateAuthority)
                    try ExtendedKeyUsage([.clientAuth])
                },
                issuerPrivateKey: signingKey)
        } catch {
            return .failure(.signingFailed(String(describing: error)))
        }
        var serializer = DER.Serializer()
        try! serializer.serialize(certificate)
        return .success(PhoneCertificate(pem: try! certificate.serializeAsPEM().pemString, der: serializer.serializedBytes))
    }
}
