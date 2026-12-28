// ABOUTME: Opens one sealed notice with a test phone's private key.
// ABOUTME: Reads the encapsulated key and ciphertext together on standard input.
import CryptoKit
import Foundation

let key = try P256.KeyAgreement.PrivateKey(pemRepresentation:
    String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8))
let sealed = FileHandle.standardInput.readDataToEndOfFile()
var recipient = try HPKE.Recipient(privateKey: key, ciphersuite: .P256_SHA256_AES_GCM_256,
                                   info: Data("agents-sidebar notice 1".utf8),
                                   encapsulatedKey: sealed.prefix(65))
FileHandle.standardOutput.write(try recipient.open(Data(sealed.dropFirst(65))))
