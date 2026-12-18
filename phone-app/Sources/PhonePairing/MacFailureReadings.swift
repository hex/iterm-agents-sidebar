// ABOUTME: What a failed connection to the Mac means for each exchange: how a panel look ends, what a probe observed,
// ABOUTME: what a pairing poll observed, and whether a pairing request goes again.

/// How a panel look ends when its probe or live stream threw an error, the panel task not cancelled, and the notice
/// the panel shows for it.
public struct PanelLookFailure: Equatable, Sendable {
    public let end: PanelAttemptEnd
    public let notice: String

    /// A reply that did not come in time is a timeout, a search that reached no candidate is "Mac not found", and
    /// anything else a network failure.
    public init(_ error: any Error) {
        if case MacConnectionError.timedOut = error {
            end = .timeout
        } else if error is MacDialError {
            end = .macNotFound
        } else {
            end = .networkFailure
        }
        // Only a candidate that passed the key pin speaks for the Mac (decision 16): a refusal at every address, or at
        // the one address a live stream dials, comes from no Mac the panel found.
        switch error {
        case MacDialError.everyAddressRefused, MacDialError.provenAddressRefused:
            notice = MacDialError.macNotFound.localizedDescription
        default:
            notice = error.localizedDescription
        }
    }

    public init(end: PanelAttemptEnd, notice: String) {
        self.end = end
        self.notice = notice
    }
}

/// What a probe that failed observed, and the notice it gives.
public struct PanelProbeFailure: Equatable, Sendable {
    public let observation: PanelObservation
    public let notice: String?

    /// `error`'s reading, or nil for an error that ends the look as it is (PanelLookFailure). A handshake the
    /// Mac closed before any reply is one of the closes PanelReadings counts; reply bytes the app could not read (a
    /// broken HTTP reply, one cut short or too large) still came from the Mac, which answered.
    public init?(_ error: any Error) {
        switch error {
        case MacConnectionError.closedBeforeReply:
            self.init(observation: .closedAfterHandshake, notice: nil)
        case let reply as HTTPReplyError:
            self.init(observation: .responseBytes, notice: reply.panelNotice)
        case MacConnectionError.interruptedReply, MacConnectionError.responseTooLarge:
            self.init(observation: .responseBytes, notice: error.localizedDescription)
        default:
            return nil
        }
    }

    public init(observation: PanelObservation, notice: String?) {
        self.observation = observation
        self.notice = notice
    }
}

extension PairingPollDeadline.Observation {
    /// What a poll that threw `error` observed, or nil for an error that ends the pairing as it is. A close before
    /// the reply, or a refusal, at every address the dial reached is the Mac's window closed; no reply in time, a
    /// network failure, a reply cut short and a Mac not found are no reply, and the request polls on.
    public init?(pollFailure error: any Error) {
        switch error {
        case is MacDialClosedBeforeReply, MacConnectionError.connectionRefused, MacConnectionError.closedBeforeReply:
            self = .closedBeforeReply
        case MacConnectionError.timedOut, MacConnectionError.network, MacConnectionError.interruptedReply:
            self = .noReply
        case let dial as MacDialError:
            self.init(dial)
        default:
            return nil
        }
    }
}

extension PairingExchange {
    /// Whether a pairing request that failed with `error` is sent once more: the same code, secret and certificate
    /// recover the Mac's offer when only its reply was lost, or when the search found no Mac this time. A refused key,
    /// a reply the app cannot read and a cancellation end the request.
    public static func sendsAgain(after error: any Error) -> Bool {
        switch error {
        case MacConnectionError.timedOut, MacConnectionError.connectionRefused, MacConnectionError.closedBeforeReply,
             MacConnectionError.network, MacConnectionError.interruptedReply:
            true
        case is MacDialError:
            true
        default:
            false
        }
    }
}
