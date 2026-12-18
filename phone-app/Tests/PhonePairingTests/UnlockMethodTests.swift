// ABOUTME: Checks the unlock button names what LAContext offers: the enrolled biometry, else the passcode.
import LocalAuthentication
import Testing
@testable import PhonePairing

@Test func theUnlockButtonNamesTheEnrolledBiometryElseThePasscode() {
    let enrolled: [(LABiometryType, String, String)] = [(.faceID, "Face ID", "faceid"), (.touchID, "Touch ID", "touchid"),
                                                        (.opticID, "Optic ID", "opticid")]
    for (biometry, name, symbol) in enrolled {
        let method = UnlockMethod(biometry: biometry, biometryUsable: true)
        #expect([method.name, method.symbol] == [name, symbol])
    }
    // A Face ID iPhone with no face enrolled, or with Face ID off for the app, unlocks by passcode.
    let notEnrolled = UnlockMethod(biometry: .faceID, biometryUsable: false)
    #expect([notEnrolled.name, notEnrolled.symbol] == ["Passcode", "lock"])
    let none = UnlockMethod(biometry: .none, biometryUsable: true)
    #expect([none.name, none.symbol] == ["Passcode", "lock"])
    #expect(UnlockMethod(biometry: .touchID, biometryUsable: true).unlockTitle == "Unlock with Touch ID")
    #expect(UnlockMethod(biometry: .faceID, biometryUsable: false).retryTitle == "Try Passcode again")
}
