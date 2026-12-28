// ABOUTME: Opens the seal a push carries: HPKE base mode to this phone's P-256 key, as the push phone design's formats fix it.
import CryptoKit
import Foundation

public enum NoticeSeal {
    private static let info = Data("agents-sidebar notice 1".utf8)
    /// How long the X9.63 form of the encapsulated P-256 key is, which the ciphertext follows.
    private static let encapsulatedKeyLength = 65

    /// The notice in `sealed`, base64 of the encapsulated key and the ciphertext.
    public static func open(_ sealed: String, with key: P256.KeyAgreement.PrivateKey) throws(NoticeProblem) -> Notice {
        guard let bytes = Data(base64Encoded: sealed) else { throw .notBase64 }
        let notice: Data
        do {
            var recipient = try HPKE.Recipient(privateKey: key, ciphersuite: .P256_SHA256_AES_GCM_256, info: info,
                                               encapsulatedKey: Data(bytes.prefix(encapsulatedKeyLength)))
            notice = try recipient.open(Data(bytes.dropFirst(encapsulatedKeyLength)))
        } catch {
            throw .notOpened
        }
        return try Notice(json: notice)
    }
}
