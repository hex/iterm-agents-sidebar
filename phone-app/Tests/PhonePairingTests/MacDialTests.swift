// ABOUTME: Checks the app's search for the Mac: every candidate dialled together, the first with the Mac's key winning,
// ABOUTME: the 5 s and first-local 30 s limits, the proven address dialled first in a pairing, and what a failed search says.
import Foundation
import Testing
@testable import PhonePairing

private struct DialFailed: Error, Equatable { let at: String }
private struct AnotherKey: Error, Equatable { let at: String }
private struct Refused: Error, Equatable { let at: String }
/// A stand-in or a sleep that waited 2 s for a cancellation that never came: a dial that does not end on its clock
/// fails within seconds instead of hanging the suite.
private struct OutlivedTheTest: Error {}

/// The stand-ins of one dial whose outcome comes at once, and whether each has come: a clock's sleep that runs out
/// at once waits for them, so a refusal or a failure is never read as a limit running out first.
private final class Board: @unchecked Sendable {
    private let lock = NSLock()
    private var waiting = 0
    var settled: Bool { lock.withLock { waiting == 0 } }
    func made() { lock.withLock { waiting += 1 } }
    func came() { lock.withLock { waiting -= 1 } }
}

/// A stand-in connection: ready at once, failing before it is ready, refused, refused by iOS's Local Network policy,
/// answering with another key, never ready until it is cancelled, ready or refused only as its dial is cancelled, or
/// ready and then closed by the Mac before its reply.
private final class Standin: MacDialConnection, @unchecked Sendable {
    enum Behaviour {
        case ready, fails, refused, policyRefused, anotherKey, neverReady, readyAsCancelled, refusedAsCancelled
        case policyRefusedAsCancelled, closesBeforeReply
        /// Ready once the gate opens.
        case readyAfter(Gate)
    }
    let host: String
    let behaviour: Behaviour
    /// Where it reports it reached once ready, as a Bonjour instance resolves; nil from the second read on when
    /// `resolvedOnce`, as a path that changes may report.
    private let resolvedAt: ResolvedEndpoint?
    private let resolvedOnce: Bool
    private var resolvedReads = 0
    var resolved: ResolvedEndpoint? {
        lock.withLock {
            resolvedReads += 1
            return resolvedOnce && resolvedReads > 1 ? nil : resolvedAt
        }
    }
    private let lock = NSLock()
    private var closedCount = 0
    private var sawCancellation = false
    private var startedWaiting = false
    var closed: Int { lock.withLock { closedCount } }
    /// Whether its wait to become ready has begun.
    var waiting: Bool { lock.withLock { startedWaiting } }
    /// Whether its wait to become ready ended in a cancellation.
    var cancelled: Bool { lock.withLock { sawCancellation } }

    private let board: Board?
    /// A gate this stand-in opens once its outcome has come.
    private let opens: Gate?

    init(_ candidate: MacCandidate, _ behaviour: Behaviour, on board: Board? = nil, opens: Gate? = nil,
         resolved: ResolvedEndpoint? = nil, resolvedOnce: Bool = false) {
        host = candidate.host
        self.behaviour = behaviour
        resolvedAt = resolved
        self.resolvedOnce = resolvedOnce
        switch behaviour {
        case .neverReady, .readyAsCancelled, .refusedAsCancelled, .policyRefusedAsCancelled, .readyAfter: self.board = nil
        default: self.board = board
        }
        self.opens = opens
        self.board?.made()
    }

    func ready() async throws {
        defer {
            board?.came()
            opens?.open()
        }
        lock.withLock { startedWaiting = true }
        switch behaviour {
        case .ready, .closesBeforeReply: return
        case let .readyAfter(gate): try await gate.passed()
        case .fails: throw DialFailed(at: host)
        case .refused: throw MacDialRefused()
        case .policyRefused: throw MacDialPolicyRefused()
        case .anotherKey: throw AnotherKey(at: host)
        case .neverReady:
            do {
                try await Task.sleep(for: .seconds(2))
            } catch {
                lock.withLock { sawCancellation = true }
                throw error
            }
            throw OutlivedTheTest()
        case .readyAsCancelled:
            // Ready at the moment its dial gives up on it: the handshake ended as the cancellation came.
            do {
                try await Task.sleep(for: .seconds(2))
            } catch {
                lock.withLock { sawCancellation = true }
                return
            }
            throw OutlivedTheTest()
        case .refusedAsCancelled:
            // Refused at the moment its dial gives up on it: the Mac's refusal came as the cancellation did.
            do {
                try await Task.sleep(for: .seconds(2))
            } catch {
                lock.withLock { sawCancellation = true }
                throw MacDialRefused()
            }
            throw OutlivedTheTest()
        case .policyRefusedAsCancelled:
            // Refused by iOS's Local Network policy at the moment its dial gives up on it.
            do {
                try await Task.sleep(for: .seconds(2))
            } catch {
                lock.withLock { sawCancellation = true }
                throw MacDialPolicyRefused()
            }
            throw OutlivedTheTest()
        }
    }

    func close() { lock.withLock { closedCount += 1 } }
}

/// A clock that records how long each sleep was asked to last; a sleep of a duration in `firing` ends as soon as every
/// stand-in on `board` has its outcome, and the rest wait to be cancelled.
private final class InstantClock: Clock, @unchecked Sendable {
    struct Instant: InstantProtocol {
        let offset: Duration
        func advanced(by duration: Duration) -> Instant { Instant(offset: offset + duration) }
        func duration(to other: Instant) -> Duration { other.offset - offset }
        static func < (left: Instant, right: Instant) -> Bool { left.offset < right.offset }
    }

    private let firing: Set<Duration>
    private let board: Board?
    private let lock = NSLock()
    private var asked: [Duration] = []
    /// The durations asked for, shortest first: dials made together ask in no set order.
    var requested: [Duration] { lock.withLock { asked.sorted() } }
    var now: Instant { Instant(offset: .zero) }
    var minimumResolution: Duration { .zero }

    init(firing: Set<Duration> = [], after board: Board? = nil) {
        self.firing = firing
        self.board = board
    }

    func sleep(until deadline: Instant, tolerance: Duration?) async throws {
        lock.withLock { asked.append(deadline.offset) }
        if firing.contains(deadline.offset) {
            while board?.settled == false { try await Task.sleep(for: .milliseconds(1)) }
            return
        }
        try await Task.sleep(for: .seconds(2))
        throw OutlivedTheTest()
    }
}

private let tailnetAddress = MacCandidate.tailnet(DottedIPv4(dotted: "100.64.0.1")!)
private let localAddress = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
private let hostnameCandidate = MacCandidate.hostname(LocalHostname("example.local")!)
/// A prompt answered before these dials, so every dial has 5 s.
private func answered() -> LocalNetworkPrompt { LocalNetworkPrompt(answered: true) }

private func candidates(_ link: String) throws -> [MacCandidate] {
    try PairingLink.parse(link).get().addresses.candidates
}

/// One dial of the QR's three candidates with these behaviours, `proven` first when there is one, the prompt answered
/// and every 5 s limit running out at once: the candidates dialled in order, and the one answering or the error thrown.
private func dial(tailnet tailnetBehaviour: Standin.Behaviour, local localBehaviour: Standin.Behaviour,
                  hostname hostnameBehaviour: Standin.Behaviour = .fails, proven: MacCandidate? = nil) async throws
    -> (dialled: [String], outcome: Result<String, any Error>) {
    let behaviours = [tailnetAddress: tailnetBehaviour, localAddress: localBehaviour, hostnameCandidate: hostnameBehaviour]
    var dialled: [String] = []
    let board = Board()
    do {
        let answer = try await MacDial.first(try candidates(goodLink), proven: proven, prompt: answered(),
                                             clock: InstantClock(firing: [.seconds(5)], after: board), make: { candidate in
            dialled.append(candidate.host)
            return Standin(candidate, behaviours[candidate]!, on: board)
        }) { connection, _ in
            if case .closesBeforeReply = connection.behaviour { throw MacDialClosedBeforeReply() }
            return connection.host
        }
        return (dialled, .success(answer))
    } catch {
        return (dialled, .failure(error))
    }
}

/// One poll's dial of the QR's three candidates from `proven`, which the dial may move: the candidates dialled in
/// order, the one answering or the error thrown, and the proven candidate after it.
private func poll(tailnet tailnetBehaviour: Standin.Behaviour, local localBehaviour: Standin.Behaviour,
                  hostname hostnameBehaviour: Standin.Behaviour = .fails, proven start: MacCandidate) async throws
    -> (dialled: [String], outcome: Result<String, any Error>, proven: String) {
    let behaviours = [tailnetAddress: tailnetBehaviour, localAddress: localBehaviour, hostnameCandidate: hostnameBehaviour]
    var proven = start
    var dialled: [String] = []
    let board = Board()
    do {
        let answer = try await MacDial.first(try candidates(goodLink), moving: &proven, prompt: answered(),
                                             clock: InstantClock(firing: [.seconds(5)], after: board), make: { candidate in
            dialled.append(candidate.host)
            return Standin(candidate, behaviours[candidate]!, on: board)
        }) { connection, _ in
            if case .closesBeforeReply = connection.behaviour { throw MacDialClosedBeforeReply() }
            return connection.host
        }
        return (dialled, .success(answer), proven.host)
    } catch {
        return (dialled, .failure(error), proven.host)
    }
}

private func dialError(_ outcome: Result<String, any Error>) -> MacDialError? {
    if case let .failure(error) = outcome { return error as? MacDialError }
    return nil
}

/// A poll's deadline 60 s ahead of `now`, for what a dial that reaches no address decides.
private func pollDeadline(at now: ContinuousClock.Instant) -> PairingPollDeadline {
    PairingPollDeadline(phoneDeadline: now + .seconds(60), offerReceivedAt: now - .seconds(55))
}

@Test func theCandidatesAreTheSavedAddressesAndTheHostname() throws {
    #expect(try candidates(goodLink) == [tailnetAddress, localAddress, hostnameCandidate])
    #expect(try candidates(without(.tailnet)) == [localAddress, hostnameCandidate])
    #expect(try candidates(without(.local, .hostname)) == [tailnetAddress])
    #expect([tailnetAddress, localAddress, hostnameCandidate].map(\.onLocalNetwork) == [false, true, true])
}

@Test func theFirstCandidateWithTheMacsKeyWinsAndTheOthersAreCancelledAndClosed() async throws {
    var made: [Standin] = []
    let behaviours = [tailnetAddress: Standin.Behaviour.neverReady, localAddress: .ready, hostnameCandidate: .neverReady]
    let answer = try await MacDial.first(try candidates(goodLink), prompt: answered(), clock: InstantClock(),
                                         make: { candidate in
        let connection = Standin(candidate, behaviours[candidate]!)
        made.append(connection)
        return connection
    }) { connection, candidate in
        "answered at \(connection.host) for \(candidate.host), \(made.map(\.closed)) closed"
    }
    // The losers were closed before the winner carried its request.
    #expect(answer == "answered at 192.0.2.40 for 192.0.2.40, [1, 0, 1] closed")
    #expect(made.map(\.host) == ["100.64.0.1", "192.0.2.40", "example.local"])
    #expect(made.map(\.cancelled) == [true, false, true])
    #expect(made.map(\.closed) == [1, 0, 1])
}

@Test func aCandidateWithAnotherKeyIsSkippedWhileAnotherAnswersWithTheMacsKey() async throws {
    var made: [Standin] = []
    let behaviours = [tailnetAddress: Standin.Behaviour.anotherKey, localAddress: .neverReady, hostnameCandidate: .ready]
    let answer = try await MacDial.first(try candidates(goodLink), prompt: answered(), clock: InstantClock(),
                                         make: { candidate in
        let connection = Standin(candidate, behaviours[candidate]!)
        made.append(connection)
        return connection
    }) { connection, _ in connection.host }
    #expect(answer == "example.local")
    #expect(made.map(\.closed) == [1, 1, 0])
}

@Test func untilThePromptIsAnsweredALocalCandidateHasThirtySecondsAndTheTailnetFive() async throws {
    let prompt = LocalNetworkPrompt(answered: false)
    let clock = InstantClock(firing: [.seconds(5), .seconds(30)])
    var made: [Standin] = []
    await #expect(throws: MacDialError.macNotFound) {
        try await MacDial.first(try candidates(goodLink), prompt: prompt, clock: clock, make: { candidate in
            let connection = Standin(candidate, .neverReady)
            made.append(connection)
            return connection
        }) { _, _ in "never used" }
    }
    #expect(MacDial.localPromptLimit == .seconds(30))
    #expect(clock.requested == [.seconds(5), .seconds(30), .seconds(30)])
    #expect(made.map(\.closed) == [1, 1, 1])
    // Running out of time is no answer to the prompt.
    #expect(prompt.answered == false)
}

@Test func onceAnsweredEveryCandidateHasExactlyFiveSeconds() async throws {
    let clock = InstantClock(firing: [.seconds(5)])
    var made: [Standin] = []
    await #expect(throws: MacDialError.macNotFound) {
        try await MacDial.first(try candidates(goodLink), prompt: answered(), clock: clock, make: { candidate in
            let connection = Standin(candidate, .neverReady)
            made.append(connection)
            return connection
        }) { _, _ in "never used" }
    }
    #expect(MacDial.readyLimit == .seconds(5))
    #expect(clock.requested == [.seconds(5), .seconds(5), .seconds(5)])
    #expect(made.map(\.host) == ["100.64.0.1", "192.0.2.40", "example.local"])
    #expect(made.map(\.closed) == [1, 1, 1])
}

/// A dial of these behaviours with the prompt unanswered -> the prompt after it, and how often it reported the answer.
private func promptAfter(tailnet: Standin.Behaviour, local: Standin.Behaviour, hostname: Standin.Behaviour) async throws
    -> (answered: Bool, reported: Int, outcome: Result<String, any Error>) {
    let reports = Reports()
    let prompt = LocalNetworkPrompt(answered: false) { reports.add() }
    let behaviours = [tailnetAddress: tailnet, localAddress: local, hostnameCandidate: hostname]
    let outcome: Result<String, any Error>
    let board = Board()
    do {
        outcome = .success(try await MacDial.first(try candidates(goodLink), prompt: prompt,
                                                   clock: InstantClock(firing: [.seconds(5), .seconds(30)], after: board),
                                                   make: { Standin($0, behaviours[$0]!, on: board) }) {
            connection, _ in connection.host
        })
    } catch {
        outcome = .failure(error)
    }
    return (prompt.answered, reports.count, outcome)
}

private final class Reports: @unchecked Sendable {
    private let lock = NSLock()
    private var reported = 0
    var count: Int { lock.withLock { reported } }
    func add() { lock.withLock { reported += 1 } }
}

@Test func aLocalDialThatIsReadyOrRefusedByPolicyRecordsThePromptAnsweredOnce() async throws {
    let ready = try await promptAfter(tailnet: .fails, local: .ready, hostname: .fails)
    #expect((ready.answered, ready.reported) == (true, 1))
    let byHostname = try await promptAfter(tailnet: .fails, local: .fails, hostname: .ready)
    #expect((byHostname.answered, byHostname.reported) == (true, 1))
    let denied = try await promptAfter(tailnet: .fails, local: .policyRefused, hostname: .policyRefused)
    #expect((denied.answered, denied.reported) == (true, 1))
    #expect(dialError(denied.outcome) == .localNetworkDenied)
    // The tailnet is not the local network, and a local dial that failed otherwise answers nothing.
    let tailnetOnly = try await promptAfter(tailnet: .ready, local: .fails, hostname: .anotherKey)
    #expect(try tailnetOnly.outcome.get() == "100.64.0.1")
    #expect((tailnetOnly.answered, tailnetOnly.reported) == (false, 0))
    let refused = try await promptAfter(tailnet: .fails, local: .refused, hostname: .neverReady)
    #expect((refused.answered, refused.reported) == (false, 0))
}

@Test func aSearchWhereEveryCandidateFailedIsMacNotFoundWithTheGuestWiFiHint() async throws {
    let (dialled, outcome) = try await dial(tailnet: .fails, local: .anotherKey, hostname: .neverReady)
    #expect(dialled == ["100.64.0.1", "192.0.2.40", "example.local"])
    #expect(dialError(outcome) == .macNotFound)
    #expect(MacDialError.macNotFound.errorDescription == "Mac not found: no address answered with this Mac's key. "
        + "On a guest or IoT Wi-Fi, devices may not reach each other. Join the Mac's network or use Tailscale.")
    #expect(PanelAttemptEnd.macNotFound.nextStep == .retry(after: .seconds(5)))
}

@Test func aSearchWithALocalCandidateRefusedByPolicyPointsToSettings() async throws {
    let (_, outcome) = try await dial(tailnet: .neverReady, local: .policyRefused, hostname: .fails)
    #expect(dialError(outcome) == .localNetworkDenied)
    #expect(MacDialError.localNetworkDenied.errorDescription == "Mac not found: Local Network access is off for "
        + "Agents Sidebar. Turn it on in Settings, Privacy & Security, Local Network.")
    let now = ContinuousClock().now
    #expect(pollDeadline(at: now).decide(after: .init(.localNetworkDenied), at: now) == .pollAgain(at: now + .seconds(1)))
}

@Test func withNoAddressProvenOnlyEveryCandidateRefusingReadsAsTheWindowClosed() async throws {
    #expect(dialError(try await dial(tailnet: .refused, local: .refused, hostname: .refused).outcome) == .everyAddressRefused)
    #expect(dialError(try await dial(tailnet: .refused, local: .refused, hostname: .fails).outcome) == .macNotFound)
    #expect(dialError(try await dial(tailnet: .refused, local: .anotherKey, hostname: .refused).outcome) == .macNotFound)
    #expect(dialError(try await dial(tailnet: .neverReady, local: .refused, hostname: .refused).outcome) == .macNotFound)
    let now = ContinuousClock().now
    #expect(pollDeadline(at: now).decide(after: .init(.everyAddressRefused), at: now) == .openPanel)
}

@Test func aSingleAddressThatRefusesReadsAsTheWindowClosed() async throws {
    let only = try candidates(without(.local, .hostname))
    await #expect(throws: MacDialError.everyAddressRefused) {
        try await MacDial.first(only, prompt: answered(), clock: InstantClock(), make: { Standin($0, .refused) }) {
            _, _ in "never used"
        }
    }
}

@Test func onTheContinuousClockADialRunsOutOfTimeAsMacNotFound() async throws {
    await #expect(throws: MacDialError.macNotFound) {
        try await MacDial.first(try candidates(goodLink), prompt: answered(), readyWithin: .milliseconds(50),
                                make: { Standin($0, .neverReady) }) { _, _ in "never used" }
    }
}

@Test func theProvenCandidateIsDialledAloneFirstAndTheOthersTogetherOnlyOnceItEnded() async throws {
    let (dialled, outcome) = try await dial(tailnet: .ready, local: .ready, proven: localAddress)
    #expect(dialled == ["192.0.2.40"])
    #expect(try outcome.get() == "192.0.2.40")
    let (after, elsewhere) = try await dial(tailnet: .ready, local: .neverReady, proven: localAddress)
    #expect(after == ["192.0.2.40", "100.64.0.1", "example.local"])
    #expect(try elsewhere.get() == "100.64.0.1")
}

@Test func aPostPinnedAtTheLocalAddressThenRefusedThereGoesOnAtTheTailnetWhereTheMacAnswers() async throws {
    let (_, post) = try await dial(tailnet: .fails, local: .ready)
    #expect(try post.get() == "192.0.2.40")
    let (dialled, poll) = try await dial(tailnet: .ready, local: .refused, proven: localAddress)
    #expect(dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
    #expect(try poll.get() == "100.64.0.1")
}

@Test func aProvenAddressThatRefusesWithNoOtherAddressAnsweringWithTheKeyReadsAsTheWindowClosed() async throws {
    for other in [Standin.Behaviour.refused, .neverReady, .fails, .anotherKey] {
        let (dialled, poll) = try await dial(tailnet: other, local: .refused, hostname: other, proven: localAddress)
        #expect(dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
        #expect(dialError(poll) == .provenAddressRefused)
    }
    let now = ContinuousClock().now
    #expect(pollDeadline(at: now).decide(after: .init(.provenAddressRefused), at: now) == .openPanel)
}

@Test func aPollTheMacClosesAtTheProvenAddressGoesOnAtAnotherAddressWhereTheMacAnswers() async throws {
    let (dialled, poll) = try await dial(tailnet: .ready, local: .closesBeforeReply, proven: localAddress)
    #expect(dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
    #expect(try poll.get() == "100.64.0.1")
}

@Test func aPollTheMacClosesAtTheProvenAddressWithNoOtherAddressAnsweringWithTheKeyReadsAsClosed() async throws {
    for other in [Standin.Behaviour.refused, .neverReady, .fails, .anotherKey] {
        let (dialled, poll) = try await dial(tailnet: other, local: .closesBeforeReply, hostname: other,
                                             proven: localAddress)
        #expect(dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
        guard case let .failure(error) = poll else { Issue.record("answered: \(poll)"); continue }
        #expect(error as? MacDialClosedBeforeReply == MacDialClosedBeforeReply())
    }
}

@Test func onlyThePollTheMacClosesAtTheProvenAddressIsTriedElsewhere() async throws {
    // Refused at the proven address, then closed at the tailnet once ready: the close there ends the dial.
    let (dialled, poll) = try await dial(tailnet: .closesBeforeReply, local: .refused, proven: localAddress)
    #expect(dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
    guard case let .failure(error) = poll else { Issue.record("answered: \(poll)"); return }
    #expect(error as? MacDialClosedBeforeReply == MacDialClosedBeforeReply())
}

@Test func aPollRefusedOrClosedAtTheProvenAddressAndAnsweredAtAnotherMovesTheProvenAddressThere() async throws {
    for ended in [Standin.Behaviour.refused, .closesBeforeReply] {
        let polled = try await poll(tailnet: .neverReady, local: ended, hostname: .ready, proven: localAddress)
        #expect(polled.dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
        #expect(try polled.outcome.get() == "example.local")
        #expect(polled.proven == "example.local")
    }
}

@Test func aProvenAddressThatRunsOutOfTimeOrFailsStaysProvenWhereverThePollIsAnswered() async throws {
    for other in [Standin.Behaviour.neverReady, .fails, .anotherKey] {
        let polled = try await poll(tailnet: .ready, local: other, proven: localAddress)
        #expect(polled.dialled == ["192.0.2.40", "100.64.0.1", "example.local"])
        #expect(try polled.outcome.get() == "100.64.0.1")
        #expect(polled.proven == "192.0.2.40")
    }
    let answeredThere = try await poll(tailnet: .ready, local: .ready, proven: localAddress)
    #expect(answeredThere.dialled == ["192.0.2.40"])
    #expect(answeredThere.proven == "192.0.2.40")
}

@Test func aPostPinnedAtTheTailnetThenATailnetTimeoutAndLocalRefusalsIsMacNotFoundAndThePollGoesOn() async throws {
    let (_, post) = try await dial(tailnet: .ready, local: .neverReady)
    #expect(try post.get() == "100.64.0.1")
    let (dialled, poll) = try await dial(tailnet: .neverReady, local: .refused, hostname: .refused,
                                         proven: tailnetAddress)
    #expect(dialled == ["100.64.0.1", "192.0.2.40", "example.local"])
    #expect(dialError(poll) == .macNotFound)
    let now = ContinuousClock().now
    #expect(pollDeadline(at: now).decide(after: .init(.macNotFound), at: now) == .pollAgain(at: now + .seconds(1)))
}

@Test func aFailureOnceReadyEndsTheDialThereAndClosesTheConnection() async throws {
    var made: [Standin] = []
    await #expect(throws: Refused(at: "100.64.0.1")) {
        try await MacDial.first(try candidates(without(.local, .hostname)), prompt: answered(), clock: InstantClock(),
                                make: { candidate in
            let connection = Standin(candidate, .ready)
            made.append(connection)
            return connection
        }) { connection, _ -> String in throw Refused(at: connection.host) }
    }
    #expect(made.map(\.host) == ["100.64.0.1"])
    #expect(made.map(\.closed) == [1])
}

@Test func aCancelledDialThrowsTheCancellationAndNotMacNotFound() async throws {
    let link = try candidates(goodLink)
    let dial = Task {
        try await MacDial.first(link, prompt: answered(), clock: InstantClock(), make: { Standin($0, .neverReady) }) {
            _, _ in "never used"
        }
    }
    dial.cancel()
    await #expect(throws: CancellationError.self) { try await dial.value }
}

@Test func aLocalDialReadyAsTheTailnetWinsStillRecordsThePromptAnswered() async throws {
    let reports = Reports()
    let prompt = LocalNetworkPrompt(answered: false) { reports.add() }
    let behaviours = [tailnetAddress: Standin.Behaviour.ready, localAddress: .readyAsCancelled,
                      hostnameCandidate: .neverReady]
    var made: [Standin] = []
    let answer = try await MacDial.first(try candidates(goodLink), prompt: prompt, clock: InstantClock(),
                                         make: { candidate in
        let connection = Standin(candidate, behaviours[candidate]!)
        made.append(connection)
        return connection
    }) { connection, _ in connection.host }
    #expect(answer == "100.64.0.1")
    // The local dial reached ready while the tailnet won: iOS let it through, so the prompt was answered.
    #expect(made.map(\.cancelled) == [false, true, true])
    #expect((prompt.answered, reports.count) == (true, 1))
    #expect(made.map(\.closed) == [0, 1, 1])
}

private struct MakeFailed: Error, Equatable {}

@Test func aConnectionThatCannotBeMadeClosesTheOnesMadeBeforeItAndIsThrownAsItIs() async throws {
    var made: [Standin] = []
    await #expect(throws: MakeFailed()) {
        try await MacDial.first(try candidates(goodLink), prompt: answered(), clock: InstantClock(), make: { candidate in
            guard candidate != hostnameCandidate else { throw MakeFailed() }
            let connection = Standin(candidate, .neverReady)
            made.append(connection)
            return connection
        }) { _, _ in "never used" }
    }
    #expect(made.map(\.host) == ["100.64.0.1", "192.0.2.40"])
    #expect(made.map(\.closed) == [1, 1])
}

@Test func aSearchCancelledAsItsWinnerBecameReadyClosesTheWinnerToo() async throws {
    let made = Made()
    let link = try candidates(without(.local, .hostname))
    let dial = Task {
        try await MacDial.first(link, prompt: answered(), clock: InstantClock(), make: { candidate in
            let connection = Standin(candidate, .readyAsCancelled)
            made.add(connection)
            return connection
        }) { _, _ in "never used" }
    }
    while made.all.first?.waiting != true { await Task.yield() }
    dial.cancel()
    await #expect(throws: CancellationError.self) { try await dial.value }
    #expect(made.all.map(\.cancelled) == [true])
    #expect(made.all.map(\.closed) == [1])
}

/// The stand-ins a dial running in another task made.
private final class Made: @unchecked Sendable {
    private let lock = NSLock()
    private var made: [Standin] = []
    var all: [Standin] { lock.withLock { made } }
    func add(_ standin: Standin) { lock.withLock { made.append(standin) } }
}

/// One candidate whose 5 s limit runs out at once while its dial is still waiting, so the limit always comes first.
private func limitFirst(_ behaviour: Standin.Behaviour) async -> (outcome: Result<String, any Error>, made: [Standin]) {
    var made: [Standin] = []
    do {
        let answer = try await MacDial.first(try candidates(without(.local, .hostname)), prompt: answered(),
                                             clock: InstantClock(firing: [.seconds(5)]), make: { candidate in
            let connection = Standin(candidate, behaviour)
            made.append(connection)
            return connection
        }) { connection, _ in connection.host }
        return (.success(answer), made)
    } catch {
        return (.failure(error), made)
    }
}

@Test func aDialReadyAsItsLimitRunsOutIsReadyAndCarriesTheRequest() async throws {
    let (outcome, made) = await limitFirst(.readyAsCancelled)
    #expect(try outcome.get() == "100.64.0.1")
    #expect(made.map(\.cancelled) == [true])
    #expect(made.map(\.closed) == [0])
}

@Test func aDialRefusedAsItsLimitRunsOutIsARefusal() async throws {
    let (outcome, made) = await limitFirst(.refusedAsCancelled)
    #expect(dialError(outcome) == .everyAddressRefused)
    #expect(made.map(\.cancelled) == [true])
    #expect(made.map(\.closed) == [1])
}

@Test func aRequestThatFailsAtTheProvenAddressClosesItsConnectionAndIsThrownAsItIs() async throws {
    var made: [Standin] = []
    await #expect(throws: DialFailed(at: "100.64.0.1")) {
        try await MacDial.first(try candidates(goodLink), proven: tailnetAddress, prompt: answered(),
                                clock: InstantClock(), make: { candidate in
            let connection = Standin(candidate, .ready)
            made.append(connection)
            return connection
        }) { (connection: Standin, _) -> String in throw DialFailed(at: connection.host) }
    }
    // The Mac was reached there, so nothing else is dialled.
    #expect(made.map(\.host) == ["100.64.0.1"])
    #expect(made.map(\.closed) == [1])
}

@Test func aLocalDialRefusedByPolicyAsItsPromptLimitRunsOutReadsTheDenialAndAnswersThePrompt() async throws {
    let prompt = LocalNetworkPrompt(answered: false)
    var made: [Standin] = []
    await #expect(throws: MacDialError.localNetworkDenied) {
        try await MacDial.first(try candidates(without(.tailnet)), prompt: prompt,
                                clock: InstantClock(firing: [.seconds(30)]), make: { candidate in
            let connection = Standin(candidate, .policyRefusedAsCancelled)
            made.append(connection)
            return connection
        }) { connection, _ in connection.host }
    }
    #expect(made.map(\.cancelled) == [true, true])
    #expect(prompt.answered == true)
}

@Test func aPolicyRefusalAtTheTailnetAddressAnswersNoLocalNetworkPrompt() async throws {
    let prompt = LocalNetworkPrompt(answered: false)
    await #expect(throws: MacDialError.localNetworkDenied) {
        try await MacDial.first(try candidates(without(.local, .hostname)), prompt: prompt, clock: InstantClock(),
                                make: { Standin($0, .policyRefused) }) { connection, _ in connection.host }
    }
    // Only a dial to the Mac's network address or hostname meets the prompt.
    #expect(prompt.answered == false)
}

/// Opens once; a wait on it ends when it has opened, or fails the test 2 s on.
private final class Gate: @unchecked Sendable {
    private let lock = NSLock()
    private var isOpen = false
    var opened: Bool { lock.withLock { isOpen } }
    func open() { lock.withLock { isOpen = true } }
    func passed() async throws {
        for _ in 0..<2000 where !opened { try await Task.sleep(for: .milliseconds(1)) }
        if !opened { throw OutlivedTheTest() }
    }
}

/// A browse stand-in: each batch of instance names in turn, then the end it is given, and whether its stream was
/// ended by its consumer.
private final class Browse: @unchecked Sendable {
    enum End { case staysOpen, finishes, fails, refusedByPolicy }
    private let lock = NSLock()
    private var startedCount = 0
    private var stoppedCount = 0
    var started: Int { lock.withLock { startedCount } }
    var stopped: Int { lock.withLock { stoppedCount } }
    let batches: [[String]]
    let end: End

    init(_ batches: [[String]], then end: End) {
        self.batches = batches
        self.end = end
    }

    var browse: MacBrowse {
        { [self] in
            lock.withLock { startedCount += 1 }
            return AsyncThrowingStream { stream in
                stream.onTermination = { [self] ending in
                    if case .cancelled = ending { lock.withLock { stoppedCount += 1 } }
                }
                for batch in batches { stream.yield(batch) }
                switch end {
                case .staysOpen: break
                case .finishes: stream.finish()
                case .fails: stream.finish(throwing: DialFailed(at: "the browse"))
                case .refusedByPolicy: stream.finish(throwing: MacDialPolicyRefused())
                }
            }
        }
    }
}

/// A clock whose sleeps of a duration in `gated` end once the gate opens, and the rest wait to be cancelled.
private final class GatedClock: Clock, @unchecked Sendable {
    typealias Instant = InstantClock.Instant
    private let gated: Set<Duration>
    let gate = Gate()
    private let lock = NSLock()
    private var asked: [Duration] = []
    var requested: [Duration] { lock.withLock { asked.sorted() } }
    var now: Instant { Instant(offset: .zero) }
    var minimumResolution: Duration { .zero }

    init(gated: Set<Duration>) { self.gated = gated }

    func sleep(until deadline: Instant, tolerance: Duration?) async throws {
        lock.withLock { asked.append(deadline.offset) }
        if gated.contains(deadline.offset) {
            try await gate.passed()
            return
        }
        try await Task.sleep(for: .seconds(2))
        throw OutlivedTheTest()
    }
}

private func panelEndpoint() throws -> PanelEndpoint { try PairingLink.parse(goodLink).get().panelEndpoint }

private func instance(_ name: String) throws -> MacCandidate {
    .bonjour(try #require(BonjourInstance(name: name, for: try panelEndpoint().macKey)))
}

@Test func onlyTheSavedHashAloneOrWithASuffixFromTwoIsTheMacsInstance() throws {
    let key = try panelEndpoint().macKey
    let hash = key.instanceName
    #expect(hash.count == 43)
    for name in [hash, "\(hash) (2)", "\(hash) (10)"] {
        #expect(BonjourInstance(name: name, for: key)?.name == name)
    }
    #expect([hash, "\(hash) (2)", "\(hash) (10)"].map { BonjourInstance(name: $0, for: key)?.number } == [1, 2, 10])
    let another = String(repeating: "A", count: 43)
    #expect(another != hash)
    for name in ["\(hash) (22", "\(hash) 22)", another, "\(another) (2)"] {
        #expect(BonjourInstance(name: name, for: key) == nil, "accepted \(name)")
    }
    for name in ["\(hash)(2)", "\(hash) (1)", "\(hash) (0)", "x\(hash)", "\(hash) (2) (3)", "\(hash) (02)", "\(hash) (-2)",
                 "\(hash) (2", "\(hash) ()", String(hash.dropLast()), "\(hash) (99999999999999999999)", ""] {
        #expect(BonjourInstance(name: name, for: key) == nil, "accepted \(name)")
    }
}

@Test func ofSixMatchingInstancesExactlyFourAreDialledTheBareHashFirstThenByNumber() async throws {
    let endpoint = try panelEndpoint()
    let hash = endpoint.macKey.instanceName
    let browse = Browse([["\(hash) (5)", "another Mac", "\(hash) (3)", "\(hash) (10)", hash, "\(hash) (2)", "\(hash) (7)",
                          "\(hash) (3)"]], then: .finishes)
    var made: [String] = []
    await #expect(throws: MacDialError.macNotFound) {
        try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: InstantClock(),
                                make: { candidate in
            made.append(candidate.host)
            return Standin(candidate, .fails)
        }) { _, _ in "never used" }
    }
    #expect(made == ["100.64.0.1", "192.0.2.40", "example.local", hash, "\(hash) (2)", "\(hash) (3)", "\(hash) (5)"])
    #expect(try instance(hash).onLocalNetwork)
}

@Test func aBonjourInstanceAnswersWithTheMacsKeyWhileEverySavedAddressFails() async throws {
    let endpoint = try panelEndpoint()
    let renamed = "\(endpoint.macKey.instanceName) (2)"
    let browse = Browse([[renamed]], then: .staysOpen)
    let behaviours = [tailnetAddress: Standin.Behaviour.refused, localAddress: .anotherKey, hostnameCandidate: .fails,
                      try instance(renamed): .ready]
    let resolved = ResolvedEndpoint(address: DottedIPv4(dotted: "192.0.2.41")!, port: endpoint.port)
    var made: [Standin] = []
    let answer = try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: InstantClock(),
                                         make: { candidate in
        let connection = Standin(candidate, behaviours[candidate]!, resolved: resolved)
        made.append(connection)
        return connection
    }) { connection, candidate in "\(connection.host) as \(candidate)" }
    // The request goes to the address the instance resolved to, which a Host line and the live stream can name.
    #expect(answer == "\(renamed) as \(MacCandidate.local(resolved.address))")
    #expect(made.map(\.closed) == [1, 1, 1, 0])
    // The winner ended the browse.
    #expect((browse.started, browse.stopped) == (1, 1))
}

@Test func aBonjourWinnerReachesUseAtTheAddressItResolvedToWhenItWasReadyThoughALaterReadGivesNone() async throws {
    let endpoint = try panelEndpoint()
    let renamed = "\(endpoint.macKey.instanceName) (2)"
    let browse = Browse([[renamed]], then: .staysOpen)
    let resolved = ResolvedEndpoint(address: DottedIPv4(dotted: "192.0.2.41")!, port: endpoint.port)
    let answer = try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: InstantClock(),
                                         make: { candidate in
        if case .bonjour = candidate { return Standin(candidate, .ready, resolved: resolved, resolvedOnce: true) }
        return Standin(candidate, .fails)
    }) { connection, candidate in "\(connection.host) as \(candidate)" }
    #expect(answer == "\(renamed) as \(MacCandidate.local(resolved.address))")
}

@Test func aBonjourInstanceThatBecomesReadyRecordsTheLocalNetworkPromptAnswered() async throws {
    let endpoint = try panelEndpoint()
    let renamed = "\(endpoint.macKey.instanceName) (2)"
    let browse = Browse([[renamed]], then: .staysOpen)
    let resolved = ResolvedEndpoint(address: DottedIPv4(dotted: "192.0.2.41")!, port: endpoint.port)
    let prompt = LocalNetworkPrompt(answered: false)
    // Every saved candidate fails without a policy refusal, so only the instance can record the answer.
    let answer = try await MacDial.panel(endpoint, browse: browse.browse, prompt: prompt, clock: InstantClock(),
                                         make: { candidate in
        if case .bonjour = candidate { return Standin(candidate, .ready, resolved: resolved) }
        return Standin(candidate, .fails)
    }) { connection, _ in connection.host }
    #expect((answer, prompt.answered) == (renamed, true))
}

@Test func aBonjourInstanceWithAnotherKeyIsSkippedWhileASavedAddressAnswersWithTheMacsKey() async throws {
    let endpoint = try panelEndpoint()
    let hash = endpoint.macKey.instanceName
    let browse = Browse([[hash]], then: .staysOpen)
    let bonjourEnded = Gate()
    var made: [Standin] = []
    let answer = try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: InstantClock(),
                                         make: { candidate in
        let connection = switch candidate {
        case .bonjour: Standin(candidate, .anotherKey, opens: bonjourEnded)
        case localAddress: Standin(candidate, .readyAfter(bonjourEnded))
        default: Standin(candidate, .neverReady)
        }
        made.append(connection)
        return connection
    }) { connection, _ in connection.host }
    #expect(answer == "192.0.2.40")
    #expect(made.map(\.host) == ["100.64.0.1", "192.0.2.40", "example.local", hash])
    #expect(made.map(\.closed) == [1, 0, 1, 1])
}

/// The saved addresses all refusing at once, and a browse that ends as it is told, the prompt answered or not ->
/// whether the dial had ended before the browse's window ran out, its outcome, and the sleeps asked for.
private func refusedEverywhere(browsing browse: Browse, answered: Bool = true) async throws
    -> (endedBeforeTheWindow: Bool, outcome: Result<String, any Error>, requested: [Duration]) {
    let endpoint = try panelEndpoint()
    let window: Duration = answered ? .seconds(5) : .seconds(30)
    let clock = GatedClock(gated: [window])
    let board = Board()
    let prompt = LocalNetworkPrompt(answered: answered)
    let ended = Gate()
    let dial = Task {
        defer { ended.open() }
        return try await MacDial.panel(endpoint, browse: browse.browse, prompt: prompt, clock: clock,
                                       make: { Standin($0, .refused, on: board) }) { _, _ in "never used" }
    }
    for _ in 0..<2000 where !board.settled || clock.requested.count < 4 { try await Task.sleep(for: .milliseconds(1)) }
    #expect(board.settled && clock.requested.count == 4, "the dials and the browse's window did not all start")
    // Every saved address has refused: the dial waits on the browse's window alone.
    try await Task.sleep(for: .milliseconds(50))
    let endedBefore = ended.opened
    clock.gate.open()
    let outcome = await dial.result
    return (endedBefore, outcome.mapError { $0 }, clock.requested)
}

@Test func aBrowseThatFindsNothingIsOneMoreFailedCandidateAndMacNotFoundComesOnlyAfterItsWindow() async throws {
    let endpoint = try panelEndpoint()
    for batches in [[], [["another Mac", "\(endpoint.macKey.instanceName)(2)"]]] {
        let browse = Browse(batches, then: .staysOpen)
        let (endedBefore, outcome, requested) = try await refusedEverywhere(browsing: browse)
        #expect(endedBefore == false)
        #expect(dialError(outcome) == .macNotFound)
        // Three dials of 5 s and the browse's window of 5 s; the window's end stopped the browse.
        #expect(requested == [.seconds(5), .seconds(5), .seconds(5), .seconds(5)])
        #expect(browse.stopped == 1)
    }
    // While a local dial waits on the unanswered Local Network prompt, the browse looks for its 30 s too.
    let unanswered = try await refusedEverywhere(browsing: Browse([], then: .staysOpen), answered: false)
    #expect(dialError(unanswered.outcome) == .macNotFound)
    #expect(unanswered.requested == [.seconds(5), .seconds(30), .seconds(30), .seconds(30)])
}

@Test func aTailnetOnlyLookWithThePromptUnansweredBrowsesFor5Seconds() async throws {
    // No local candidate waits on the Local Network prompt, so the browse has the 5 s of any dial, as a look had
    // before Bonjour.
    let endpoint = try PairingLink.parse(without(.local, .hostname)).get().panelEndpoint
    let clock = GatedClock(gated: [.seconds(5)])
    let board = Board()
    let browse = Browse([], then: .staysOpen)
    let dial = Task {
        try await MacDial.panel(endpoint, browse: browse.browse, prompt: LocalNetworkPrompt(answered: false),
                                clock: clock, make: { Standin($0, .refused, on: board) }) { _, _ in "never used" }
    }
    for _ in 0..<2000 where !board.settled || clock.requested.count < 2 { try await Task.sleep(for: .milliseconds(1)) }
    clock.gate.open()
    #expect(dialError(await dial.result.mapError { $0 }) == .macNotFound)
    #expect(clock.requested == [.seconds(5), .seconds(5)])
    #expect(browse.stopped == 1)
}

@Test func aBrowseThatFailsIsOneMoreFailedCandidate() async throws {
    let browse = Browse([], then: .fails)
    let endpoint = try panelEndpoint()
    let board = Board()
    await #expect(throws: MacDialError.macNotFound) {
        try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: GatedClock(gated: []),
                                make: { Standin($0, .refused, on: board) }) { _, _ in "never used" }
    }
}

@Test func aNameTheBrowseSendsAgainInALaterBatchIsDialledOnce() async throws {
    let endpoint = try panelEndpoint()
    let renamed = "\(endpoint.macKey.instanceName) (2)"
    // NWBrowser gives every name it sees at each change, so a name it gave before comes again.
    let browse = Browse([[renamed], [renamed, "another Mac"], [renamed]], then: .staysOpen)
    let clock = GatedClock(gated: [.seconds(5)])
    let made = Made()
    let dial = Task {
        try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: clock,
                                make: { candidate in
            let connection = Standin(candidate, .fails)
            made.add(connection)
            return connection
        }) { _, _ in "never used" }
    }
    for _ in 0..<2000 where clock.requested.isEmpty { try await Task.sleep(for: .milliseconds(1)) }
    try await Task.sleep(for: .milliseconds(50))
    clock.gate.open()
    #expect(dialError(await dial.result.mapError { $0 }) == .macNotFound)
    #expect(made.all.map(\.host) == ["100.64.0.1", "192.0.2.40", "example.local", renamed])
}

@Test func theBareHashIsDialledWhenALaterBatchBringsItAfterThreeSuffixedNamesAndThenTheBrowseStops() async throws {
    let endpoint = try panelEndpoint()
    let hash = endpoint.macKey.instanceName
    let suffixed = ["\(hash) (5)", "\(hash) (3)", "\(hash) (2)", "\(hash) (7)"]
    // Each batch is every name the browse sees by then: four suffixed names, then (4) too, then the bare hash.
    let browse = Browse([suffixed, suffixed + ["\(hash) (4)"], suffixed + ["\(hash) (4)", hash]], then: .staysOpen)
    let clock = GatedClock(gated: [.seconds(5)])
    let ended = Gate()
    let made = Made()
    let dial = Task {
        defer { ended.open() }
        return try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: clock,
                                       make: { candidate in
            let connection = Standin(candidate, .fails)
            made.add(connection)
            return connection
        }) { _, _ in "never used" }
    }
    // With the bare hash and three suffixed names dialled, the browse stops before its window.
    for _ in 0..<2000 where !ended.opened { try await Task.sleep(for: .milliseconds(1)) }
    let endedBeforeTheWindow = ended.opened
    clock.gate.open()
    let outcome = await dial.result
    #expect(endedBeforeTheWindow)
    #expect(dialError(outcome.mapError { $0 }) == .macNotFound)
    // The best three suffixed names of the first batch, none from the second, and the bare hash from the third.
    #expect(made.all.map(\.host) == ["100.64.0.1", "192.0.2.40", "example.local", "\(hash) (2)", "\(hash) (3)", "\(hash) (5)", hash])
    #expect(browse.stopped == 1)
}

@Test func aBonjourInstanceReadyAtAnotherPortOrWithNoIPv4AddressLosesWhileASavedAddressWins() async throws {
    let endpoint = try panelEndpoint()
    let hash = endpoint.macKey.instanceName
    for resolved in [ResolvedEndpoint(address: DottedIPv4(dotted: "192.0.2.41")!, port: endpoint.port &+ 1), nil] {
        let browse = Browse([[hash]], then: .staysOpen)
        let bonjourEnded = Gate()
        var made: [Standin] = []
        let answer = try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: InstantClock(),
                                             make: { candidate in
            let connection = switch candidate {
            case .bonjour: Standin(candidate, .ready, opens: bonjourEnded, resolved: resolved)
            case localAddress: Standin(candidate, .readyAfter(bonjourEnded))
            default: Standin(candidate, .neverReady)
            }
            made.append(connection)
            return connection
        }) { connection, candidate in "\(connection.host) as \(candidate)" }
        #expect(answer == "192.0.2.40 as \(localAddress)", "resolved to \(String(describing: resolved))")
        // The instance was closed like any dial that lost.
        #expect(made.map(\.host) == ["100.64.0.1", "192.0.2.40", "example.local", hash])
        #expect(made.map(\.closed) == [1, 0, 1, 1])
    }
}

@Test func aBrowseRefusedByPolicyAfterItFoundAnInstanceStillReadsAsLocalNetworkDeniedOnceEveryCandidateFailed()
    async throws {
    let endpoint = try panelEndpoint()
    let browse = Browse([[endpoint.macKey.instanceName]], then: .refusedByPolicy)
    await #expect(throws: MacDialError.localNetworkDenied) {
        try await MacDial.panel(endpoint, browse: browse.browse, prompt: answered(), clock: GatedClock(gated: []),
                                make: { Standin($0, .fails) }) { _, _ in "never used" }
    }
}

@Test func aBrowseRefusedByLocalNetworkPolicyReadsAsLocalNetworkDeniedOnceEveryCandidateFailed() async throws {
    let endpoint = try panelEndpoint()
    await #expect(throws: MacDialError.localNetworkDenied) {
        try await MacDial.panel(endpoint, browse: Browse([], then: .refusedByPolicy).browse, prompt: answered(),
                                clock: GatedClock(gated: []), make: { Standin($0, .fails) }) { _, _ in "never used" }
    }
}
