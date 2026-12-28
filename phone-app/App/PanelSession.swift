// ABOUTME: Reads the authenticated panel and tracks the freshness of its live snapshot.
import Foundation
import Observation
import PhonePairing
import Security

@MainActor
@Observable
final class PanelSession {
    /// What the panel shows of the Mac; a lock, the background and a reading that the Mac no longer accepts this
    /// device leave none of it (PanelShown).
    private(set) var shown = PanelShown()
    var frame: PanelFrame? { shown.frame }
    var proven: Bool { shown.proven }
    var stale: Bool { shown.stale }
    /// Why the last frame was refused, while the frame before it is shown; a lock forgets it.
    var snapshotNotice: String? { shown.ageClock.refusal }
    var notice: String? { shown.notice }
    private(set) var cannotReachMac = false
    /// What the card says between looks for the Mac (PanelLoop): why the Mac no longer accepts this device, which
    /// never drops the pairing since a device on the network can forge the closes it reads (§3, TLS), or that the last
    /// look found no Mac; both offer Retry and Scan again.
    var card: MacReachCard { shown.card }
    /// Why the addresses the Mac sent last could not be read or saved, so the saved ones stay.
    var addressesNotice: String? { shown.addressesNotice }
    /// What the cards' ages read: the wall clock while frames are current, held from the moment they stopped being.
    var ageClock: PanelClock { shown.ageClock }

    private let clock = ContinuousClock()
    @ObservationIgnored private var freshnessTimer: Task<Void, Never>?
    @ObservationIgnored private var reachabilityTimer: Task<Void, Never>?
    @ObservationIgnored private var liveConnection: MacConnection?
    @ObservationIgnored private var waitingSince: ContinuousClock.Instant?
    @ObservationIgnored private var elapsedWithoutReply: Duration = .zero
    /// The panel's waits between looks for the Mac, which the owner's Retry ends.
    @ObservationIgnored private let pause = PanelPause()
    /// Where the panel's requests go while a run looks for the Mac; none while locked or in the background.
    @ObservationIgnored private var reach: Reach?
    /// Which run is current, so a reply to a request an ended run sent changes nothing here.
    @ObservationIgnored private var runs = PanelRuns()

    /// The endpoint a run dials, with the addresses the Mac sent last, this device's identity, the Local Network
    /// prompt's state and the run itself.
    private struct Reach {
        var endpoint: PanelEndpoint
        let identity: sec_identity_t
        let prompt: LocalNetworkPrompt
        let run: PanelRuns.Run
    }

    static let notLooking = "The panel is not looking for the Mac now: it is locked or in the background."

    func reset() {
        suspend()
        elapsedWithoutReply = .zero
        cannotReachMac = false
    }

    /// The owner's Retry: the panel looks for the Mac again now, not at its next try.
    func retry() {
        pause.retry()
    }

    func suspend() {
        if let waitingSince {
            elapsedWithoutReply += waitingSince.duration(to: clock.now)
            self.waitingSince = nil
        }
        reachabilityTimer?.cancel()
        reachabilityTimer = nil
        reach = nil
        runs.end()
        liveConnection?.cancelLive()
        liveConnection = nil
        freshnessTimer?.cancel()
        freshnessTimer = nil
        // What the run showed, the card included, belongs to the run a lock or the background ended.
        shown.forget(at: Date().timeIntervalSince1970)
    }

    #if targetEnvironment(simulator)
    /// A capture's refused frame: the one shown stays, stale, with why.
    func refuse(_ notice: String) {
        shown.ageClock.refused(notice, at: Date().timeIntervalSince1970)
    }

    /// A capture's frame, shown as a proven pairing's fresh frame; or gone stale, or from a Mac that stopped answering.
    func show(_ snapshot: PanelFrame, stale: Bool = false, unreachable: Bool = false) {
        shown.frame = snapshot
        shown.proven = true
        shown.freshnessExpired = stale || unreachable
        cannotReachMac = unreachable
    }
    #endif

    /// Looks for the Mac at `endpoint` until cancelled: retries on its own after a failure, and after a reading that
    /// the Mac no longer accepts this device waits for the owner's Retry. `proven` runs at the first answer that proves
    /// the pairing, from when the panel's requests find the Mac. `learned` gets the addresses the Mac sends on a /live
    /// that passed the key pin, which the panel dials from then on.
    func run(_ endpoint: PanelEndpoint, identity: sec_identity_t, prompt: LocalNetworkPrompt, proven: () -> Void,
             learned: (MacAddresses) throws -> Void) async throws {
        var readings = PanelReadings()
        var learning = PanelAddressLearning(endpoint)
        reach = Reach(endpoint: learning.endpoint, identity: identity, prompt: prompt, run: runs.begin())
        startFreshnessTimer()
        startReachabilityTimer()
        try await PanelLoop.run(pause: pause, attempt: { reachedMac in
            try await attempt(&learning, identity: identity, prompt: prompt, proven: proven, learned: learned,
                              readings: &readings, reachedMac: reachedMac)
        }, paused: { [weak self] in self?.markStale() }, card: { [weak self] in
            self?.shown.show($0, at: Date().timeIntervalSince1970)
        })
    }

    private func attempt(_ learning: inout PanelAddressLearning, identity: sec_identity_t, prompt: LocalNetworkPrompt,
                         proven: () -> Void, learned: (MacAddresses) throws -> Void, readings: inout PanelReadings,
                         reachedMac: () -> Void) async throws -> PanelAttemptEnd {
        do {
            let (observation, reached) = try await probe(learning.endpoint, identity: identity, prompt: prompt)
            try Task.checkCancellation()
            switch observation {
            case .requestAnswered, .responseBytes:
                receivedReply()
                reachedMac()
            default: break
            }
            switch readings.record(observation) {
            case .paired:
                if !shown.proven {
                    shown.proven = true
                    proven()
                }
                return try await watch(&learning, at: reached, identity: identity, prompt: prompt, learned: learned,
                                       reachedMac: reachedMac)
            case let .scanAgain(reason):
                return .scanAgain(reason)
            case let .refused(status, reason):
                shown.notice = "The Mac refused the panel request (HTTP \(status)). \(reason)"
                return .refused
            case .awaitingReply:
                return .awaitingReply
            case .networkFailure:
                return .networkFailure
            }
        } catch {
            // Only cancellation of the panel task itself ends the retry loop.
            try Task.checkCancellation()
            let failure = PanelLookFailure(error)
            shown.notice = failure.notice
            return failure.end
        }
    }

    /// Probes the saved addresses, the hostname and the Mac's Bonjour instances, all together (MacDial's panel search)
    /// -> what the probe observed, and the candidate it reached, where the live stream then opens: an instance as the
    /// address it resolved to.
    private func probe(_ endpoint: PanelEndpoint, identity: sec_identity_t,
                       prompt: LocalNetworkPrompt) async throws -> (PanelObservation, MacCandidate) {
        var reached = endpoint.addresses.candidates[0]
        do {
            let reply = try await MacDial.panel(endpoint, browse: { MacBrowser.browse(promptAnswered: { prompt.answered }) },
                                                prompt: prompt,
                                                make: { try MacConnection.panel(endpoint, at: $0, identity: identity) }) {
                connection, candidate in
                reached = candidate
                return try await connection.reply(to: PairingExchange.panelProbe(endpoint, to: candidate),
                                                  within: .seconds(12))
            }
            return (.requestAnswered(PairingExchange.panelProbeOutcome(reply)), reached)
        } catch {
            guard let failure = PanelProbeFailure(error) else { throw error }
            if let notice = failure.notice {
                try Task.checkCancellation()
                shown.notice = notice
            }
            return (failure.observation, reached)
        }
    }

    private func watch(_ learning: inout PanelAddressLearning, at candidate: MacCandidate, identity: sec_identity_t,
                       prompt: LocalNetworkPrompt, learned: (MacAddresses) throws -> Void,
                       reachedMac: () -> Void) async throws -> PanelAttemptEnd {
        // The candidate the probe reached, with the same limit to become ready.
        let live = learning.endpoint
        let connection = try await MacDial.first([candidate], prompt: prompt,
                                                 make: { try MacConnection.live(live, at: $0, identity: identity) }) {
            connection, _ in connection
        }
        liveConnection = connection
        defer {
            connection.cancelLive()
            if liveConnection === connection { liveConnection = nil }
        }
        for try await message in connection.liveMessages() {
            try Task.checkCancellation()
            receivedReply()
            reachedMac()
            do {
                let event = try PanelEvent.decode(message)
                // This connection passed the key pin before its first frame, so the addresses it carries speak for
                // the Mac.
                learning.read(event, save: learned)
                reach?.endpoint = learning.endpoint
                shown.addressesNotice = learning.notice
                switch event {
                case let .heartbeat(fresh):
                    shown.notice = nil
                    if fresh { markFresh() } else { markStale() }
                case let .snapshot(snapshot):
                    shown.frame = snapshot
                    shown.notice = nil
                    shown.ageClock.frameRead()
                    markFresh()
                case .addresses, .unreadableAddresses, .ignored:
                    break
                }
            } catch {
                shown.ageClock.refused(error.notice, at: Date().timeIntervalSince1970)
                return .frameRefused
            }
        }
        return .streamClosed
    }

    /// Sends one of the panel's requests (PanelRequest) on the panel port with this device's identity, dialling the
    /// candidates the panel dials (MacDial.panel), each with its 5 s to become ready, then waits the request's own
    /// reply limit -> how it ended. A reply counts as the Mac reachable only while the run that sent it goes on.
    /// Throws only CancellationError, when the task that sent it is cancelled. `written` hears the request's bytes
    /// written so far and its whole size, as MacConnection.reply tells them.
    func send<Answer: Sendable>(_ request: PanelRequest<Answer>, written: (@Sendable (Int, Int) -> Void)? = nil)
        async throws(CancellationError) -> PanelResult<Answer> {
        guard let reach else { return .notSent(Self.notLooking) }
        let (endpoint, identity, prompt, run) = (reach.endpoint, reach.identity, reach.prompt, reach.run)
        return try await PanelSending.send(request, for: run, runs: { runs }, exchange: {
            try await MacDial.panel(endpoint, browse: { MacBrowser.browse(promptAnswered: { prompt.answered }) },
                                    prompt: prompt,
                                    make: { try MacConnection.panel(endpoint, at: $0, identity: identity) }) {
                connection, candidate in
                try await connection.reply(to: request.bytes(to: candidate, port: endpoint.port),
                                           within: request.replyLimit, written: written)
            }
        }, replied: { receivedReply() })
    }

    /// Where a terminal's socket opens: the candidate that answered its `POST /term` (an instance as the address it
    /// resolved to), on the panel port, since a terminal id opens only at the gateway that made it.
    struct TerminalPlace {
        let candidate: MacCandidate
        let port: UInt16
    }

    /// Opens a terminal on `pane` with `POST /term`, dialling as `send` does -> the terminal's id with where it
    /// answered, or why there is none. Throws only CancellationError, when the task that opened it is cancelled.
    func openTerminal(_ pane: PanelPane) async throws(CancellationError) -> (TerminalOpened, TerminalPlace?) {
        guard let reach else { return (.ended(.notOpened(Self.notLooking)), nil) }
        let (endpoint, identity, prompt, run) = (reach.endpoint, reach.identity, reach.prompt, reach.run)
        var answered: MacCandidate?
        do {
            let reply = try await MacDial.panel(endpoint, browse: { MacBrowser.browse(promptAnswered: { prompt.answered }) },
                                                prompt: prompt,
                                                make: { try MacConnection.panel(endpoint, at: $0, identity: identity) }) {
                connection, candidate in
                answered = candidate
                return try await connection.reply(to: TerminalOpening.request(pane, to: candidate, port: endpoint.port),
                                                  within: PanelReplyLimit.onTheLoop)
            }
            if runs.isCurrent(run) { receivedReply() }
            return (TerminalOpening.read(reply), answered.map { TerminalPlace(candidate: $0, port: endpoint.port) })
        } catch {
            if Task.isCancelled { throw CancellationError() }
            return (.ended(TerminalEnd(openingFailure: error)), nil)
        }
    }

    /// A ready connection to `place` for a terminal's socket, with the panel's identity and its limit to become ready;
    /// nil while the panel is not looking for the Mac.
    func terminalConnection(at place: TerminalPlace) async throws -> MacConnection? {
        guard let reach else { return nil }
        let (endpoint, identity) = (reach.endpoint, reach.identity)
        return try await MacDial.first([place.candidate], prompt: reach.prompt,
                                       make: { try MacConnection.panel(endpoint, at: $0, identity: identity) }) {
            connection, _ in connection
        }
    }

    private func receivedReply() {
        elapsedWithoutReply = .zero
        cannotReachMac = false
        startReachabilityTimer()
    }

    private func startReachabilityTimer() {
        reachabilityTimer?.cancel()
        reachabilityTimer = nil
        let now = clock.now
        waitingSince = now
        let remaining = .seconds(30) - elapsedWithoutReply
        guard remaining > .zero else {
            cannotReachMac = true
            return
        }
        let deadline = now + remaining
        reachabilityTimer = Task { [weak self, clock] in
            guard (try? await clock.sleep(until: deadline)) != nil, !Task.isCancelled else { return }
            self?.cannotReachMac = true
            self?.liveConnection?.cancelLive()
        }
    }

    /// The Mac says its frame is current. The ages run again only if the phone holds that frame: while a refusal
    /// stands, the one shown is older (PanelClock.heartbeat).
    private func markFresh() {
        shown.freshnessExpired = false
        shown.ageClock.heartbeat(fresh: true)
        startFreshnessTimer()
    }

    private func startFreshnessTimer() {
        freshnessTimer?.cancel()
        freshnessTimer = Task { [weak self] in
            guard (try? await Task.sleep(for: .seconds(10))) != nil, !Task.isCancelled else { return }
            self?.shown.freshnessExpired = true
            self?.shown.ageClock.markStale(at: Date().timeIntervalSince1970)
        }
    }

    private func markStale() {
        freshnessTimer?.cancel()
        freshnessTimer = nil
        shown.freshnessExpired = true
        shown.ageClock.markStale(at: Date().timeIntervalSince1970)
    }
}
