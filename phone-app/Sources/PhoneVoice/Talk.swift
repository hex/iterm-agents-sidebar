// ABOUTME: One conversation as its owner carries it out: when the audio session opens and closes, when the microphone stops,
// ABOUTME: and what a screen shows beside the conversation's own state. It holds no sound and no connection.
import Foundation

public struct Talk: Sendable {
    /// One thing to do, in order. A say, a listen, an ask and a send each come back as one event.
    public enum Step: Equatable, Sendable {
        case ask, send(Answer)
        /// The audio session: open while the app speaks or listens, since an open one stops the radio.
        case open, close
        case say(Int, String), stopSpeaking
        case listen(Int), stopListening
    }

    private var conversation = Conversation()
    /// The number of the last line or listen. A callback with another number is a late one.
    private var number = 0
    private var opened = false
    public var screen: Screen { conversation.screen }
    /// The last line said. It stands until the next one.
    public private(set) var line: Line?
    /// The number of the choice being read.
    public private(set) var reading: Int?
    /// The words of this listen so far.
    public private(set) var heard = ""
    /// How many answers the conversation understood. Noise in the room counts for none.
    public private(set) var understood = 0
    /// Why the sound ended the conversation.
    public private(set) var failure: String?

    public init() {}

    /// Take a fresh value for each conversation: the numbers begin again.
    public mutating func handle(_ event: Event) -> [Step] {
        var answered = false
        if case .heard(let n, let words, let final) = event, listens(n) { (heard, answered) = (words, final) }
        let wasListening = screen.moment == .listening
        let effects = conversation.handle(event)
        if answered, !effects.contains(where: Self.gaveUp) { understood += 1 }
        var steps: [Step] = []
        if wasListening, screen.moment != .listening {
            heard = ""
            steps.append(.stopListening)
        }
        for effect in effects {
            switch effect {
            case .ask: steps.append(.ask)
            case .send(let answer): steps.append(.send(answer))
            case .stopSpeaking:
                reading = nil
                steps.append(.stopSpeaking)
            case .say(let n, let line):
                (number, self.line, reading) = (n, line, nil)
                if !opened {
                    opened = true
                    steps.append(.open)
                }
                steps.append(.say(n, line.text))
            case .listen(let n):
                (number, reading) = (n, nil)
                steps.append(.listen(n))
            case .end:
                reading = nil
                if opened { steps.append(.close) }
            }
        }
        return steps
    }

    /// The voice is at `offset` of line `n`, in UTF-16 code units.
    public mutating func reads(_ n: Int, at offset: Int) {
        guard n == number, screen.moment == .speaking else { return }
        reading = line?.choices.first { NSLocationInRange(offset, $0.range) }?.number
    }

    /// The sound failed: in listen `n`, or as it opened. A listen that was stopped already ends nothing.
    public mutating func broke(_ words: String, listen n: Int? = nil) -> [Step] {
        guard screen.moment != .ended, n.map(listens) ?? true else { return [] }
        failure = words
        // The conversation needs no cause of its own here: every cut ends it alike.
        return handle(.cutOff(.appGone))
    }

    /// Whether the conversation answers words with "I didn't understand." or "Skipped.".
    private static func gaveUp(_ effect: Effect) -> Bool {
        guard case .say(_, let line) = effect else { return false }
        return line == Lines.skipped || line.text.hasPrefix(Lines.missed)
    }

    private func listens(_ n: Int) -> Bool { n == number && screen.moment == .listening }

    /// How long a screen stands after the end; nil while the conversation runs, and when it leaves something to read.
    public var closesAfter: Duration? {
        guard screen.moment == .ended, failure == nil else { return nil }
        return switch screen.notice {
        case nil: .zero
        case .nobody: .seconds(2)
        case .unreachable, .notSetUp: nil
        }
    }

    /// Whether the voice gives up on the question that stands: it takes no answer any longer, by word or by tap.
    public var skipped: Bool { line == Lines.skipped }

    /// The choices a tap may take, which are fewer once the words heard fit only some of them.
    public var asked: [Int] {
        guard case .choice(let questions) = screen.wait?.kind, screen.delivery == nil, !skipped else { return [] }
        if screen.selection == nil, let line, !line.choices.isEmpty { return line.choices.map(\.number) }
        return questions[screen.step].options.indices.map { $0 + 1 }
    }
}

extension Wait {
    /// What the Mac does not have of a permission, in the words the voice says.
    public var missing: String? { Lines.warning(self) }
}
