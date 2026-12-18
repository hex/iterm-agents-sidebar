// ABOUTME: The camera strip for one uploaded shot, from its own session's frame and the last entry the phone saw.
// ABOUTME: Decides the line, actions, Send hold and answer fetch without a clock, network or view of its own.

public struct ShotStrip: Equatable, Sendable {
    public enum Upload: Equatable, Sendable {
        case sending(Int)
        /// An unnamed failure, in the same words the photo toast uses.
        case refused(String)
        case typed(ShotName)
        case retained(ShotName)
    }

    public enum Send: Equatable, Sendable {
        case ready, inFlight
        /// The phone's time when the Mac accepted the Enter request.
        case accepted(at: Double)
    }

    public enum Line: Equatable, Sendable {
        case message(String, detail: String? = nil)
        case answer
    }

    public enum Action: Equatable, Sendable {
        case send, terminal, retake, openPhoto
    }

    public let line: Line
    public let actions: [Action]
    public let sendLive: Bool
    public let holding: Bool
    /// Carry this reading into the next frame, even when the shot has left the row.
    public let last: PanelShot?
    /// The answer version to fetch, once per new timestamp for this shot.
    public let fetchAt: Double?

    public static func canPutInPrompt(_ row: PanelRow?, uploading: Bool) -> Bool {
        !uploading && row?.offersCamera == true
    }

    /// Oldest first. Dismissed shots still count towards the eight the camera keeps.
    public static func adding<Shot>(_ shot: Shot, to shots: [Shot]) -> (kept: [Shot], dropped: [Shot]) {
        let all = shots + [shot]
        let limit = 8
        return (Array(all.suffix(limit)), Array(all.dropLast(limit)))
    }

    public init(sessionID: String, upload: Upload, row: PanelRow?, last previous: PanelShot? = nil,
                send: Send = .ready, now: Double, fetchedAt: Double? = nil) {
        let target = row?.sessionID == sessionID ? row : nil
        let photo: ShotName?
        switch upload {
        case .sending, .refused: photo = nil
        case let .typed(name), let .retained(name): photo = name
        }
        let current = target?.shots.first { $0.photo == photo }
        let last = current ?? (previous?.photo == photo ? previous : nil)
        self.last = last
        fetchAt = current?.state == .answered && current?.at != fetchedAt ? current?.at : nil
        if case let .accepted(at) = send {
            holding = last == nil && now - at < 10
        } else {
            holding = false
        }
        let (line, actions) = Self.presentation(upload, target, last, named: current != nil, now: now)
        self.line = line
        self.actions = target?.tmuxPane == nil ? actions.filter { $0 != .terminal } : actions
        sendLive = actions.contains(.send) && target?.state == .idle && target?.offersCamera == true
            && upload.wasTyped && send != .inFlight && !holding
    }

    private static func presentation(_ upload: Upload, _ row: PanelRow?, _ last: PanelShot?, named: Bool,
                                     now: Double) -> (Line, [Action]) {
        switch upload {
        case let .sending(percent): return (.message("Sending \(percent)%"), [])
        case let .refused(words): return (.message(words), [.retake])
        case .retained where last == nil:
            return (.message("It may be in the prompt; look at the terminal"), [.terminal, .send])
        case .typed, .retained: break
        }

        // End states outlive eviction and even the row. A new entry replaces them on a resubmit.
        switch last?.state {
        case .answered: return (.answer, [.openPhoto])
        case let .stopped(reason): return (.message("Stopped: \(reason)"), [.terminal])
        case .queued:
            return (.message("Queued behind Claude's turn; it goes when the turn ends. If it does not, look at the terminal"), [.terminal])
        case .working, nil: break
        }
        guard let row else { return (.message("The session has gone"), []) }
        if let last {
            guard named else {
                return (.message("The Mac lost track of this shot; the answer is in the terminal"), [.terminal])
            }
            guard row.shotReplies else {
                return (.message("The session stopped reporting; the answer is in the terminal"), [.terminal])
            }
            switch row.state {
            case .blocked: return (.message("Claude is waiting on you"), [.terminal])
            case .exited: return (.message("The session ended before it answered"), [])
            case .working, .idle, .unknown, nil:
                let age = max(0, PanelWords.whole(now - last.at))
                return (.message("Claude is looking", detail: "Sent \(age) s ago"), [])
            }
        }

        let actions: [Action] = [.send, .terminal]
        switch (row.state, row.shotReplies, row.inFront) {
        case (.exited, _, _): return (.message("The session ended; the photo was not sent"), [])
        case (_, false, _):
            return (.message("In the prompt. The session stopped reporting; send it at the Mac or from the terminal"), actions)
        case (_, _, let program?):
            return (.message("In the prompt. \(program) is in front of Claude"), actions)
        case (.idle, _, _): return (.message("In the prompt. Press Enter to send it"), actions)
        case (.working, _, _): return (.message("In the prompt. Send it once Claude finishes"), actions)
        case (.blocked, _, _): return (.message("In the prompt. Claude is waiting on you; answer that first"), actions)
        case (.unknown, _, _), (nil, _, _):
            return (.message("In the prompt. The Mac cannot tell whether Claude is working; send it from the terminal or at the Mac"), actions)
        }
    }
}

private extension ShotStrip.Upload {
    var wasTyped: Bool {
        if case .typed = self { return true }
        return false
    }
}
