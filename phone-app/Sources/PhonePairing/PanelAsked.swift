// ABOUTME: What a waiting card's answer rows offer, step by step as page.html walks a set, and whether an answer to
// ABOUTME: it ends the question; and an option's words with the "(Recommended)" an agent writes after them.
import Foundation

/// What a waiting card's answer rows offer now, as page.html's cardQuestion walks a set: a step at a time, each
/// answered on the card, then Submit.
public enum PanelAsked: Equatable, Sendable {
    /// A permission gate's Yes and No, Yes marked with the key the agent's prompt shows for it.
    case gate(id: String, yesKey: String)
    /// One option to pick, numbered from 1; `first` names the question as the Mac does, by a set's first question.
    case pick(options: [String], first: String, step: PanelAnswerStep)
    /// Options to tick, then Submit, or Next inside a set.
    case ticks(options: [String], first: String, step: PanelAnswerStep, next: Bool)
    /// The set's last step: its answers go together.
    case submit(first: String)
    /// Options the card shows but cannot answer: the agent takes them only in its pane.
    case shown(options: [String])

    /// What `row` asks, `steps` of a set already answered from this phone; nothing when the Mac would refuse the answer.
    public static func of(_ row: PanelRow, steps: Int) -> PanelAsked? {
        guard row.state == .blocked, row.work.answerRefusal == nil, let question = row.question else { return nil }
        let provider = row.provider ?? "claude"
        switch question {
        case let .gate(_, _, id, _):
            let yes = ["claude": "1", "openai": "y"]
            guard let id, let key = yes[provider] else { return nil }
            return .gate(id: id, yesKey: key)
        case let .choice(text, options, _, multi, set, _, _):
            // page.html's PICKED_ON_CARD and TICKED_ON_CARD; omp draws its own dialog.
            guard ["claude", "openai"].contains(provider), let first = text else {
                return options.isEmpty ? nil : .shown(options: options)
            }
            if set.isEmpty {
                if multi { return provider == "claude" ? .ticks(options: options, first: first, step: .lone, next: false)
                                                       : .shown(options: options) }
                return options.isEmpty ? nil : .pick(options: options, first: first, step: .lone)
            }
            guard steps < set.count else { return .submit(first: first) }
            let asked = set[steps]
            if asked.multi {
                return provider == "claude" ? .ticks(options: asked.options, first: first, step: .question(steps), next: true)
                                            : .shown(options: asked.options)
            }
            return .pick(options: asked.options, first: first, step: .question(steps))
        }
    }

    /// Whether an answer the Mac takes here ends the question, so the sheet it stands in closes: a lone question's
    /// answer and a set's Submit do; a permission gate's answer and each step inside a set leave the sheet open.
    public var closesAfterAnswer: Bool {
        switch self {
        case .pick(_, _, .lone), .ticks(_, _, .lone, _), .submit: true
        case .gate, .pick, .ticks, .shown: false
        }
    }
}

/// An option's words, with the "(Recommended)" the agent wrote at their end taken off and kept as a mark, so the row
/// draws it apart from the words.
public struct PanelOptionWords: Equatable, Sendable {
    public let words: String
    public let recommended: Bool

    public init(words: String, recommended: Bool) {
        self.words = words
        self.recommended = recommended
    }

    public init(_ option: String) {
        let mark = "(Recommended)"
        let trimmed = option.trimmingCharacters(in: .whitespaces)
        let before = trimmed.hasSuffix(mark) ? String(trimmed.dropLast(mark.count)) : ""
        let words = before.trimmingCharacters(in: .whitespaces)
        if words.isEmpty {
            self.init(words: option, recommended: false)
        } else {
            self.init(words: words, recommended: true)
        }
    }
}
