// ABOUTME: The app's search for the Mac: its saved addresses, hostname and, in the panel's look, Bonjour instances
// ABOUTME: dialled together, the first with its key winning; 5 s each, 30 s for a local one until the prompt's answer.
import Foundation

/// A connection MacDial opens: `ready` returns once it is ready to carry a request (TCP, TLS and the key pin
/// done), throws MacDialRefused when the candidate refused the connection, MacDialPolicyRefused when iOS refused it by
/// Local Network policy, and any other error when it failed otherwise; `close` ends it. A cancellation of `ready`
/// that comes once it was ready leaves the connection usable: MacDial takes a dial ready as its limit runs out.
public protocol MacDialConnection: Sendable {
    func ready() async throws
    func close()
    /// Where the ready connection reached: its remote IPv4 address and port, nil when it has no IPv4 one. Read only
    /// for a Bonjour instance, whose host and port mDNS resolved.
    var resolved: ResolvedEndpoint? { get }
}

/// The IPv4 address and port a connection to a Bonjour instance resolved to.
public struct ResolvedEndpoint: Equatable, Sendable {
    public let address: DottedIPv4
    public let port: UInt16

    public init(address: DottedIPv4, port: UInt16) {
        self.address = address
        self.port = port
    }
}

/// The candidate refused the connection: nothing listens on the port there.
public struct MacDialRefused: Error, Equatable {
    public init() {}
}

/// iOS refused the dial by policy: Local Network access is off for the app. Only a local candidate gets it.
public struct MacDialPolicyRefused: Error, Equatable {
    public init() {}
}

/// The Mac closed a ready connection before it replied, as it ends the connections made at an address that goes. A
/// `use` that throws it at the proven address has the other addresses dialled, as a refusal there does.
public struct MacDialClosedBeforeReply: Error, Equatable {
    public init() {}
}

/// A search that reached no candidate. Only a candidate that passed the key pin speaks for the Mac (decision 16): a
/// refusal says the Mac closed the port only at the candidate proven in this exchange while no other answers with its
/// key, or at every candidate.
public enum MacDialError: Error, Equatable, LocalizedError {
    /// No candidate became ready with the Mac's key: each ran out of time, failed or answered with another key.
    case macNotFound
    /// Every candidate refused the connection.
    case everyAddressRefused
    /// The candidate that passed the key pin earlier in this exchange refused the connection, and no other candidate
    /// answered with the Mac's key.
    case provenAddressRefused
    /// No candidate became ready with the Mac's key, and iOS refused a local one by policy: Local Network access is
    /// off for the app (decision 18).
    case localNetworkDenied

    public var errorDescription: String? {
        switch self {
        case .macNotFound:
            "Mac not found: no address answered with this Mac's key. On a guest or IoT Wi-Fi, devices may not reach "
                + "each other. Join the Mac's network or use Tailscale."
        case .everyAddressRefused: "The Mac refused the connection at every address."
        case .provenAddressRefused: "The Mac refused the connection at the address it answered at before."
        case .localNetworkDenied:
            "Mac not found: Local Network access is off for Agents Sidebar. Turn it on in Settings, Privacy & Security, "
                + "Local Network."
        }
    }
}

public enum MacDial {
    /// How long a dial has to become ready (Settled questions, "The app's search": "Each dial has 5 s").
    public static let readyLimit = Duration.seconds(5)

    /// How long a local candidate's dial has while the Local Network prompt has not been answered: the first dial to
    /// a local address after install waits through `.waiting` for up to 30 s while the prompt is on screen.
    public static let localPromptLimit = Duration.seconds(30)

    /// The app's search: dials every candidate together, each with `limit` on `clock` to become ready, or
    /// localPromptLimit for a local one while `prompt` is unanswered. The first ready with the Mac's key wins; the
    /// others are cancelled and closed, and it carries `use`, whose own timeouts apply from then on; a failure there
    /// closes it and is thrown at once, since the Mac was reached.
    ///
    /// `proven` is the candidate that passed the key pin earlier in this pairing exchange, which the request is
    /// polled at: it is dialled alone first, and only once it ended are the others dialled together. Its listener can
    /// close for a network change while the Mac still holds the request, so a refusal there, or a `use` there that
    /// throws MacDialClosedBeforeReply, goes on to the others: the first ready one carries `use`, and with none ready
    /// the dial throws provenAddressRefused, or the MacDialClosedBeforeReply, whatever the others did. With none
    /// ready otherwise, it throws everyAddressRefused when every candidate refused, localNetworkDenied when iOS refused
    /// a local one by policy, and macNotFound.
    public static func first<Connection: MacDialConnection, Answer>(
        _ candidates: [MacCandidate], proven: MacCandidate? = nil, prompt: LocalNetworkPrompt,
        isolation: isolated (any Actor)? = #isolation,
        readyWithin limit: Duration = readyLimit, clock: any Clock<Duration> = ContinuousClock(),
        make: (MacCandidate) throws -> Connection, _ use: (Connection, MacCandidate) async throws -> Answer
    ) async throws -> Answer {
        try await dial(candidates, proven: proven, browsing: nil, prompt: prompt, isolation: isolation,
                       readyWithin: limit, clock: clock, make: make, use).answer
    }

    /// The panel's search: as `first` with no proven candidate, and the Mac's Bonjour instances besides. `browse`
    /// looks for them while the saved candidates are dialled, for `limit`, or localPromptLimit while `prompt` is
    /// unanswered and a saved candidate is on the local network (a tailnet-only look ends in `limit`), and each
    /// instance named for `endpoint`'s key is dialled as it is found (BonjourInstance): the bare
    /// hash whenever it comes, and at most 3 suffixed names, the lowest number first within one change of the names and
    /// in the order they came across changes; the browse stops once the bare hash and 3 suffixed names are dialled. A
    /// browse that iOS's Local Network policy refused is one more candidate refused by policy, whatever it found
    /// first, and one that fails otherwise or accepts no instance in its window one more failed candidate, so Mac not
    /// found comes only once it has ended. An instance that refuses
    /// the connection, or that is ready at no IPv4 address or at another port than the panel's, is a failed dial: only
    /// the key pin and the panel port say an instance is the Mac. `use` gets an instance that won as the local address
    /// it resolved to, which a request's Host line and the live stream can name. A pairing exchange never browses: its
    /// dials are the `first`s.
    public static func panel<Connection: MacDialConnection, Answer>(
        _ endpoint: PanelEndpoint, browse: @escaping MacBrowse, prompt: LocalNetworkPrompt,
        isolation: isolated (any Actor)? = #isolation,
        readyWithin limit: Duration = readyLimit, clock: any Clock<Duration> = ContinuousClock(),
        make: (MacCandidate) throws -> Connection, _ use: (Connection, MacCandidate) async throws -> Answer
    ) async throws -> Answer {
        try await dial(endpoint.addresses.candidates, proven: nil,
                       browsing: Browsing(browse: browse, key: endpoint.macKey, port: endpoint.port), prompt: prompt,
                       isolation: isolation, readyWithin: limit, clock: clock, make: make, use).answer
    }

    /// A Bonjour browse, the key whose instances a search dials, and the panel port they must resolve to.
    private struct Browsing {
        let browse: MacBrowse
        let key: MacKeyPin
        let port: UInt16
    }

    /// How many suffixed instances a search dials besides the bare hash.
    static let suffixedDialledAtMost = 3

    /// As `first` from `proven`, for polls that go on where the Mac answers: when a refusal or a close before the reply
    /// ended the dial at `proven` and another candidate answered, that one becomes `proven`, which the next poll dials
    /// first. A proven candidate that ran out of time or failed otherwise stays, wherever the poll was answered.
    public static func first<Connection: MacDialConnection, Answer>(
        _ candidates: [MacCandidate], moving proven: inout MacCandidate, prompt: LocalNetworkPrompt,
        isolation: isolated (any Actor)? = #isolation,
        readyWithin limit: Duration = readyLimit, clock: any Clock<Duration> = ContinuousClock(),
        make: (MacCandidate) throws -> Connection, _ use: (Connection, MacCandidate) async throws -> Answer
    ) async throws -> Answer {
        let dialled = try await dial(candidates, proven: proven, browsing: nil, prompt: prompt, isolation: isolation,
                                     readyWithin: limit, clock: clock, make: make, use)
        if dialled.provenEnded { proven = dialled.answeredAt }
        return dialled.answer
    }

    /// `first`'s dial, and `panel`'s with `browsing` -> the answer, the candidate that gave it, and whether the dial
    /// ended at `proven` before that.
    private static func dial<Connection: MacDialConnection, Answer>(
        _ candidates: [MacCandidate], proven: MacCandidate?, browsing: Browsing?, prompt: LocalNetworkPrompt,
        isolation: isolated (any Actor)?, readyWithin limit: Duration, clock: any Clock<Duration>,
        make: (MacCandidate) throws -> Connection, _ use: (Connection, MacCandidate) async throws -> Answer
    ) async throws -> (answer: Answer, answeredAt: MacCandidate, provenEnded: Bool) {
        precondition(!candidates.isEmpty, "MacAddresses always holds an address")
        var ends: [DialEnd] = []
        // What ended the dial at the proven candidate, thrown when no other answers with the Mac's key.
        var provenEnded: (any Error)?
        if let proven {
            let connection = try make(proven)
            let (winner, end) = try await search([(proven, connection)], browsing: nil, prompt: prompt,
                                                 isolation: isolation, limit: limit, clock: clock, make: make)
            if winner != nil {
                do {
                    return (try await use(connection, proven), proven, false)
                } catch {
                    connection.close()
                    guard error is MacDialClosedBeforeReply else { throw error }
                    provenEnded = error
                }
            } else {
                ends += end
                if end == [.refused] { provenEnded = MacDialError.provenAddressRefused }
            }
        }
        let others = candidates.filter { $0 != proven }
        if !others.isEmpty {
            var dials: [(MacCandidate, Connection)] = []
            do {
                for candidate in others { dials.append((candidate, try make(candidate))) }
            } catch {
                // Those made before it never dial, and end here.
                for (_, connection) in dials { connection.close() }
                throw error
            }
            let (winner, end) = try await search(dials, browsing: browsing, prompt: prompt, isolation: isolation,
                                                 limit: limit, clock: clock, make: make)
            if let (candidate, connection) = winner {
                do {
                    return (try await use(connection, candidate), candidate, provenEnded != nil)
                } catch {
                    connection.close()
                    throw error
                }
            }
            ends += end
        }
        if let provenEnded { throw provenEnded }
        if ends.allSatisfy({ $0 == .refused }) { throw MacDialError.everyAddressRefused }
        throw ends.contains(.policyRefused) ? MacDialError.localNetworkDenied : .macNotFound
    }

    /// How one candidate's dial ended short of a winner.
    private enum DialEnd: Equatable, Sendable {
        case ready, refused, policyRefused, failed
    }

    /// What a search hears from the tasks it runs.
    private enum SearchEvent: Sendable {
        /// The dial at this index ended so; a Bonjour instance that ended ready, at the address it resolved to, read
        /// once at its ready so the winner is handed on at the address its port was checked at.
        case dialEnded(Int, DialEnd, resolved: ResolvedEndpoint?)
        /// The browse sees these instance names.
        case found([String])
        /// iOS's Local Network policy refused the browse.
        case browseRefusedByPolicy
        /// The browse ended: it failed, finished, ran out of its window or was stopped.
        case browseEnded
    }

    /// Dials these together, and with `browsing` the Mac's Bonjour instances it finds, each made by `make` as it is
    /// found -> the first to become ready, if any, and how each ended, the browse as one more candidate refused by
    /// policy when iOS's Local Network policy refused it, and failed when it otherwise accepted no instance. Every
    /// connection but the winner is closed, those still dialling once their cancellation
    /// has ended; the winner stays open for `use`. A local dial that reaches ready or a policy refusal records the
    /// prompt answered, winner or not: one that became ready as another won was let through by iOS all the same.
    private static func search<Connection: MacDialConnection>(
        _ saved: [(MacCandidate, Connection)], browsing: Browsing?, prompt: LocalNetworkPrompt,
        isolation: isolated (any Actor)?, limit: Duration, clock: any Clock<Duration>,
        make: (MacCandidate) throws -> Connection
    ) async throws -> (winner: (MacCandidate, Connection)?, ends: [DialEnd]) {
        let promptAnswered = prompt.answered
        let (events, heard) = AsyncStream<SearchEvent>.makeStream()
        // Finishing it stops the browse once it has given every instance a search dials.
        let (stops, stop) = AsyncStream<Void>.makeStream()
        var dials = saved
        var ends = [DialEnd?](repeating: nil, count: dials.count)
        var winner: Int?
        var winnerResolved: ResolvedEndpoint?
        var madeFailed: (any Error)?
        var browseEnded = browsing == nil
        var browseRefusedByPolicy = false
        var instances: Set<BonjourInstance> = []
        var suffixed = 0
        await withTaskGroup(of: Void.self) { group in
            func start(_ index: Int) {
                let (candidate, connection) = dials[index]
                let within = candidate.onLocalNetwork && !promptAnswered ? localPromptLimit : limit
                let port = browsing?.port
                group.addTask {
                    let end: DialEnd
                    var resolved: ResolvedEndpoint?
                    do {
                        try await ready(connection, within: within, on: clock)
                        if candidate.onLocalNetwork { prompt.recordAnswer() }
                        if case .bonjour = candidate {
                            resolved = connection.resolved
                            end = resolved != nil && resolved?.port == port ? .ready : .failed
                        } else {
                            end = .ready
                        }
                    } catch is MacDialRefused {
                        if case .bonjour = candidate { end = .failed } else { end = .refused }
                    } catch is MacDialPolicyRefused {
                        if candidate.onLocalNetwork { prompt.recordAnswer() }
                        end = .policyRefused
                    } catch {
                        end = .failed
                    }
                    heard.yield(.dialEnded(index, end, resolved: resolved))
                }
            }
            for index in dials.indices { start(index) }
            if let browse = browsing?.browse {
                // The prompt's 30 s only while a local candidate also waits on it: a tailnet-only look ends in 5 s.
                let window = !promptAnswered && saved.contains(where: { $0.0.onLocalNetwork }) ? localPromptLimit : limit
                group.addTask {
                    await withTaskGroup(of: Void.self) { browsing in
                        browsing.addTask {
                            do {
                                for try await names in browse() { heard.yield(.found(names)) }
                            } catch is MacDialPolicyRefused {
                                heard.yield(.browseRefusedByPolicy)
                            } catch {
                                // A browse that failed otherwise is one failed candidate, as one that found nothing.
                            }
                        }
                        browsing.addTask { try? await clock.sleep(for: window) }
                        browsing.addTask { for await _ in stops {} }
                        await browsing.next()
                        browsing.cancelAll()
                    }
                    heard.yield(.browseEnded)
                }
            }
            search: for await event in events {
                switch event {
                case let .dialEnded(index, end, resolved):
                    ends[index] = end
                    if end == .ready {
                        winner = index
                        winnerResolved = resolved
                        break search
                    }
                case let .found(names):
                    guard let key = browsing?.key else { break }
                    for instance in BonjourInstance.ranked(names, for: key) where !instances.contains(instance) {
                        if instance.number != 1 {
                            guard suffixed < suffixedDialledAtMost else { continue }
                            suffixed += 1
                        }
                        instances.insert(instance)
                        let candidate = MacCandidate.bonjour(instance)
                        do {
                            dials.append((candidate, try make(candidate)))
                        } catch {
                            madeFailed = error
                            break search
                        }
                        ends.append(nil)
                        start(dials.count - 1)
                    }
                    if instances.count == suffixedDialledAtMost + 1 { stop.finish() }
                case .browseRefusedByPolicy:
                    browseRefusedByPolicy = true
                case .browseEnded:
                    browseEnded = true
                }
                if browseEnded && !ends.contains(nil) { break }
            }
            group.cancelAll()
        }
        heard.finish()
        stop.finish()
        for (index, (_, connection)) in dials.enumerated() where index != winner {
            connection.close()
        }
        if let madeFailed { throw madeFailed }
        // A cancelled search reads as the cancellation, never as a Mac not found.
        do {
            try Task.checkCancellation()
        } catch {
            if let winner { dials[winner].1.close() }
            throw error
        }
        if let winner {
            let (candidate, connection) = dials[winner]
            // A Bonjour instance wins only with the address it resolved to.
            guard let at = winnerResolved else { return ((candidate, connection), ends.compactMap { $0 }) }
            return ((.local(at.address), connection), ends.compactMap { $0 })
        }
        // A browse refused by policy is one candidate refused by policy, whatever it found first; one that otherwise
        // accepted no instance is one failed candidate more.
        let browseEnd: [DialEnd] = if browsing == nil {
            []
        } else if browseRefusedByPolicy {
            [.policyRefused]
        } else {
            instances.isEmpty ? [.failed] : []
        }
        return (nil, ends.compactMap { $0 } + browseEnd)
    }

    private struct NotReadyInTime: Error {}

    /// How one side of a dial's race ended: the connection's wait to become ready, or its limit.
    private enum Race {
        case ready
        case notReady(any Error)
        case limitReached
        case limitCancelled
    }

    /// Waits for `connection` to become ready within `limit`. When the limit runs out or the dial is cancelled
    /// first, the connection's wait is cancelled and what it then says still counts: ready, refused or refused by
    /// policy as it gave up is that outcome, never a limit that ran out.
    private static func ready<Connection: MacDialConnection>(
        _ connection: Connection, within limit: Duration, on clock: any Clock<Duration>
    ) async throws {
        let (first, second) = await withTaskGroup(of: Race.self) { group in
            group.addTask {
                do {
                    try await connection.ready()
                    return .ready
                } catch {
                    return .notReady(error)
                }
            }
            group.addTask {
                do {
                    try await clock.sleep(for: limit)
                    return .limitReached
                } catch {
                    return .limitCancelled
                }
            }
            let first = await group.next()!
            group.cancelAll()
            return (first, await group.next()!)
        }
        switch first {
        case .ready: return
        case let .notReady(error): throw error
        case .limitReached, .limitCancelled:
            switch second {
            case .ready: return
            case let .notReady(error) where error is MacDialRefused || error is MacDialPolicyRefused: throw error
            default: break
            }
            if case .limitCancelled = first { throw CancellationError() }
            throw NotReadyInTime()
        }
    }
}

/// Whether the owner has answered iOS's Local Network prompt, which the first dial to a local candidate after install
/// raises: until then a local dial waits through `.waiting` for up to 30 s (Settled questions, "The app's search").
/// A local dial that reaches ready, or that iOS refuses by policy, records the answer, once.
public final class LocalNetworkPrompt: @unchecked Sendable {
    private let lock = NSLock()
    private var isAnswered: Bool
    private let onAnswered: @Sendable () -> Void

    /// `onAnswered` runs once, when a dial first records the answer, so the app can keep it across launches.
    public init(answered: Bool, onAnswered: @escaping @Sendable () -> Void = {}) {
        isAnswered = answered
        self.onAnswered = onAnswered
    }

    public var answered: Bool { lock.withLock { isAnswered } }

    func recordAnswer() {
        let first = lock.withLock {
            defer { isAnswered = true }
            return !isAnswered
        }
        if first { onAnswered() }
    }
}
