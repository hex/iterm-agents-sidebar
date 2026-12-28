// ABOUTME: Why a phone's terminal ended or never opened, read from a refusal or a failure, in the words its view shows
// ABOUTME: (the spec's list beside decision 6).
import Foundation

/// A refusal of a terminal, by the gateway's status and words (the authorization matrix's /term rows), or one the
/// panel's requests share.
public enum TerminalRefusal: Equatable, Sendable {
    /// 404 `no such pane`: the last frame relayed to this phone lists no such pane.
    case noSuchPane
    /// 409 `this phone already has four terminals`: all four are open.
    case fourTerminals
    /// 503 `tmux not found`.
    case tmuxNotFound
    /// The socket's 404 `no such terminal`: the id was never made, already used, not opened within 30 s, or
    /// given up for a later one while this phone held four.
    case noSuchTerminal
    /// The socket's 409 `this terminal is already open`.
    case alreadyOpen
    /// The socket's 503 `the terminal could not start`: the Mac's tmux attach did not start.
    case couldNotStart
    case panel(PanelRefusal)

    init?(status: Int, reason: String) {
        switch (status, reason) {
        case (404, "no such pane"): self = .noSuchPane
        case (409, "this phone already has four terminals"): self = .fourTerminals
        case (503, "tmux not found"): self = .tmuxNotFound
        case (404, "no such terminal"): self = .noSuchTerminal
        case (409, "this terminal is already open"): self = .alreadyOpen
        case (503, "the terminal could not start"): self = .couldNotStart
        default:
            guard let refusal = PanelRefusal(status: status, reason: reason) else { return nil }
            self = .panel(refusal)
        }
    }

    var words: String {
        switch self {
        case .noSuchPane:
            "The Mac no longer lists this pane: its session left tmux or closed, or the Mac has not sent this phone "
                + "the panel since its ports opened."
        case .fourTerminals:
            "This phone already has four terminals open on the Mac. One whose phone stopped answering ends within 35 s."
        case .tmuxNotFound:
            "The Mac found no tmux in /opt/homebrew/bin, /usr/local/bin, /opt/local/bin or /usr/bin."
        case .noSuchTerminal:
            "The terminal ended on the Mac before it opened: one not opened within 30 s ends."
        case .alreadyOpen:
            "This terminal is already open on another connection."
        case .couldNotStart:
            "The Mac could not start tmux for this terminal."
        case let .panel(refusal):
            "The Mac refused to open a terminal: \(refusal.terminalWords)"
        }
    }
}

/// Why the terminal is not open, each with the line its view shows; every one offers Open again.
public enum TerminalEnd: Equatable, Sendable {
    case refused(TerminalRefusal)
    /// The open never reached the Mac: no candidate answered with its key, or the panel is not looking.
    case notOpened(String)
    /// The open may have reached the Mac, and no answer came that the app can read.
    case unanswered(String)
    /// The socket's upgrade got an answer that is neither a refusal the app reads nor a 101 matching its key.
    case unreadableUpgrade(String)
    /// The connection ended under an open terminal with no close.
    case dropped
    /// Close 1000 `exited`: the pane closed, or its tmux server is gone.
    case exited
    /// Close 1000 `another pane picked`: the Mac, another device or this phone's own keys went to another pane, where
    /// the next key would have gone.
    case anotherPanePicked
    /// Close 1001 `no answer`: the Mac heard nothing from this phone for a whole ping period.
    case unheard
    /// Close 1008 `message refused`.
    case messageRefused
    /// Close 1008 `not a resize`.
    case notAResize
    /// Close 1008 `size out of range`.
    case sizeRefused
    /// Close 1008 `phone access changed`.
    case accessChanged
    /// Any other close, by its code and reason.
    case closed(Int, String)
    /// The Mac sent what the socket never carries, named; the phone closed it with 1002.
    case unreadableMessage(String)
    /// The phone closed the terminal when the app locked or went to the background.
    case leftForeground

    /// How an open or a socket that threw `error` ended, as a panel request that threw it does: not sent, or no answer.
    public init(openingFailure error: any Error) {
        switch PanelResult<TerminalID>(failure: error) {
        case let .notSent(notice): self = .notOpened(notice)
        case let .noAnswer(notice): self = .unanswered(notice)
        case .answered, .retained, .refused, .unexpected:
            preconditionFailure("PanelResult(failure:) gave a result that is no failure for \(error)")
        }
    }

    /// The end a close from the Mac gives, by its code and reason (the authorization matrix's socket row).
    init(close code: Int, reason: String) {
        switch (code, reason) {
        case (1000, "exited"): self = .exited
        case (1000, "another pane picked"): self = .anotherPanePicked
        case (1001, "no answer"): self = .unheard
        case (1008, "message refused"): self = .messageRefused
        case (1008, "not a resize"): self = .notAResize
        case (1008, "size out of range"): self = .sizeRefused
        case (1008, "phone access changed"): self = .accessChanged
        default: self = .closed(code, reason)
        }
    }

    /// A refusal's end, from its status and the JSON fields of its body.
    init(refusal status: Int, fields: [String: Any]) {
        guard let reason = fields["error"] as? String else {
            self = .unanswered("the Mac's answer, HTTP \(status), carries no error.")
            return
        }
        guard let refusal = TerminalRefusal(status: status, reason: reason) else {
            self = .unanswered("the Mac answered HTTP \(status), \(echoed(reason)).")
            return
        }
        self = .refused(refusal)
    }

    public var words: String {
        switch self {
        case let .refused(refusal):
            refusal.words
        case let .notOpened(notice):
            "The terminal did not open: \(notice)"
        case let .unanswered(why):
            "No answer from the Mac about the terminal: \(sentence(why)) A terminal it made and this phone never opened "
                + "ends within 30 s."
        case let .unreadableUpgrade(why):
            "The Mac's answer to the terminal could not be read: \(sentence(why))"
        case .dropped:
            "The connection to the Mac ended without a close: phone access may be off, or the network dropped."
        case .exited:
            "The terminal ended: its pane closed, or its tmux server is gone."
        case .anotherPanePicked:
            "The terminal closed because another pane was picked. Your keys would have gone to that pane."
        case .unheard:
            "The Mac heard nothing from this phone for a whole 15 s and closed the terminal."
        case .messageRefused:
            "The Mac refused a message from this phone and closed the terminal."
        case .notAResize:
            "The Mac took a text message from this phone for something other than a resize and closed the terminal."
        case .sizeRefused:
            "The Mac refused this phone's size and closed the terminal."
        case .accessChanged:
            "Phone access changed on the Mac (this phone forgotten, or access suspended or turned off), and the "
                + "terminal closed."
        case let .closed(code, reason):
            reason.isEmpty ? "The Mac closed the terminal (code \(code))." : "The Mac closed the terminal (code \(code), \(reason))."
        case let .unreadableMessage(which):
            "The Mac sent a message this app cannot read (\(which)), and the terminal closed."
        case .leftForeground:
            "The terminal closed when the app left the foreground."
        }
    }
}

extension PanelRefusal {
    /// What the Mac said, as the end of a sentence about a terminal.
    var terminalWords: String {
        switch self {
        case let .declined(reason), let .draft(reason), let .invalid(reason), let .failed(reason): sentence(reason)
        case .notPaired: "this device is not paired with the Mac."
        case .managedOnMac: "pairing is managed on the Mac."
        case .accessChanged: "phone access changed on the Mac."
        case .suspended: "phone access is suspended on the Mac."
        case .tooManyRequests: "this phone has as many requests open as the Mac takes."
        case .expectedJSON: "the Mac expected application/json."
        case .notFound: "this Mac has no such request."
        case .bodyTooLarge: "the request is too large for the Mac."
        case .malformedContentLength: "the Mac read a malformed content length."
        }
    }
}

/// `text` ending as a sentence does.
private func sentence(_ text: String) -> String {
    text.hasSuffix(".") ? text : text + "."
}
