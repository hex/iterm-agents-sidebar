// ABOUTME: Owns foreground authentication and hands a saved pairing to the live panel.
import Foundation
import LocalAuthentication
import Observation
import PhonePairing
import Security
import UIKit

/// Where the app keeps whether iOS's Local Network prompt was answered.
private let localNetworkAnsweredKey = "local-network-prompt-answered"

@MainActor
@Observable
final class PairingFlow {
    enum Screen {
        case unlocking
        case locked
        case scan(ScanNotice?)
        case connecting
        case confirm(String)
        case panel
        case scanAgain(String)
        case unlockAgain(String)
    }

    enum ScanNotice {
        case linkRefused(PairingLinkRefusal)
    }

    /// Every address the QR gave, saved with the pairing. A pairing saved before version 2 decodes with none of
    /// them, and PanelEndpoint refuses it as having no address.
    private struct SavedMac: Codable {
        let local: String?
        let hostname: String?
        let tailnet: String?
        let pairingPort: UInt16
        let panelPort: UInt16
        let macKeySHA256: Data

        init(_ link: PairingLink) {
            local = link.addresses.local?.dotted
            hostname = link.addresses.hostname?.name
            tailnet = link.addresses.tailnet?.dotted
            pairingPort = link.pairingPort
            panelPort = link.panelPort
            macKeySHA256 = link.macKey.sha256
        }

        /// This pairing at the addresses the Mac sent on a /live that passed its key pin; ports and key stay.
        init(_ saved: SavedMac, at addresses: MacAddresses) {
            local = addresses.local?.dotted
            hostname = addresses.hostname?.name
            tailnet = addresses.tailnet?.dotted
            pairingPort = saved.pairingPort
            panelPort = saved.panelPort
            macKeySHA256 = saved.macKeySHA256
        }
    }

    private struct Attempt {
        let link: PairingLink
        let secret: PollSecret
        var phase: Phase = .preparing

        enum Phase {
            case preparing
            case submitted(PairingExchange.PairRequest, ContinuousClock.Instant)
            /// The offer, its poll deadline, and the proven candidate: where the request passed the key pin, or the
            /// one that answered a poll after a refusal or a close before the reply ended it at the proven one.
            /// Every poll dials it alone first; once it ended there, the others together, and a refusal there, or a
            /// poll the Mac closes there, reads as the Mac closing its window only when none of them answers with its
            /// key.
            case offered(PairOffer, PairingPollDeadline, proven: MacCandidate)
        }
    }

    private enum Problem: LocalizedError {
        case noApproval
        case deadline
        case pairRefused(PairRefusal)
        case pollRefused(PollRefusal)
        case ended(PairingRequestState)

        var errorDescription: String? {
            switch self {
            case .noApproval: "The device’s owner did not unlock the key."
            case .deadline: "The two-minute pairing deadline passed."
            case .pairRefused(.wrongCode): "The Mac refused this pairing code."
            case .pairRefused(.codeUsed): "The pairing code has already been used."
            case .pairRefused(.tooManyAttempts):
                "Too many failed pairing attempts came from this device’s network address. On your Mac, use Pair "
                    + "another device for a new code, then scan it."
            case .pairRefused(.noWindow): "The pairing window on the Mac is closed."
            case let .pairRefused(.gateway(reason)), let .pollRefused(.gateway(reason)):
                "The Mac refused the request (\(reason.rawValue))."
            case let .pairRefused(refusal): "The Mac refused the pairing request (\(refusal))."
            case let .pollRefused(refusal): "The Mac refused the confirmation check (\(refusal))."
            case .ended(.denied): "Pairing was denied on the Mac."
            case .ended(.expired): "The pairing request expired."
            case .ended(.failed): "The Mac could not save the pairing."
            case let .ended(state): "Pairing ended while the Mac reported \(state.rawValue)."
            }
        }
    }

    private static let savedMacKey = "paired-mac"
    private let defaults = UserDefaults.standard
    /// Whether iOS's Local Network prompt was answered, kept across launches: until then a local dial has 30 s.
    private let prompt = LocalNetworkPrompt(answered: UserDefaults.standard.bool(forKey: localNetworkAnsweredKey)) {
        UserDefaults.standard.set(true, forKey: localNetworkAnsweredKey)
    }
    private let clock = ContinuousClock()
    private let keychain: PhoneIdentity
    @ObservationIgnored private var context: LAContext?
    @ObservationIgnored private var operation: Task<Void, Never>?
    @ObservationIgnored private var inForeground = false
    @ObservationIgnored private var attempt: Attempt?
    @ObservationIgnored private var inactivity = ForegroundInactivity()
    @ObservationIgnored private var inactivityTimer: Task<Void, Never>?

    let panel = PanelSession()
    /// Only for the blurred lock backdrop. Never restore this to the live panel or save it on disk.
    private(set) var lockFrame: PanelFrame?
    private(set) var screen: Screen = .unlocking

    init() {
        let installationKey = "phone-key-installation"
        let installationID: UUID
        if let saved = defaults.string(forKey: installationKey), let id = UUID(uuidString: saved) {
            installationID = id
        } else {
            installationID = UUID()
            defaults.set(installationID.uuidString, forKey: installationKey)
        }
        keychain = PhoneIdentity(installationID: installationID)
    }

    #if targetEnvironment(simulator)
    @ObservationIgnored private var capturing = false

    /// A screen drawn from a capture request: no Face ID, no keychain read, no connection.
    convenience init(capturing request: CaptureRequest) {
        self.init()
        capturing = true
        screen = request.screen
        if let frame = request.frame {
            if request.status == "relocked" {
                // A frame was refused, then the phone locked: the refusal went with the connection, and the next
                // frame reads as current.
                panel.show(frame)
                panel.refuse("A refused frame.")
                panel.suspend()
            }
            panel.show(frame, stale: request.status == "stale", unreachable: request.status == "unreachable")
        }
    }
    #endif

    /// What unlocks the key here, as LAContext offers it; a capture always draws Face ID, whatever the simulator has
    /// enrolled, so its screenshots stay the same.
    var unlockMethod: UnlockMethod {
        #if targetEnvironment(simulator)
        if capturing { return UnlockMethod(biometry: .faceID, biometryUsable: true) }
        #endif
        let context = LAContext()
        var error: NSError?
        // biometryType is set only once canEvaluatePolicy has run.
        let usable = context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)
        return UnlockMethod(biometry: context.biometryType, biometryUsable: usable)
    }

    func sceneChanged(to phase: ForegroundInactivity.ScenePhase) -> Bool {
        #if targetEnvironment(simulator)
        if capturing { return false }
        #endif
        let idleTimerDisabled = inactivity.applyScenePhase(phase)
        switch phase {
        case .active:
            if !inForeground {
                inForeground = true
                unlock()
            }
        case .inactive:
            break
        case .background:
            inForeground = false
            clearAuthentication()
            screen = .unlocking
        }
        return idleTimerDisabled
    }

    func touched() {
        let now = clock.now
        if inactivity.hasExpired(at: now) {
            lockForInactivity()
        } else {
            inactivity.touched(at: now)
        }
    }

    private func startInactivityTimer() {
        guard inactivityTimer == nil, inactivity.deadline != nil else { return }
        inactivityTimer = Task { [weak self, clock] in
            while let deadline = self?.inactivity.deadline {
                do { try await clock.sleep(until: deadline) } catch { return }
                guard !Task.isCancelled else { return }
                if self?.inactivity.hasExpired(at: clock.now) == true {
                    self?.lockForInactivity()
                    return
                }
            }
        }
    }

    private func stopInactivityTimer() {
        inactivityTimer?.cancel()
        inactivityTimer = nil
    }

    private func lockForInactivity() {
        inactivity.lock()
        clearAuthentication()
        screen = .locked
    }

    private func clearAuthentication() {
        stopInactivityTimer()
        operation?.cancel()
        operation = nil
        if let frame = panel.frame { lockFrame = frame }
        panel.suspend()
        context?.invalidate()
        context = nil
    }

    func unlock() {
        guard inForeground, context == nil else { return }
        let foregroundContext = LAContext()
        context = foregroundContext
        screen = .unlocking
        operation = Task {
            do {
                let approved = try await foregroundContext.evaluatePolicy(
                    .deviceOwnerAuthentication, localizedReason: "Unlock the key that pairs this device with your Mac.")
                try checkActive(foregroundContext)
                guard approved else { throw Problem.noApproval }
                foregroundContext.interactionNotAllowed = true
            } catch {
                guard context === foregroundContext, !Task.isCancelled else { return }
                foregroundContext.invalidate()
                context = nil
                screen = .unlockAgain(error.localizedDescription)
                return
            }
            inactivity.unlocked(at: clock.now)
            startInactivityTimer()
            if attempt != nil {
                await runExchange(using: foregroundContext)
            } else if let data = defaults.data(forKey: Self.savedMacKey) {
                await restorePairing(data, using: foregroundContext)
            } else {
                screen = .scan(nil)
            }
        }
    }

    func scan(_ text: String) {
        guard case .scan = screen, let context else { return }
        switch PairingLink.parse(text) {
        case let .failure(refusal):
            screen = .scan(.linkRefused(refusal))
        case let .success(link):
            attempt = Attempt(link: link, secret: PollSecret.generate())
            screen = .connecting
            operation = Task { await runExchange(using: context) }
        }
    }

    func scanAgain() {
        guard context != nil else { unlock(); return }
        operation?.cancel()
        operation = nil
        defaults.removeObject(forKey: Self.savedMacKey)
        lockFrame = nil
        panel.reset()
        screen = .scan(nil)
    }

    private func restorePairing(_ data: Data, using context: LAContext) async {
        do {
            let saved = try PropertyListDecoder().decode(SavedMac.self, from: data)
            await openPanel(saved, using: context)
        } catch {
            screen = .scanAgain("The saved pairing could not be read. \(error)")
        }
    }

    private func openPanel(_ saved: SavedMac, using context: LAContext) async {
        do {
            try checkActive(context)
            let endpoint = try PanelEndpoint(local: saved.local, hostname: saved.hostname, tailnet: saved.tailnet,
                                             port: saved.panelPort, macKeySHA256: saved.macKeySHA256)
            let identity = try keychain.clientIdentity(using: context)
            screen = .panel
            var current = saved
            try await panel.run(endpoint, identity: identity, prompt: prompt) { [weak self] addresses in
                // Saved only from a /live that passed the key pin, in place of the addresses saved before.
                current = SavedMac(current, at: addresses)
                try self?.save(current)
            }
        } catch PhoneIdentityError.keychain(_, errSecItemNotFound) {
            // The pairing stays saved until the owner's Scan again, as every reading leaves it (§3, TLS).
            screen = .scanAgain("This device’s key is missing. Forget this device on your Mac before pairing again.")
        } catch PanelEndpointError.invalidAddresses(.noAddress) {
            screen = .scanAgain("This device was paired by an earlier version of the app. Scan the pairing code on your Mac again.")
        } catch is PanelEndpointError {
            screen = .scanAgain("The saved pairing could not be read. Scan the pairing code on your Mac again.")
        } catch {
            guard self.context === context, !Task.isCancelled else { return }
            lockFrame = nil
            panel.reset()
            screen = .scanAgain(error.localizedDescription)
        }
    }

    private func runExchange(using context: LAContext) async {
        do {
            while let current = attempt {
                try checkActive(context)
                switch current.phase {
                case .preparing:
                    screen = .connecting
                    let phone = try keychain.prepare(using: context)
                    let label = try PairingLabel(UIDevice.current.model)
                    let request = try PairingExchange.post(
                        current.link, secret: current.secret, certificate: phone.certificate, label: label)
                    attempt?.phase = .submitted(request, clock.now + PairingPollDeadline.pairingWindow)
                case let .submitted(request, deadline):
                    screen = .connecting
                    let (reply, proven) = try await submit(request, to: current.link, before: deadline)
                    try checkActive(context)
                    switch PairingExchange.offer(reply) {
                    case let .offer(offer):
                        let pollDeadline = PairingPollDeadline(phoneDeadline: deadline, offerReceivedAt: clock.now)
                        attempt?.phase = .offered(offer, pollDeadline, proven: proven)
                    case let .refused(refusal): throw Problem.pairRefused(refusal)
                    case let .unexpected(problem): throw problem
                    }
                case let .offered(offer, deadline, proven):
                    screen = .confirm(offer.number)
                    try await poll(current, offer: offer, deadline: deadline, proven: proven, using: context)
                }
            }
        } catch {
            guard self.context === context, !Task.isCancelled else { return }
            attempt = nil
            switch error {
            case let reply as HTTPReplyError:
                screen = .scanAgain(reply.pairingNotice)
            case let answer as PairingAnswerProblem:
                screen = .scanAgain("The Mac returned an unexpected pairing answer (\(answer)).")
            case let PhoneCertificateFailure.signingFailed(detail):
                screen = .scanAgain("The device could not sign its certificate (\(detail)).")
            default:
                screen = .scanAgain(error.localizedDescription)
            }
        }
    }

    private func submit(_ request: PairingExchange.PairRequest, to link: PairingLink,
                        before deadline: ContinuousClock.Instant) async throws -> (HTTPReply, MacCandidate) {
        do {
            return try await send(request, to: link, before: deadline)
        } catch let error where PairingExchange.sendsAgain(after: error) {
            return try await send(request, to: link, before: deadline)
        }
    }

    /// Sends the request to the first of the QR's candidates, all dialled together, to answer with the Mac's key -> the
    /// reply and the candidate where it passed the key pin. Every candidate refusing the pairing port reads as the
    /// window closed; a Mac not found throws as it is.
    private func send(_ request: PairingExchange.PairRequest, to link: PairingLink,
                      before deadline: ContinuousClock.Instant) async throws -> (HTTPReply, MacCandidate) {
        do {
            return try await MacDial.first(link.addresses.candidates, prompt: prompt,
                                           make: { try MacConnection.pairing(link, at: $0) }) {
                connection, candidate in
                (try await connection.reply(to: request.bytes(to: candidate),
                                            within: wait(upTo: .seconds(8), before: deadline)), candidate)
            }
        } catch MacDialError.everyAddressRefused {
            throw Problem.pairRefused(.noWindow)
        }
    }

    private func poll(_ current: Attempt, offer: PairOffer, deadline: PairingPollDeadline, proven: MacCandidate,
                      using context: LAContext) async throws {
        let observation: PairingPollDeadline.Observation
        // The proven address for the next poll, which this one's dial may move.
        var next = proven
        do {
            // Read the Mac's answer even if this poll crosses the phone's deadline or starts after it. The proven
            // candidate goes alone first, then the QR's others together.
            let reply = try await MacDial.first(current.link.addresses.candidates, moving: &next, prompt: prompt,
                                                make: { try MacConnection.pairing(current.link, at: $0) }) {
                connection, candidate in
                let request = PairingExchange.poll(current.link, to: candidate, pending: offer.pending,
                                                   secret: current.secret)
                do {
                    return try await connection.reply(to: request, within: deadline.replyTimeout)
                } catch MacConnectionError.closedBeforeReply {
                    throw MacDialClosedBeforeReply()
                }
            }
            observation = .reply(PairingExchange.pollState(reply))
        } catch {
            guard let failure = PairingPollDeadline.Observation(pollFailure: error) else { throw error }
            observation = failure
        }
        try checkActive(context)
        if next != proven {
            attempt?.phase = .offered(offer, deadline, proven: next)
        }
        switch deadline.decide(after: observation, at: clock.now) {
        case let .pollAgain(nextPoll):
            try await clock.sleep(until: nextPoll)
        case .openPanel:
            try await saveAndOpenPanel(current.link, using: context)
        case .deadlinePassed: throw Problem.deadline
        case let .ended(state): throw Problem.ended(state)
        case let .refused(refusal): throw Problem.pollRefused(refusal)
        case let .unexpected(problem): throw problem
        }
    }

    private func saveAndOpenPanel(_ link: PairingLink, using context: LAContext) async throws {
        try checkActive(context)
        let saved = SavedMac(link)
        try save(saved)
        attempt = nil
        await openPanel(saved, using: context)
    }

    private func save(_ saved: SavedMac) throws {
        defaults.set(try PropertyListEncoder().encode(saved), forKey: Self.savedMacKey)
    }

    private func wait(upTo maximum: Duration, before deadline: ContinuousClock.Instant) throws -> Duration {
        try Task.checkCancellation()
        let remaining = clock.now.duration(to: deadline)
        guard remaining > .zero else { throw Problem.deadline }
        return min(maximum, remaining)
    }

    private func checkActive(_ foregroundContext: LAContext) throws {
        try Task.checkCancellation()
        guard context === foregroundContext else { throw CancellationError() }
    }
}
