// ABOUTME: Sends the panel requests a tap builds, a photo among them, keeps each one in flight past the sheet that started
// ABOUTME: it, and says how each ended as a toast: sent, declined in the Mac's words, not sent (with Retry, or for a held
// ABOUTME: or dialog action a reminder to confirm again), may have happened, unreadable.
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
        case let .retained(_, failure):
            of(failure.result() as PanelResult<Never>, action: action)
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

    static func photo(_ answer: PhotoSendAnswer) -> PanelOutcome {
        switch answer {
        case .now, .turnEnd: PanelOutcome(kind: .accepted, text: answer.toast)
        case .notSent: PanelOutcome(kind: .declined, text: answer.toast)
        }
    }

    /// Confirmed actions require another confirmation, never a one-tap Retry.
    func held(_ action: String) -> PanelOutcome {
        kind == .notSent ? PanelOutcome(kind: kind, text: "\(text) \(PanelTrayFacts.confirmAgain(action))") : self
    }

    /// A refusal names the Mac's own reason; the gateway's refusals are its JSON error words.
    private static func refused(_ refusal: PanelRefusal, action: String) -> PanelOutcome {
        switch refusal {
        case let .declined(reason), let .draft(reason), let .invalid(reason):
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
    var action: String
    var stashTarget: PanelSessionID?
    /// Nil while the request is out.
    var outcome: PanelOutcome?
    /// A photo's share of its request written, in percent, while it is out; nil for every other request.
    var progress: Int?

    /// What the toast says: how the request ended, or that it is out, with the share of a photo written.
    var words: String {
        if let outcome { return outcome.text }
        if let progress { return "sending \(action.lowercased()) \(progress)%" }
        return "sending \(action)"
    }

    static func == (lhs: PanelToast, rhs: PanelToast) -> Bool {
        lhs.id == rhs.id && lhs.outcome == rhs.outcome && lhs.progress == rhs.progress && lhs.stashTarget == rhs.stashTarget
    }
}

/// A camera upload stays with the card chosen at the tap, even if the owner switches targets during the encode.
@MainActor
@Observable
final class CameraUpload: Identifiable {
    let session: PanelSessionID
    let subject: String
    let sent = Date()
    var jpeg: Data?
    var upload: ShotStrip.Upload = .sending(0)
    var send: ShotStrip.Send = .ready
    var last: PanelShot?
    var fetchedAt: Double?
    var reply: PanelResult<ShotReply>?
    var dismissed = false
    @ObservationIgnored var reading: Task<Void, Never>?

    init(session: PanelSessionID, subject: String) {
        self.session = session
        self.subject = subject
    }

    func strip(_ row: PanelRow?, now: Date = Date()) -> ShotStrip {
        ShotStrip(sessionID: session.text, upload: upload, row: row, last: last, send: send,
                  now: now.timeIntervalSince1970, fetchedAt: fetchedAt)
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
    private(set) var answering: [String: PanelAnswerMark] = [:]
    /// The list and the tray tick the same step, even when both are visible on iPad.
    private var selections: [String: (asked: PanelAsked, ticks: Set<Int>)] = [:]

    func ticks(for session: String, asked: PanelAsked) -> Set<Int> {
        guard let selection = selections[session], selection.asked == asked else { return [] }
        return selection.ticks
    }

    func toggle(_ number: Int, for session: String, asked: PanelAsked) {
        guard answering[session] == nil else { return }
        var ticks = ticks(for: session, asked: asked)
        ticks.formSymmetricDifference([number])
        selections[session] = (asked, ticks)
    }
    /// Each card's context read, by session id, from its start to the breakdown the Mac answered.
    private(set) var contexts: [String: PanelContextReading] = [:]
    @ObservationIgnored private let panel: PanelSession
    /// A card's move is on its way to the Mac's order.
    @ObservationIgnored private var moving = false
    private var photoInFlight: Int?
    var uploading: Bool { photoInFlight != nil }
    var cameraRows: [PanelRow] { panel.frame?.groups.first { $0.name == "AGENTS" }?.rows ?? [] }
    @ObservationIgnored private var nextID = 0
    /// What sends a toast's request again, for the toasts whose request never reached the Mac.
    private struct Resend {
        var answerSession: String?
        let run: () -> Void
    }
    @ObservationIgnored private var resends: [Int: Resend] = [:]

    /// `contexts` and `activity` are a capture's own answers from the Mac.
    init(panel: PanelSession, contexts: [String: PanelContextReading] = [:], activity: PanelActivityWeek? = nil) {
        self.panel = panel
        self.contexts = contexts
        capturedActivity = activity
    }

    /// The report the activity page then shows without a reading.
    let capturedActivity: PanelActivityWeek?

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
    /// With `heldToConfirm`, an action that never reached the Mac offers no Retry and asks for confirmation
    /// again. With `accepted`, an answer supplies the toast in place of "<action> sent to the Mac"; with
    /// `countsBytes`, the toast counts the share of the request written while it is out.
    func send<Answer: Sendable>(_ request: PanelRequest<Answer>, subject: String, action: String,
                                quietWhenAccepted: Bool = false, heldToConfirm: Bool = false,
                                accepted: ((Answer) -> PanelOutcome)? = nil,
                                countsBytes: Bool = false,
                                answered: @escaping (Answer) -> Void = { _ in }, ended: @escaping () -> Void = {}) {
        let id = toast(subject: subject, action: action, progress: countsBytes ? 0 : nil)
        deliver(request, toast: id, subject: subject, action: action, quietWhenAccepted: quietWhenAccepted,
                heldToConfirm: heldToConfirm, accepted: accepted, countsBytes: countsBytes, answered: answered,
                ended: ended)
    }

    /// Encodes the photo the owner picked off the main actor at `size` and sends it to `session`, whose Mac puts it into
    /// the card's prompt; its toast counts the bytes written, and one the phone could not read or encode says why.
    /// -> the toast's id, which the terminal's photo line follows.
    @discardableResult
    func sendPhoto(_ picked: Result<Data, PhotoPickFailure>, size: PhotoSize, words: PhotoWords,
                   session: PanelSessionID, subject: String) -> Int {
        let id = toast(subject: subject, action: Self.photoAction, progress: 0)
        guard !uploading else {
            settle(id, PanelOutcome(kind: .declined, text: "Photo not sent: this phone is already sending a photo"))
            return id
        }
        photoInFlight = id
        Task { [weak self] in
            let encoded: Result<PanelPhoto, PhotoPreparationFailure>
            switch picked {
            case let .failure(failure):
                self?.settle(id, PanelOutcome(kind: .declined, text: "\(Self.photoAction) not sent: \(failure.words)"))
                return
            case let .success(bytes):
                encoded = await Task.detached(priority: .userInitiated) { PhotoEncoding.encode(bytes, size: size) }.value
            }
            guard let self else { return }
            switch encoded {
            case let .failure(refused):
                settle(id, PanelOutcome(kind: .declined, text: "\(Self.photoAction) not sent: \(refused.words)"))
            case let .success(photo):
                deliver(.photo(session, photo, words: words), toast: id, subject: subject, action: Self.photoAction,
                        quietWhenAccepted: false, heldToConfirm: false, accepted: PanelOutcome.photo, countsBytes: true,
                        answered: { _ in }, ended: {})
            }
        }
        return id
    }

    func sendShot(_ canvas: ShotCanvas, size: PhotoSize, session: PanelSessionID, subject: String) -> CameraUpload? {
        guard !uploading else { return nil }
        let id = toast(subject: subject, action: Self.photoAction, progress: 0)
        let shot = CameraUpload(session: session, subject: subject)
        photoInFlight = id
        Task {
            let encoded = await Task.detached(priority: .userInitiated) {
                canvas.burn().flatMap { PhotoEncoding.encode($0, size: size) }
            }.value
            let result: PanelResult<ShotName>
            switch encoded {
            case let .failure(failure):
                result = failure.shotResult
            case let .success(photo):
                shot.jpeg = photo.jpeg
                do {
                    result = try await panel.send(.shot(session, photo), written: photoProgress(id, shot: shot))
                } catch {
                    result = .noAnswer("The connection closed before the Mac replied.")
                }
            }
            let outcome: PanelOutcome
            switch result {
            case let .answered(name):
                shot.upload = .typed(name)
                outcome = PanelOutcome(kind: .accepted, text: Self.photoTyped)
            case let .retained(name, _):
                shot.upload = .retained(name)
                outcome = .of(result, action: Self.photoAction)
            default:
                outcome = .of(result, action: Self.photoAction)
                shot.upload = .refused(outcome.text)
            }
            settle(id, outcome)
        }
        return shot
    }

    func cameraRow(_ shot: CameraUpload) -> PanelRow? {
        cameraRows.first { $0.sessionID == shot.session.text }
    }

    func follow(_ shot: CameraUpload) {
        let strip = shot.strip(cameraRow(shot))
        shot.last = strip.last
        if let at = strip.fetchAt { readShot(shot, at: at) }
    }

    func readShot(_ shot: CameraUpload, at: Double) {
        guard let entry = shot.last, entry.state == .answered, entry.at == at else { return }
        let request = PanelRequest.shotReply(shot.session, entry.photo)
        shot.reading?.cancel()
        shot.fetchedAt = at
        shot.reply = nil
        shot.reading = Task { [weak shot, panel] in
            let result = try? await panel.send(request)
            guard !Task.isCancelled, let shot, shot.fetchedAt == at else { return }
            shot.reply = result ?? .noAnswer("The connection closed before the Mac replied.")
        }
    }

    /// An Enter is never queued for a toast retry. Each tap must pass the strip's current checks.
    func sendEnter(_ shot: CameraUpload) {
        guard shot.strip(cameraRow(shot)).sendLive, let enter = PanelPrompt("\n") else { return }
        shot.send = .inFlight
        let request = PanelRequest.prompt(shot.session, text: enter)
        Task { [weak shot] in
            let result = try? await panel.send(request)
            guard let shot else { return }
            if case .answered = result {
                shot.send = .accepted(at: Date().timeIntervalSince1970)
            } else {
                shot.send = .ready
                let id = toast(subject: shot.subject, action: "Send", progress: nil)
                let reply = result ?? .noAnswer("The connection closed before the Mac replied.")
                settle(id, .of(reply, action: "Send"), stashTarget: request.stashTarget(for: reply))
            }
        }
    }

    private func photoProgress(_ id: Int, shot: CameraUpload? = nil) -> @Sendable (Int, Int) -> Void {
        { [weak self] sent, whole in
            let percent = whole > 0 ? sent * 100 / whole : 0
            Task { @MainActor in
                guard let self, self.photoInFlight == id else { return }
                shot?.upload = .sending(percent)
                self.progressed(id, percent: percent)
            }
        }
    }

    /// The upload action and the camera’s confirmation for Put in prompt.
    static let photoAction = "Photo"
    static let photoTyped = "photo typed; add your words and send"

    private func toast(subject: String, action: String, progress: Int?) -> Int {
        nextID += 1
        toasts.append(PanelToast(id: nextID, subject: subject, action: action, progress: progress))
        return nextID
    }

    /// Sends `request` for the toast `id` and settles it with how the request ended.
    private func deliver<Answer: Sendable>(_ request: PanelRequest<Answer>, toast id: Int, subject: String,
                                           action: String, quietWhenAccepted: Bool, heldToConfirm: Bool,
                                           accepted: ((Answer) -> PanelOutcome)?, countsBytes: Bool,
                                           answered: @escaping (Answer) -> Void, ended: @escaping () -> Void,
                                           retryAnswer: Resend? = nil) {
        if countsBytes { photoInFlight = id }
        let written = countsBytes ? photoProgress(id) : nil
        Task { [weak self] in
            guard let self else { return }
            let result: PanelResult<Answer>
            do {
                result = try await panel.send(request, written: written)
            } catch {
                // Only the app ending cancels a send: nothing is left to show.
                if photoInFlight == id { photoInFlight = nil }
                dismiss(id)
                ended()
                return
            }
            if case let .answered(answer) = result { answered(answer) }
            ended()
            let read = PanelOutcome.of(result, action: action)
            var outcome = heldToConfirm ? read.held(action) : read
            if let accepted, case let .answered(answer) = result { outcome = accepted(answer) }
            if outcome.kind == .notSent && !heldToConfirm {
                resends[id] = retryAnswer ?? Resend { [weak self] in
                    self?.send(request, subject: subject, action: action, quietWhenAccepted: quietWhenAccepted,
                               accepted: accepted, countsBytes: countsBytes, answered: answered, ended: ended)
                }
            }
            if quietWhenAccepted && outcome.kind == .accepted {
                dismiss(id)
            } else {
                settle(id, outcome, stashTarget: request.stashTarget(for: result))
            }
        }
    }

    /// Sends an answer to the question on `session`'s card: its rows wait while it is out, and the Mac's answer
    /// spends them (`mark`), so a set moves to its next step, then runs `taken`. No refusal spends the answer.
    func answer(_ request: PanelRequest<PanelDone>, session: String, subject: String, words: String,
                mark: PanelAnswerMark, taken: (() -> Void)?) {
        guard answering[session] == nil else { return }
        answering[session] = mark
        let retry = Resend(answerSession: session) { [weak self] in
            self?.answer(request, session: session, subject: subject, words: words, mark: mark, taken: taken)
        }
        let id = toast(subject: subject, action: words, progress: nil)
        deliver(request, toast: id, subject: subject, action: words, quietWhenAccepted: false,
                heldToConfirm: false, accepted: nil, countsBytes: false,
                answered: { [weak self] _ in
                    self?.marks[session] = mark
                    taken?()
                },
                ended: { [weak self] in self?.answering[session] = nil },
                retryAnswer: retry)
    }

    /// The owner's words for the taskmaster while they are typed: they stay until saved or cancelled, whatever closes
    /// their page or the sheet.
    var promptDraft: PanelExtraPrompt?

    /// The taskmaster's answers a Go back is out for, and those whose session took one, by the answer's id.
    private(set) var goingBack: Set<String> = []
    private(set) var wentBack: Set<String> = []

    /// Asks `session` to go back on one of the taskmaster's answers. Its button waits while the request is out and stays
    /// spent once the Mac typed it; any other end gives the button back.
    func goBack(_ session: PanelSessionID, on answer: String, subject: String) {
        guard !goingBack.contains(answer), !wentBack.contains(answer) else { return }
        goingBack.insert(answer)
        let id = toast(subject: subject, action: "Go back", progress: nil)
        deliver(.goBack(session, on: answer), toast: id, subject: subject, action: "Go back", quietWhenAccepted: false,
                heldToConfirm: false, accepted: nil, countsBytes: false,
                answered: { [weak self] _ in self?.wentBack.insert(answer) },
                ended: { [weak self] in self?.goingBack.remove(answer) },
                retryAnswer: Resend { [weak self] in self?.goBack(session, on: answer, subject: subject) })
    }

    /// The sessions a project's command is out to: their commands wait for its end, so a second tap types none twice.
    private(set) var typingCommand: Set<String> = []

    /// Types a project's command into its session with Return, as page.html's sendCommand does.
    func type(_ command: PanelCommand, into session: PanelSessionID, subject: String) {
        guard !typingCommand.contains(session.text), let text = PanelPrompt(command.typed + "\n") else { return }
        typingCommand.insert(session.text)
        let id = toast(subject: subject, action: command.typed, progress: nil)
        deliver(.prompt(session, text: text), toast: id, subject: subject, action: command.typed,
                quietWhenAccepted: false, heldToConfirm: false, accepted: nil, countsBytes: false,
                answered: { _ in },
                ended: { [weak self] in self?.typingCommand.remove(session.text) },
                retryAnswer: Resend { [weak self] in self?.type(command, into: session, subject: subject) })
    }

    /// The Mac's settings, with no toast: a reading behind an open sheet tells its owner nothing. Nil once cancelled.
    func settings() async -> PanelResult<PanelSettings>? {
        try? await panel.send(.settings)
    }

    /// The taskmaster's last days, with no toast: the page that shows them says how a read ended. Nil once cancelled.
    func taskmasterWeek() async -> PanelResult<PanelTaskmasterWeek>? {
        try? await panel.send(.taskmasterWeek)
    }

    var terminalFrame: PanelFrame { panel.frame ?? PanelFrame(groups: []) }

    /// A terminal on `pane`, for the card named `label`, opened through the panel's look for the Mac.
    func terminal(on pane: PanelPane, label: String) -> TerminalSession {
        TerminalSession(pane: pane, label: label, panel: panel)
    }

    /// Puts the card of session `moved` where `target`'s stands, as a drag on the Mac's panel does: the Mac orders its cards
    /// by hand from then on, and a card dragged from the one it is linked with is untied from it. The order and the names
    /// the Mac remembers come from its settings, which only a save carries back. The cards are the Mac's latest, not those
    /// of a list held still for the drag, so a move starts from what the one before it left; only one is out at a time.
    func reorder(_ moved: String, to target: String) {
        guard let label = panel.frame?.row(moved)?.label else { return }
        guard !moving else {
            return refuseMove(of: label, because: "the last move is still being saved")
        }
        moving = true
        var sheet: PanelSettings?
        send(.settings, subject: label, action: "Move", quietWhenAccepted: true, answered: { sheet = $0 }, ended: { [self] in
            moving = false
            guard let values = sheet?.values, let frame = panel.frame, let row = frame.row(moved),
                  let other = frame.row(target) else { return }
            if case .providerMark(.groups)? = values["provider_mark"], (row.provider ?? "claude") != (other.provider ?? "claude") {
                return refuseMove(of: label, because: "Group by provider keeps each provider's cards together")
            }
            var remembered: [String] = []
            if case let .names(_, names)? = values[PanelNameList.handOrder.rawValue] { remembered = names }
            var byHand = false
            if case .order(.hand)? = values["order"] { byHand = true }
            guard let names = PanelHandOrder.names(moving: moved, to: target, in: frame, remembered: remembered, byHand: byHand),
                  let change = PanelSettingsChange([.order(.hand), .names(.handOrder, names)]) else { return }
            moving = true
            let save = { [self] in
                send(.save(change), subject: label, action: "Move", quietWhenAccepted: true, ended: { [self] in moving = false })
            }
            // An untie the Mac refuses keeps no order back: the two may have come apart there already.
            if row.partner == nil { save() } else {
                send(.untie(pane: moved), subject: label, action: "Untie", ended: save)
            }
        })
    }

    private func refuseMove(of label: String, because reason: String) {
        settle(toast(subject: label, action: "Move", progress: nil),
               PanelOutcome(kind: .declined, text: "Move not sent: \(reason)"))
    }

    /// Reads what fills `session`'s context window: the card shows the read under way, then the breakdown; a read the
    /// Mac did not answer leaves the card as it was and says why in a toast.
    func readContext(_ session: PanelSessionID, subject: String) {
        let id = session.text
        let before = contexts[id]
        contexts[id] = .reading
        send(.context(session), subject: subject, action: "Context", quietWhenAccepted: true,
             answered: { [weak self] read in
                 self?.contexts[id] = PanelContextBreakdown(read.json)
                     .map { .read($0, at: Date().timeIntervalSince1970) } ?? .unreadable
             },
             ended: { [weak self] in
                 if self?.contexts[id] == .reading { self?.contexts[id] = before }
             })
    }

    func stash(_ toast: PanelToast) {
        guard let index = toasts.firstIndex(where: { $0.id == toast.id }),
              let session = toasts[index].stashTarget, toasts[index].outcome != nil else { return }
        toasts[index].outcome = nil
        toasts[index].action = "Stash"
        deliver(.stash(session), toast: toast.id, subject: toast.subject, action: "Stash",
                quietWhenAccepted: false, heldToConfirm: false,
                accepted: { _ in PanelOutcome(kind: .accepted, text: "Stashed. Your text comes back after your next message.") },
                countsBytes: false, answered: { _ in }, ended: {})
    }

    func canRetry(_ toast: PanelToast) -> Bool {
        guard let resend = resends[toast.id] else { return false }
        if let session = resend.answerSession { return answering[session] == nil }
        return toast.action != Self.photoAction || !uploading
    }

    /// Sends a toast's request again, as a new toast; the old one goes.
    func retry(_ toast: PanelToast) {
        guard canRetry(toast), let resend = resends[toast.id] else { return }
        dismiss(toast.id)
        resend.run()
    }

    func dismiss(_ id: Int) {
        toasts.removeAll { $0.id == id }
        resends[id] = nil
    }

    /// A photo's toast, its request `percent` written, while it is out.
    private func progressed(_ id: Int, percent: Int) {
        guard let index = toasts.firstIndex(where: { $0.id == id }), toasts[index].outcome == nil else { return }
        toasts[index].progress = percent
    }

    private func settle(_ id: Int, _ outcome: PanelOutcome, stashTarget: PanelSessionID? = nil) {
        if photoInFlight == id { photoInFlight = nil }
        guard let index = toasts.firstIndex(where: { $0.id == id }) else { return }
        toasts[index].stashTarget = stashTarget
        toasts[index].outcome = outcome
        toasts[index].progress = nil
        let toast = toasts[index]
        AccessibilityNotification.Announcement("\(toast.subject): \(outcome.text)").post()
        guard stashTarget == nil else { return }
        Task { [weak self] in
            try? await Task.sleep(for: Self.shownFor(outcome.kind))
            self?.dismiss(id)
        }
    }

    #if targetEnvironment(simulator)
    /// A capture's toast, shown as a request's would be, staying until the capture ends.
    func show(_ toast: PanelToast, retry: Bool) {
        toasts.append(toast)
        if retry { resends[toast.id] = Resend {} }
    }
    #endif
}
