// ABOUTME: Answers a session's question from a button of its notification, with the app in the background and no Face ID:
// ABOUTME: the answer key, every address of the Mac at once, 25 s in all, and a notification for any end but a taken answer.
import Foundation
import OSLog
import PhoneNotice
import PhonePairing
import UIKit
import UserNotifications

@MainActor
enum NoticeAnswering {
    private static let log = Logger(subsystem: "agents-sidebar.phone", category: "notices")

    /// Sends the answer `action` names to what `notice` asks and returns once iOS may suspend the app again. `title` is
    /// the notification's, the session's name.
    static func answer(_ notice: NoticeReference?, action: String, title: String) async {
        let run = Task { await send(action, to: notice) }
        // Its end is the run's: iOS calls this a few seconds before it suspends the app, and the answer then reads as cut.
        let time = UIApplication.shared.beginBackgroundTask(withName: "Answer from a notification") { run.cancel() }
        let outcome = PanelOutcome.of(await run.value, action: "Answer")
        if outcome.kind != .accepted { await post(outcome, title: title, notice: notice) }
        if time != .invalid { UIApplication.shared.endBackgroundTask(time) }
    }

    private static func send(_ action: String, to notice: NoticeReference?) async -> PanelResult<PanelDone> {
        guard let notice, let pick = NoticePick(actionIdentifier: action) else {
            return .notSent("The phone can't read which question this notification asks.")
        }
        let endpoint: PanelEndpoint
        do {
            guard let mac = try SavedMac.read() else { return .notSent("This device is not paired with a Mac.") }
            endpoint = try mac.endpoint
        } catch {
            return .notSent("The saved pairing could not be read. Scan the pairing code on your Mac again.")
        }
        let identity: sec_identity_t
        do {
            identity = try NoticeKeys.answerIdentity()
        } catch {
            return .notSent(error.localizedDescription)
        }
        let request = PanelRequest.answerNotice(notice.notice, pick)
        return await NoticeAnswerSending.send(request) { ready in
            // The Local Network prompt counts as answered: iOS shows none in the background.
            try await MacDial.first(endpoint.addresses.candidates, prompt: LocalNetworkPrompt(answered: true),
                                    make: { try MacConnection.panel(endpoint, at: $0, identity: identity) }) {
                connection, candidate in
                ready()
                return try await connection.reply(to: request.bytes(to: candidate, port: endpoint.port),
                                                  within: request.replyLimit)
            }
        }
    }

    /// Says how the answer ended. The notification it answered is gone by then, so this one opens the session's card too.
    private static func post(_ outcome: PanelOutcome, title: String, notice: NoticeReference?) async {
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = outcome.text
        content.sound = .default
        if let notice { content.userInfo = notice.outcomeInfo }
        let request = UNNotificationRequest(identifier: "answer-\(notice?.notice.text ?? UUID().uuidString)",
                                            content: content, trigger: nil)
        do {
            try await UNUserNotificationCenter.current().add(request)
        } catch {
            log.error("An answer's end could not be shown: \(error.localizedDescription, privacy: .public)")
        }
    }
}
