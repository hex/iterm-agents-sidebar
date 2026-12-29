// ABOUTME: Opens notices sealed here as the spec's "The push" has the Mac seal them: one that opens to its exact fields, and
// ABOUTME: each that must not, by another key, a cut, or a field missing, added or of another type.
import CryptoKit
import Foundation
import Testing
@testable import PhoneNotice

private let phone = P256.KeyAgreement.PrivateKey()

/// `notice` sealed to `key`: the 65-byte encapsulated key, then the ciphertext.
private func sealed(_ notice: String, to key: P256.KeyAgreement.PublicKey) throws -> Data {
    var sender = try HPKE.Sender(recipientKey: key, ciphersuite: .P256_SHA256_AES_GCM_256,
                                 info: Data("agents-sidebar notice 1".utf8))
    let ciphertext = try sender.seal(Data(notice.utf8))
    #expect(sender.encapsulatedKey.count == 65)
    return sender.encapsulatedKey + ciphertext
}

private let permission = #"{"notice":"0123456789abcdef0123456789abcdef","kind":"asks","session":"w0t0p0:SESSION","#
    + #""question":"fedcba9876543210fedcba9876543210","title":"api","text":"Bash: rm -rf build","#
    + #""buttons":[{"pick":"yes","label":"Yes"},{"pick":"no","label":"No"}]}"#

@Test func aSealedNoticeOpensToItsFields() throws {
    let asked = try NoticeSeal.open(sealed(permission, to: phone.publicKey).base64EncodedString(), with: phone)
    #expect(asked == Notice(id: NoticeID("0123456789abcdef0123456789abcdef")!, kind: .asks, session: "w0t0p0:SESSION",
                            question: "fedcba9876543210fedcba9876543210", title: "api", text: "Bash: rm -rf build",
                            buttons: [Notice.Button(pick: .yes, label: "Yes"), Notice.Button(pick: .no, label: "No")]))
    let options = #"{"notice":"0123456789abcdef0123456789abcdef","kind":"asks","session":"s","question":null,"title":"web","#
        + #""text":"Which store?","buttons":[{"pick":1,"label":"Redis"},{"pick":4,"label":"None"}]}"#
    let choice = try NoticeSeal.open(sealed(options, to: phone.publicKey).base64EncodedString(), with: phone)
    #expect(choice.question == nil)
    #expect(choice.buttons == [Notice.Button(pick: .option(NoticeOption(1)!), label: "Redis"),
                               Notice.Button(pick: .option(NoticeOption(4)!), label: "None")])
}

private let finished = #"{"notice":"0123456789abcdef0123456789abcdef","kind":"finished","session":"s","#
    + #""question":null,"title":"web","text":"Finished","buttons":[]}"#

@Test func aFinishedNoticeOpensWithoutAQuestionOrButtons() throws {
    let notice = try NoticeSeal.open(sealed(finished, to: phone.publicKey).base64EncodedString(), with: phone)
    #expect(notice == Notice(id: NoticeID("0123456789abcdef0123456789abcdef")!, kind: .finished, session: "s",
                             question: nil, title: "web", text: "Finished", buttons: []))
    let reference = NoticeReference(notice)
    #expect(NoticeReference(userInfo: reference.userInfo)?.kind == .finished)
}

@Test func anotherPhonesKeyACutAndTextThatIsNotBase64OpenNothing() throws {
    let whole = try sealed(permission, to: phone.publicKey)
    #expect(throws: NoticeProblem.notOpened) {
        try NoticeSeal.open(whole.base64EncodedString(), with: P256.KeyAgreement.PrivateKey())
    }
    for length in [whole.count - 1, 65, 64, 0] {
        #expect(throws: NoticeProblem.notOpened, "cut to \(length) bytes") {
            try NoticeSeal.open(whole.prefix(length).base64EncodedString(), with: phone)
        }
    }
    #expect(throws: NoticeProblem.notBase64) { try NoticeSeal.open("A session needs you", with: phone) }
}

/// `permission` with one piece of its text replaced, and what is wrong with it then.
private let badNotices: [(piece: String, by: String, problem: NoticeProblem)] = [
    (#"{"notice""#, #"{"urgent":true,"notice""#, .unknown("urgent")),
    (#""label":"Yes""#, #""label":"Yes","key":"1""#, .unknown("buttons[0].key")),
    (#""question":"fedcba9876543210fedcba9876543210","#, "", .missing("question")),
    (#","label":"No""#, "", .missing("buttons[1].label")),
    (#""title":"api""#, #""title":7"#, .mistyped("title")),
    (#""question":"fedcba9876543210fedcba9876543210""#, #""question":7"#, .mistyped("question")),
    ("0123456789abcdef0123456789abcdef", "0123456789abcdef", .mistyped("notice")),
    ("0123456789abcdef0123456789abcdef", "0123456789ABCDEF0123456789ABCDEF", .mistyped("notice")),
    (#"[{"pick":"yes","label":"Yes"},{"pick":"no","label":"No"}]"#, "{}", .mistyped("buttons")),
    (#""pick":"yes""#, #""pick":"maybe""#, .mistyped("buttons[0].pick")),
    (#""pick":"yes""#, #""pick":"1""#, .mistyped("buttons[0].pick")),
    (#""pick":"yes""#, #""pick":true"#, .mistyped("buttons[0].pick")),
    (#""pick":"yes""#, #""pick":1.5"#, .mistyped("buttons[0].pick")),
    (#""pick":"yes""#, #""pick":0"#, .mistyped("buttons[0].pick")),
    (#""pick":"yes""#, #""pick":5"#, .mistyped("buttons[0].pick")),
    (#""kind":"asks","#, "", .missing("kind")),
    (#""kind":"asks""#, #""kind":"other""#, .mistyped("kind")),
    (permission, finished.replacingOccurrences(of: "null", with: #""fedcba9876543210fedcba9876543210""#),
     .mistyped("question")),
    (permission, finished.replacingOccurrences(of: "[]", with: #"[{"pick":"yes","label":"Yes"}]"#), .mistyped("buttons")),
    (permission, "[]", .notAnObject),
]

@Test(arguments: badNotices)
func aNoticeOfAnotherShapeIsRefusedByItsField(_ bad: (piece: String, by: String, problem: NoticeProblem)) throws {
    let notice = permission.replacingOccurrences(of: bad.piece, with: bad.by)
    try #require(notice != permission)
    #expect(throws: bad.problem) {
        try NoticeSeal.open(sealed(notice, to: phone.publicKey).base64EncodedString(), with: phone)
    }
}
