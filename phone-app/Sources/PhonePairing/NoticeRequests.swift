// ABOUTME: The requests that notifications need, which the panel's own page never sends: this phone's registration with the
// ABOUTME: Mac, taking it back, and the answer a notification's button gives; and what a frame says of each session's wait.
import Foundation
import PhoneNotice

extension PanelRequest where Answer == PanelDone {
    /// Registers this phone for the notices of the Mac's sessions, in place of what it registered before.
    public static func registerNotices(_ registration: NoticeRegistration) -> Self {
        notices(on: true, ["device_token": .text(registration.deviceToken.map { String(format: "%02x", $0) }.joined()),
                           "environment": .text(registration.environment.rawValue),
                           "topic": .text(registration.topic),
                           "certificate": .text(registration.certificate.pem),
                           "seal_to": .text(registration.sealTo.x963Representation.base64EncodedString())])
    }

    /// Takes this phone's registration back.
    public static var removeNotices: Self { notices(on: false, [:]) }

    /// The answer `pick` to what `notice` asked. It names no session and no question: the Mac knows both, and takes it
    /// only while that question stands. Only the answer key's certificate opens this route.
    public static func answerNotice(_ notice: NoticeID, _ pick: NoticePick) -> Self {
        let fields: [String: JSONBody] = ["notice": .text(notice.text), "pick": pick.json]
        return PanelRequest("POST", "/notice-answer", body: Data(jsonText(fields).utf8), answer: done)
    }

    /// The Mac answers a registration with how it stands then and nothing else, so it is done only when that is what
    /// was asked.
    private static func notices(on: Bool, _ fields: [String: JSONBody]) -> Self {
        let body = fields.merging(["on": .flag(on)]) { _, on in on }
        return PanelRequest("POST", "/notices", body: Data(jsonText(body).utf8)) { fields throws(PanelAnswerProblem) in
            guard fields.count == 1, fields["on"].flatMap(strictBool) == on else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return PanelDone()
        }
    }
}

private extension NoticePick {
    var json: JSONBody {
        switch self {
        case .yes: .text("yes")
        case .no: .text("no")
        case let .option(option): .whole(option.number)
        }
    }
}

extension PanelFrame {
    /// Whether each session waits, and for which question, as the notices on the phone are checked against it; a row the
    /// app could not read still says so when its session reads. Nil for the frame a stream opens with before the Mac's
    /// first rebuild: it lists no session and carries no card settings.
    public var noticeRows: [NoticeRow]? {
        guard cardSettings != nil else { return nil }
        return groups.flatMap { group in
            group.rows.map { NoticeRow(session: $0.sessionID, waits: $0.state == .blocked, question: $0.question?.id) }
                + group.unreadable.compactMap { row in
                    row.sessionID.map { NoticeRow(session: $0, waits: row.waiting, question: nil) }
                }
        }
    }
}
