// ABOUTME: What unlocks the phone's key, as LAContext offers it: the enrolled biometry, else the device passcode,
// ABOUTME: with the words and the SF Symbol the unlock button wears.
import LocalAuthentication

public struct UnlockMethod: Equatable, Sendable {
    public let name: String
    public let symbol: String

    /// `biometryUsable` is whether canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics) passed: a phone
    /// with Face ID hardware but no face enrolled still reports .faceID, and unlocks by its passcode.
    public init(biometry: LABiometryType, biometryUsable: Bool) {
        switch biometry {
        case .faceID where biometryUsable: (name, symbol) = ("Face ID", "faceid")
        case .touchID where biometryUsable: (name, symbol) = ("Touch ID", "touchid")
        case .opticID where biometryUsable: (name, symbol) = ("Optic ID", "opticid")
        default: (name, symbol) = ("Passcode", "lock")
        }
    }

    public var unlockTitle: String { "Unlock with \(name)" }
    public var retryTitle: String { "Try \(name) again" }
}
