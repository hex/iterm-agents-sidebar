// ABOUTME: Bounds the last pairing poll and decides what to do with its result.
public struct PairingPollDeadline: Sendable {
    public static let pairingWindow = Duration.seconds(120)
    private static let macPollWait = Duration.seconds(25)
    // After Allow, with the first address dialled dead, the next poll's reply comes back after: the allowed reply's
    // transit to the phone, the 1 s an allowed reply waits, 5 s for the dead dial (MacDial.readyLimit), the next
    // address's connection, and that poll's transit both ways. These 7 s cover it only while the transits and the
    // connection take under 1 s together. A slower exchange can read deadlinePassed, and no pairing is lost there: the
    // phone gives up only on an allowed or pending reply that reaches it 7 s past the Mac's deadline, which the Mac
    // sent after that deadline unless its transit took over 7 s; past its deadline the Mac answers allowed only while
    // the write is under way, and that write lands as failed (phone_pairing.py, the landing's _writable check), so
    // neither side keeps a pairing the other dropped. A paired reply opens the panel at any time.
    private static let transportAllowance = Duration.seconds(7)

    public enum Observation: Equatable, Sendable {
        case reply(PollAnswer)
        case closedBeforeReply
        case noReply

        /// What a poll that reached no address observed: the pairing port refused at the proven address while no
        /// other address answered with the Mac's key, or at every address, is the Mac's window closed; anything else is
        /// "Mac not found", and the request polls on until its deadline.
        public init(_ dial: MacDialError) {
            switch dial {
            case .everyAddressRefused, .provenAddressRefused: self = .closedBeforeReply
            case .macNotFound, .localNetworkDenied: self = .noReply
            }
        }
    }

    public enum Decision: Equatable, Sendable {
        case pollAgain(at: ContinuousClock.Instant)
        case openPanel
        case deadlinePassed
        case ended(PairingRequestState)
        case refused(PollRefusal)
        case unexpected(PairingAnswerProblem)
    }

    private let phoneDeadline: ContinuousClock.Instant
    private let pendingDeadline: ContinuousClock.Instant

    // The Mac answers each poll within 25 seconds of receiving it. Allow seven seconds for transport.
    public let replyTimeout = Self.macPollWait + Self.transportAllowance

    public init(phoneDeadline: ContinuousClock.Instant, offerReceivedAt: ContinuousClock.Instant) {
        self.phoneDeadline = phoneDeadline
        let submittedAt = phoneDeadline - Self.pairingWindow
        // The Mac starts its pairing clock between submission and offer receipt.
        let maximumStartGap = min(Self.pairingWindow, max(.zero, submittedAt.duration(to: offerReceivedAt)))
        pendingDeadline = phoneDeadline + maximumStartGap + Self.transportAllowance
    }

    public func decide(after observation: Observation, at now: ContinuousClock.Instant) -> Decision {
        switch observation {
        case .closedBeforeReply, .reply(.state(.paired)):
            return .openPanel
        case .noReply:
            return now < phoneDeadline ? .pollAgain(at: min(phoneDeadline, now + .seconds(1))) : .openPanel
        case .reply(.state(.pending)):
            return now < pendingDeadline ? .pollAgain(at: now) : .deadlinePassed
        case .reply(.state(.allowed)):
            return now < pendingDeadline ? .pollAgain(at: min(now + .seconds(1), pendingDeadline)) : .deadlinePassed
        case let .reply(.state(state)):
            return .ended(state)
        case .reply(.refused(.notThisRequest)) where now >= phoneDeadline:
            return .openPanel
        case let .reply(.refused(refusal)):
            return .refused(refusal)
        case let .reply(.unexpected(problem)):
            return .unexpected(problem)
        }
    }
}
