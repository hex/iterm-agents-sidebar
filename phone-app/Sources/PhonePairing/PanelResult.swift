// ABOUTME: How a panel request ended: the Mac's answer, each refusal the Mac or its gateway gives, a reply the app cannot
// ABOUTME: read, a request that never left the phone, a retained shot, and a request that got no conclusive answer.
import Foundation

/// How a panel request ended.
public enum PanelResult<Answer: Sendable>: Sendable {
    case answered(Answer)
    /// The gateway refused the upload but kept the shot because its path may have landed.
    /// Only PanelRequest.shot can return this case, when a 503 or 504 names the kept shot.
    case retained(ShotName, GatewayFailure)
    case refused(PanelRefusal)
    /// The Mac replied with something the app cannot read; what it did is unknown.
    case unexpected(PanelAnswerProblem)
    /// The request never reached the Mac's panel, so nothing happened. The phone could not prepare a shot,
    /// no candidate answered with the Mac's key, or the gateway found its panel not running.
    /// A failed search uses the panel's own notice.
    case notSent(String)
    /// The request may have reached the Mac's panel, but no reply came that says what happened, so it may have
    /// happened: the reply did not come in time, the connection closed or failed, the reply could not be read, or the
    /// Mac's gateway says its panel stopped answering or did not answer in time.
    case noAnswer(String)

    /// How a request that threw `error` ended, the request not cancelled.
    public init(failure error: any Error) {
        switch error {
        case is MacDialError:
            self = .notSent(PanelLookFailure(error).notice)
        case let reply as HTTPReplyError:
            self = .noAnswer(reply.panelNotice)
        default:
            self = .noAnswer(error.localizedDescription)
        }
    }
}

extension PanelResult: Equatable where Answer: Equatable {}

extension PanelResult where Answer == PanelDone {
    /// Only a draft held the answer back, so the owner can deal with it in this card's terminal.
    public func draftTerminal(_ pane: PanelPane?) -> PanelPane? {
        guard case .refused(.draft) = self else { return nil }
        return pane
    }
}

/// A gateway reply that cannot carry a successful answer.
public enum GatewayFailure: Sendable, Equatable {
    case refused(PanelRefusal)
    case notSent(String)
    case noAnswer(String)

    public func result<Value>() -> PanelResult<Value> {
        switch self {
        case let .refused(reason): .refused(reason)
        case let .notSent(words): .notSent(words)
        case let .noAnswer(words): .noAnswer(words)
        }
    }

    /// How a request ended that the Mac's gateway answered for its panel, which did not answer it (phone_ports.py's
    /// _forward and _unforwarded), nil for any other refusal.
    static func panelUnanswered(status: Int, reason: String) -> Self? {
        switch (status, reason) {
        case (503, "the panel is not running"): .notSent("The Mac's panel is not running.")
        case (503, "the panel stopped answering"): .noAnswer("The Mac's panel stopped answering before it replied.")
        case (504, "the panel did not answer"): .noAnswer("The Mac's panel did not answer in time.")
        default: nil
        }
    }
}

/// A refusal the Mac or its gateway gave, with the reason the panel shows where it has one.
public enum PanelRefusal: Equatable, Sendable {
    /// 409, and a photo's 404, 415, 422 and 507: the Mac would not do it, and says why, as the page shows it
    /// ("not sent: …").
    case declined(String)
    /// 409 with code draft. Claude Code is waiting for the owner to deal with unsent text.
    case draft(String)
    /// 400: the Mac cannot do it as asked, or cannot do it at all, and says why.
    case invalid(String)
    /// 500: the Mac could not save the settings, and says why.
    case failed(String)
    /// This device is not paired with the Mac.
    case notPaired
    /// Pairing is managed on the Mac.
    case managedOnMac
    /// Phone access changed while the request waited: a phone was forgotten, or access was suspended or turned off.
    case accessChanged
    /// This device has as many requests in flight as the gateway lets one device have.
    case tooManyRequests
    case expectedJSON
    /// Phone access is suspended on the Mac.
    case suspended
    case notFound
    case bodyTooLarge
    case malformedContentLength

    init?(status: Int, reason: String) {
        switch (status, reason) {
        case (403, "not paired"): self = .notPaired
        case (403, "pairing is managed on the Mac"): self = .managedOnMac
        case (503, "phone access changed"): self = .accessChanged
        case (503, "too many requests from this phone"): self = .tooManyRequests
        case (415, "expected application/json"): self = .expectedJSON
        case (503, "phone access is suspended"): self = .suspended
        case (404, "not found"): self = .notFound
        case (413, "body too large"): self = .bodyTooLarge
        case (400, "malformed content length"): self = .malformedContentLength
        default:
            switch status {
            case 404, 409, 415, 422, 507: self = .declined(reason)
            case 400: self = .invalid(reason)
            case 500: self = .failed(reason)
            default: return nil
            }
        }
    }
}

/// A reply from the Mac that the app cannot read.
public enum PanelAnswerProblem: Error, Equatable, Sendable {
    case unexpectedContentType(String?)
    case notAJSONObject(status: Int, bodyLength: Int)
    case unexpectedFields([String])
    case unknownRefusal(status: Int, error: String)
}
