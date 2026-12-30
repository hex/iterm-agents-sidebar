// ABOUTME: Runs one conversation, including repeats, confirmations and an interruption at any point.
// ABOUTME: The caller owns speech, the eight-second silence timer and the Mac connection.
import Foundation

public enum CutOff: CaseIterable, Sendable {
    case call, siri, carGone, carConnected, appGone, screenClosed
}

public enum Button: Sendable {
    case answerNow, `repeat`, skip
}

public enum Delivery: Equatable, Sendable {
    case sent
    /// The caller knows that no key landed.
    case notSent(String)
    /// Includes a partial write and losing the connection after sending.
    case unknown
}

public enum Tap: Sendable {
    case choice(Int), goAhead, decline, yes, no
}

public enum Event: Sendable {
    case begin, arrived([Wait]), unreachable, notSetUp, speechEnded(Int)
    case heard(Int, String, final: Bool), silence(Int), button(Button), tap(Tap)
    case answered(Delivery), cutOff(CutOff)
}

public enum Effect: Equatable, Sendable {
    case ask, say(Int, Line), listen(Int), stopSpeaking, send(Answer), end
}

public enum Selection: Equatable, Sendable {
    case allow, deny, picks([Int])
}

public enum Moment: Equatable, Sendable {
    case ready, asking, speaking, listening, sending, ended
}

public enum Notice: Equatable, Sendable {
    case nobody, unreachable, notSetUp
}

public struct SentAnswer: Equatable, Sendable {
    public let session: String
    public let words: [String]
}

public struct Screen: Equatable, Sendable {
    public internal(set) var moment = Moment.ready
    public internal(set) var wait: Wait?
    /// Index in the current wait's questions, starting at zero.
    public internal(set) var step = 0
    /// One-based place among waits. The count grows if more waits arrive.
    public internal(set) var position = 0
    public internal(set) var total = 0
    public internal(set) var selection: Selection?
    public internal(set) var delivery: Delivery?
    public internal(set) var notice: Notice?
    public internal(set) var answers: [SentAnswer] = []
}

private struct Turn: Sendable {
    let wait: Wait
    let id: String
    var confirmed: [[Int]] = []
    var warningPending = false

    var prompt: Prompt {
        if case .choice(let questions) = wait.kind { return .choice(questions[confirmed.count]) }
        return .permission
    }
}

private struct Confirmation: Sendable {
    let turn: Turn
    let selection: Selection

    var following: Turn? {
        guard case .choice(let questions) = turn.wait.kind, case .picks(let picks) = selection,
              turn.confirmed.count + 1 < questions.count else { return nil }
        var next = turn
        next.confirmed.append(picks)
        return next
    }
}

/// The body of POST /waiting. Only the final confirmation produces one.
public struct Answer: Encodable, Equatable, Sendable {
    public let question: String
    private let steps: [[Int]]
    private let selection: Selection

    fileprivate init(_ confirmation: Confirmation) {
        question = confirmation.turn.id
        steps = confirmation.turn.confirmed
        selection = confirmation.selection
    }

    private enum Key: CodingKey { case question, answer }

    public func encode(to encoder: Encoder) throws {
        var body = encoder.container(keyedBy: Key.self)
        try body.encode(question, forKey: .question)
        switch selection {
        case .allow: try body.encode("allow", forKey: .answer)
        case .deny: try body.encode("deny", forKey: .answer)
        case .picks(let picks): try body.encode(steps + [picks], forKey: .answer)
        }
    }
}

private enum Request: Sendable {
    case question(Turn, among: [Int]? = nil)
    case confirm(Confirmation)

    var turn: Turn {
        switch self {
        case .question(let turn, _): turn
        case .confirm(let confirmation): confirmation.turn
        }
    }

    var selection: Selection? {
        if case .confirm(let confirmation) = self { return confirmation.selection }
        return nil
    }

    var warning: String? {
        guard selection == .allow, turn.warningPending else { return nil }
        return Lines.warning(turn.wait)
    }

    func line(prefix: String = "") -> Line {
        switch self {
        case .question(let turn, let choices):
            if let choices, case .choice(let asked) = turn.prompt {
                return Lines.which(choices, in: asked, prefix: prefix)
            }
            return Lines.question(turn.wait, step: turn.confirmed.count, prefix: prefix)
        case .confirm(let confirmation):
            let intro = prefix + (warning.map { $0 + " " } ?? "")
            return Lines.confirm(confirmation.selection, for: confirmation.turn.prompt, prefix: intro)
        }
    }

    func interpret(_ words: String) -> Match {
        switch self {
        case .question(let turn, let choices): match(words, to: turn.prompt, among: choices)
        case .confirm: confirmation(words, after: line())
        }
    }

    /// A cut question may not have reached the warning. A completed allow repeat covers it too.
    mutating func speechFinished(cut: Bool) {
        switch self {
        case .question(var turn, let choices):
            turn.warningPending = cut && Lines.warning(turn.wait) != nil
            self = .question(turn, among: choices)
        case .confirm(let confirmation) where warning != nil && !cut:
            var turn = confirmation.turn
            turn.warningPending = false
            self = .confirm(Confirmation(turn: turn, selection: confirmation.selection))
        default: break
        }
    }
}

private struct Listen: Sendable {
    var request: Request
    var misses = 0
    var ambiguities = 0
    var askedAfterSilence = false
}

private enum AfterSpeech: Sendable {
    case listen(Listen), next, end
}

private enum State: Sendable {
    case ready, asking(Turn?), speaking(AfterSpeech), listening(Listen), sending(Confirmation), ended

    var moment: Moment {
        switch self {
        case .ready: .ready
        case .asking: .asking
        case .speaking: .speaking
        case .listening: .listening
        case .sending: .sending
        case .ended: .ended
        }
    }
}

public struct Conversation: Sendable {
    public private(set) var screen = Screen()
    private var state = State.ready {
        didSet { screen.moment = state.moment }
    }
    private var number = 0
    private var visited: Set<String> = []
    private var attemptedQuestion: String?
    private var screens: [String: Int] = [:]

    public init() {}

    /// Use a fresh value for each conversation. Return the number of the effect with each audio callback.
    public mutating func handle(_ event: Event) -> [Effect] {
        switch (state, event) {
        case (.ended, _): return []
        case (.speaking, .cutOff): return [.stopSpeaking] + end()
        case (_, .cutOff): return end()
        case (.ready, .begin): return ask()
        case (.asking(let continuation), .arrived(let rows)): return arrived(rows, continuing: continuation)
        case (.asking, .unreachable): return announce(.unreachable)
        case (.speaking, .notSetUp): return [.stopSpeaking] + announce(.notSetUp)
        case (_, .notSetUp): return announce(.notSetUp)
        case (.speaking(let after), .speechEnded(let id)) where id == number:
            switch after {
            case .next: return ask()
            case .end: return end()
            case .listen(let listen): return beginListening(listen, cut: false)
            }
        case (.speaking(.listen(let listen)), .button(.answerNow)):
            guard listen.request.warning == nil else { return [] }
            return [.stopSpeaking] + beginListening(listen, cut: true)
        case (.speaking(.next), .button(.skip)): return [.stopSpeaking] + ask()
        case (.speaking(.listen), .button(.skip)): return [.stopSpeaking] + skip()
        case (.listening, .button(.skip)): return skip()
        case (.listening(let listen), .button(.repeat)):
            return say(listen.request.line(), then: .listen(listen))
        case (.listening(var listen), .silence(let id)) where id == number:
            if listen.askedAfterSilence { return end() }
            listen.askedAfterSilence = true
            return say(listen.request.line(), then: .listen(listen))
        case (.listening(let listen), .heard(let id, let words, final: true)) where id == number:
            return heard(listen.request.interpret(words), during: listen)
        case (.speaking(.listen(var listen)), .tap(let tap)):
            listen.request.speechFinished(cut: true)
            let effects = tapped(tap, during: listen)
            return effects.isEmpty ? [] : [.stopSpeaking] + effects
        case (.listening(let listen), .tap(let tap)): return tapped(tap, during: listen)
        case (.sending(let confirmation), .answered(let result)):
            if result == .sent {
                let turn = confirmation.turn
                let words = Lines.words(confirmation.selection, for: turn.wait, steps: turn.confirmed)
                screen.answers.append(SentAnswer(session: turn.wait.session, words: words))
            }
            return delivered(result)
        default: return []
        }
    }

    private mutating func ask(_ continuation: Turn? = nil) -> [Effect] {
        state = .asking(continuation)
        return [.ask]
    }

    private mutating func skip(automatic: Bool = false) -> [Effect] {
        screen.selection = nil
        return automatic ? say(Lines.skipped, then: .next) : ask()
    }

    private mutating func end() -> [Effect] {
        if screen.wait?.question != attemptedQuestion { screen.selection = nil }
        state = .ended
        return [.end]
    }

    private mutating func beginListening(_ current: Listen, cut: Bool) -> [Effect] {
        var listen = current
        listen.request.speechFinished(cut: cut)
        state = .listening(listen)
        number += 1
        return [.listen(number)]
    }

    private mutating func say(_ line: Line, then after: AfterSpeech) -> [Effect] {
        state = .speaking(after)
        number += 1
        return [.say(number, line)]
    }

    private mutating func speak(_ request: Request, prefix: String = "") -> [Effect] {
        screen.step = request.turn.confirmed.count
        screen.selection = request.selection
        return say(request.line(prefix: prefix), then: .listen(Listen(request: request)))
    }

    private mutating func delivered(_ result: Delivery) -> [Effect] {
        screen.delivery = result
        return say(Lines.delivery(result), then: .next)
    }

    private mutating func announce(_ notice: Notice) -> [Effect] {
        screen = Screen(position: screen.position, total: screen.total, notice: notice, answers: screen.answers)
        return say(Lines.notice(notice), then: .end)
    }

    private mutating func arrived(_ rows: [Wait], continuing turn: Turn?) -> [Effect] {
        if let turn {
            guard let row = rows.first(where: { $0.question == turn.id }) else { return delivered(Lines.changed) }
            // The id covers the questions and options. Only the session label can change between steps.
            let wait = Wait(question: turn.id, session: row.session, kind: turn.wait.kind)
            screen.wait = wait
            return speak(.question(Turn(wait: wait, id: turn.id, confirmed: turn.confirmed)))
        }
        if rows.isEmpty { return announce(.nobody) }
        let prefix = screen.total == 0 ? Lines.count(rows.count) : ""
        if screen.total == 0 { screen.total = rows.count }
        // Screen waits have no ID. Two panes can have the same label.
        var seen: [String: Int] = [:]
        for row in rows {
            if let id = row.question {
                guard visited.insert(id).inserted else { continue }
            } else {
                seen[row.session, default: 0] += 1
                guard seen[row.session, default: 0] > screens[row.session, default: 0] else { continue }
                screens[row.session] = seen[row.session]
            }
            let position = screen.position + 1
            screen = Screen(wait: row, position: position, total: max(screen.total, position), answers: screen.answers)
            if let id = row.question { return speak(.question(Turn(wait: row, id: id)), prefix: prefix) }
            return say(Lines.question(row, step: 0, prefix: prefix), then: .next)
        }
        return end()
    }

    private mutating func tapped(_ tap: Tap, during listen: Listen) -> [Effect] {
        let request = listen.request
        let turn = request.turn
        switch (tap, turn.prompt) {
        case (.yes, _) where request.selection != nil: return heard(.yes, during: listen)
        case (.no, _) where request.selection != nil: return heard(.no, during: listen)
        case (.goAhead, .permission): return confirm(.allow, for: turn)
        case (.decline, .permission): return confirm(.deny, for: turn)
        case (.choice(let n), .choice(let asked)) where n > 0 && n <= asked.options.count:
            if case .question(_, let choices?) = request, !choices.contains(n) { return [] }
            var picks = [n]
            if asked.several, case .picks(var previous) = request.selection {
                if let index = previous.firstIndex(of: n) { previous.remove(at: index) }
                else { previous.append(n) }
                picks = previous
            }
            if picks.isEmpty { return speak(.question(turn)) }
            return confirm(.picks(picks), for: turn)
        default: return []
        }
    }

    private mutating func confirm(_ selection: Selection, for turn: Turn) -> [Effect] {
        speak(.confirm(Confirmation(turn: turn, selection: selection)))
    }

    private mutating func heard(_ result: Match, during current: Listen) -> [Effect] {
        var listen = current
        listen.askedAfterSilence = false
        let request = listen.request
        switch (request, result) {
        case (_, .stop): return end()
        case (_, .skip): return skip()
        case (_, .repeat): return say(request.line(), then: .listen(listen))
        case (.confirm(let confirmation), .yes):
            if let next = confirmation.following { return ask(next) }
            attemptedQuestion = confirmation.turn.id
            state = .sending(confirmation)
            return [.send(Answer(confirmation))]
        case (.confirm(let confirmation), .no): return speak(.question(confirmation.turn))
        case (.question(let turn, _), .allow): return confirm(.allow, for: turn)
        case (.question(let turn, _), .deny): return confirm(.deny, for: turn)
        case (.question(let turn, _), .picks(let picks)): return confirm(.picks(picks), for: turn)
        case (.question(let turn, _), .ambiguous(let choices)):
            listen.ambiguities += 1
            if listen.ambiguities == 3 { return skip(automatic: true) }
            listen.request = .question(turn, among: choices)
            return say(listen.request.line(), then: .listen(listen))
        default:
            listen.misses += 1
            if listen.misses == 3 { return skip(automatic: true) }
            return say(request.line(prefix: Lines.missed), then: .listen(listen))
        }
    }
}
