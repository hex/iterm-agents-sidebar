// ABOUTME: What this phone gives the Mac so that it can send notices here and take answers to them, and which of Apple's two
// ABOUTME: push services its token belongs to.
import CryptoKit
import Foundation

/// This phone as the Mac registers it for notices.
public struct NoticeRegistration: Sendable {
    /// The push service a device token belongs to.
    public enum Environment: String, Sendable {
        case sandbox, production

        /// The one a build signed with `profile`, its embedded provisioning profile, gets its token from: the sandbox
        /// when the profile grants development pushes, else production.
        public init(profile: Data?) {
            self = Self.pushes(grantedBy: profile) == "development" ? .sandbox : .production
        }

        /// The profile's aps-environment. A profile is a signed message with the property list in clear inside it.
        private static func pushes(grantedBy profile: Data?) -> String? {
            guard let profile, let start = profile.range(of: Data("<?xml".utf8))?.lowerBound,
                  let end = profile.range(of: Data("</plist>".utf8), in: start..<profile.endIndex)?.upperBound,
                  let plist = try? PropertyListSerialization.propertyList(from: profile[start..<end], format: nil),
                  let entitlements = (plist as? [String: Any])?["Entitlements"] as? [String: Any] else { return nil }
            return entitlements["aps-environment"] as? String
        }
    }

    let deviceToken: Data
    let environment: Environment
    let topic: String
    let certificate: PhoneCertificate
    let sealTo: P256.KeyAgreement.PublicKey

    /// `topic` is the app's bundle id, `certificate` the answer key's, and `sealTo` the key a notice is sealed to.
    public init(deviceToken: Data, environment: Environment, topic: String, certificate: PhoneCertificate,
                sealTo: P256.KeyAgreement.PublicKey) {
        self.deviceToken = deviceToken
        self.environment = environment
        self.topic = topic
        self.certificate = certificate
        self.sealTo = sealTo
    }
}
