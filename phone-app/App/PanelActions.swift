// ABOUTME: Sends the panel requests a tap builds, keeps each one in flight past the sheet that started it, and says how
// ABOUTME: each ended as a toast: sent, declined in the Mac's words, not sent (with Retry, or for a held action the word
// ABOUTME: to hold it again), may have happened, unreadable.
import PhonePairing
import SwiftUI
import UIKit

/// How one request ended, in the words its toast shows.
struct PanelOutcome: Equatable {
    enum Kind: Equatable {
        /// The Mac took the request. It answers before the action runs, or while it runs on, so this says the request
        /// arrived and was accepted, never how the action went: the card shows that.
        case accepted
        /// The Mac would not, or could not, and said why.
        case declined
        /// It never reached the Mac's panel, so nothing happened; Retry sends it again, or for a held action a hold.
        case notSent
        /// It may have reached the Mac: no answer came that says what happened.
        case unknown
    }

    let kind: Kind
    let text: String

    /// The outcome of `result`, for the request whose words are `action` ("Close", "/compact", "Reply"): an answer
    /// reads "<action> sent to the Mac", and a refusal as page.html's "not sent: <the Mac's reason>".
    static func of<Answer>(_ result: PanelResult<Answer>, action: String) -> PanelOutcome {
        switch result {
        case .answered:
            PanelOutcome(kind: .accepted, text: "\(action) sent to the Mac")
        case let .refused(refusal):
            refused(refusal, action: action)
        case let .notSent(notice):
            PanelOutcome(kind: .notSent, text: "\(action) not sent: \(notice)")
        case let .noAnswer(notice):
            PanelOutcome(kind: .unknown, text: "\(action) may have happened: \(notice)")
        case let .unexpected(problem):
            PanelOutcome(kind: .unknown,
                         text: "\(action) may have happened: the phone can't read the Mac's answer (\(problem.words)).")
        }
    }

    /// The outcome of an action a hold confirmed, `action`: one that never reached the Mac says to hold it again, as
    /// a tap on its toast must never send what only a hold may.
    func held(_ action: String) -> PanelOutcome {
        kind == .notSent ? PanelOutcome(kind: kind, text: "\(text) Hold \(action) again to send it.") : self
    }

    /// A refusal names the Mac's own reason; the gateway's refusals are its JSON error words.
    private static func refused(_ refusal: PanelRefusal, action: String) -> PanelOutcome {
        switch refusal {
        case let .declined(reason), let .invalid(reason):
            PanelOutcome(kind: .declined, text: "\(action) not sent: \(reason)")
        case let .failed(reason):
            PanelOutcome(kind: .declined, text: "\(action) failed on the Mac: \(reason)")
        case .notPaired:
            PanelOutcome(kind: .declined, text: "\(action) not sent: this device is not paired with the Mac.")
        case .managedOnMac:
            PanelOutcome(kind: .declined, text: "\(action) not sent: pairing is managed on the Mac.")
        case .accessChanged:
            // The gateway sends the same answer whether access changed before the request reached the panel or while
            // the panel acted on it, so it may have happened.
            PanelOutcome(kind: .unknown, text: "\(action) may have happened: phone access changed on the Mac.")
        case .suspended:
            PanelOutcome(kind: .declined, text: "\(action) not sent: phone access is suspended on the Mac.")
        case .tooManyRequests:
            PanelOutcome(kind: .notSent,
                         text: "\(action) not sent: this phone has as many requests open as the Mac takes.")
        case .expectedJSON:
            PanelOutcome(kind: .declined, text: "\(action) not sent: the Mac expected application/json.")
        case .notFound:
            PanelOutcome(kind: .declined, text: "\(action) not sent: this Mac has no such request.")
        case .bodyTooLarge:
            PanelOutcome(kind: .declined, text: "\(action) not sent: the request is too large for the Mac.")
        case .malformedContentLength:
            PanelOutcome(kind: .declined, text: "\(action) not sent: the Mac read a malformed content length.")
        }
    }
}

extension PanelAnswerProblem {
    /// What was wrong with the answer, for its toast.
    var words: String {
        switch self {
        case let .unexpectedContentType(type): "its type is \(type ?? "missing")"
        case let .notAJSONObject(status, length): "HTTP \(status), \(length) bytes that are not a JSON object"
        case let .unexpectedFields(keys): "it carries \(keys.isEmpty ? "no keys" : keys.joined(separator: ", "))"
        case let .unknownRefusal(status, error): "HTTP \(status), \"\(error)\""
        }
    }
}

/// One request a tap sent, on its toast: what it acts on, and how it stands.
struct PanelToast: Identifiable, Equatable {
    let id: Int
    /// The card's name, or the screen the request came from.
    let subject: String
    /// The request's own words, while it is out.
    let action: String
    /// Nil while the request is out.
    var outcome: PanelOutcome?

    static func == (lhs: PanelToast, rhs: PanelToast) -> Bool {
        lhs.id == rhs.id && lhs.outcome == rhs.outcome
    }
}

/// The panel's sends: each runs in a task of its own, so dismissing the sheet that started it never loses how it ended.
@MainActor
@Observable
final class PanelActions {
    /// Newest last; one stays until it times out or is dismissed, so no outcome replaces another unseen.
    private(set) var toasts: [PanelToast] = []
    /// What this phone answered on each card, by session id, so the rows it spent stay spent.
    private(set) var marks: [String: PanelAnswerMark] = [:]
    /// The cards with an answer out, by session id: their rows wait for it.
    private(set) var answering: Set<String> = []
    /// Each card's context read, by session id, from its start to the breakdown the Mac answered.
    private(set) var contexts: [String: PanelContextReading] = [:]
    @ObservationIgnored private let panel: PanelSession
    @ObservationIgnored private var nextID = 0
    /// What sends a toast's request again, for the toasts whose request never reached the Mac.
    @ObservationIgnored private var resends: [Int: () -> Void] = [:]

    init(panel: PanelSession) {
        self.panel = panel
    }

    /// How long an outcome stays: an accepted one briefly, the others long enough to read twice.
    static func shownFor(_ kind: PanelOutcome.Kind) -> Duration {
        #if targetEnvironment(simulator)
        // A UI test on a loaded Mac sets TOASTS_STAY: its app can stall past a four-second toast before the test looks.
        // Each toast then stays for a minute, or until the test taps it away.
        if ProcessInfo.processInfo.environment["TOASTS_STAY"] != nil { return .seconds(60) }
        #endif
        return kind == .accepted ? .seconds(4) : .seconds(12)
    }

    /// Sends `request` and toasts how it ended. `answered` runs with the answer when the Mac gave one, and `ended`
    /// after it however the request ended, so an `ended` can tell whether the Mac answered. With
    /// `quietWhenAccepted`, an answer shows no toast: the control that sent it already shows what the Mac answered.
    /// With `heldToConfirm`, for an action a hold sent, one that never reached the Mac offers no Retry and says to hold
    /// it again.
    func send<Answer: Sendable>(_ request: PanelRequest<Answer>, subject: String, action: String,
                                quietWhenAccepted: Bool = false, heldToConfirm: Bool = false,
                                answered: @escaping (Answer) -> Void = { _ in }, ended: @escaping () -> Void = {}) {
        nextID += 1
        let id = nextID
        toasts.append(PanelToast(id: id, subject: subject, action: action))
        Task { [weak self] in
            guard let self else { return }
            let result: PanelResult<Answer>
            do {
                result = try await panel.send(request)
            } catch {
                // Only the app ending cancels a send: nothing is left to show.
                dismiss(id)
                ended()
                return
            }
            if case let .answered(answer) = result { answered(answer) }
            ended()
            let read = PanelOutcome.of(result, action: action)
            let outcome = heldToConfirm ? read.held(action) : read
            if outcome.kind == .notSent && !heldToConfirm {
                resends[id] = { [weak self] in
                    self?.send(request, subject: subject, action: action, quietWhenAccepted: quietWhenAccepted,
                               answered: answered, ended: ended)
                }
            }
            if quietWhenAccepted && outcome.kind == .accepted {
                dismiss(id)
            } else {
                settle(id, outcome)
            }
        }
    }

    /// Sends an answer to the question on `session`'s card: its rows wait while it is out, and the Mac's answer
    /// spends them (`mark`), so a set moves to its next step.
    func answer(_ request: PanelRequest<PanelDone>, session: String, subject: String, words: String,
                mark: PanelAnswerMark) {
        answering.insert(session)
        send(request, subject: subject, action: words,
             answered: { [weak self] _ in self?.marks[session] = mark },
             ended: { [weak self] in self?.answering.remove(session) })
    }

    /// A terminal on `pane`, for the card named `label`, opened through the panel's look for the Mac.
    func terminal(on pane: PanelPane, label: String) -> TerminalSession {
        TerminalSession(pane: pane, label: label, panel: panel)
    }

    /// Reads what fills `session`'s context window: the card shows the read under way, then the breakdown; a read the
    /// Mac did not answer leaves the card as it was and says why in a toast.
    func readContext(_ session: String, subject: String) {
        let before = contexts[session]
        contexts[session] = .reading
        send(.context(session), subject: subject, action: "Context", quietWhenAccepted: true,
             answered: { [weak self] read in
                 self?.contexts[session] = PanelContextBreakdown(read.json).map(PanelContextReading.read) ?? .unreadable
             },
             ended: { [weak self] in
                 if self?.contexts[session] == .reading { self?.contexts[session] = before }
             })
    }

    func canRetry(_ toast: PanelToast) -> Bool { resends[toast.id] != nil }

    /// Sends a toast's request again, as a new toast; the old one goes.
    func retry(_ toast: PanelToast) {
        guard let resend = resends[toast.id] else { return }
        dismiss(toast.id)
        resend()
    }

    func dismiss(_ id: Int) {
        toasts.removeAll { $0.id == id }
        resends[id] = nil
    }

    private func settle(_ id: Int, _ outcome: PanelOutcome) {
        guard let index = toasts.firstIndex(where: { $0.id == id }) else { return }
        toasts[index].outcome = outcome
        let toast = toasts[index]
        AccessibilityNotification.Announcement("\(toast.subject): \(outcome.text)").post()
        Task { [weak self] in
            try? await Task.sleep(for: Self.shownFor(outcome.kind))
            self?.dismiss(id)
        }
    }

    #if targetEnvironment(simulator)
    /// A capture's toast, shown as a request's would be, staying until the capture ends.
    func show(_ toast: PanelToast, retry: Bool) {
        toasts.append(toast)
        if retry { resends[toast.id] = {} }
    }
    #endif
}
