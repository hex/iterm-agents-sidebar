// ABOUTME: A notice's id, and what a button of it answers: Yes, No or an option's number, by the names the Mac's JSON and a
// ABOUTME: notification's action give it.

/// The id the Mac gave a notice: 32 lowercase hex digits.
public struct NoticeID: Hashable, Sendable {
    public let text: String

    public init?(_ text: String) {
        let digits = Set("0123456789abcdef".utf8)
        guard text.utf8.count == 32, text.utf8.allSatisfy(digits.contains) else { return nil }
        self.text = text
    }
}

/// An option of the question a notice asks, by its number. A question with more than 4 gets no buttons.
public struct NoticeOption: Hashable, Sendable {
    public let number: Int

    public init?(_ number: Int) {
        guard (1...4).contains(number) else { return nil }
        self.number = number
    }
}

/// What a button of a notice answers: a permission's Yes or No, or one option of a question.
public enum NoticePick: Hashable, Sendable {
    case yes, no
    case option(NoticeOption)

    /// The identifier of the notification action that gives this answer.
    public var actionIdentifier: String {
        switch self {
        case .yes: "yes"
        case .no: "no"
        case let .option(option): String(option.number)
        }
    }

    public init?(actionIdentifier: String) {
        let picks = [.yes, .no] + (1...4).compactMap(NoticeOption.init).map(NoticePick.option)
        guard let pick = picks.first(where: { $0.actionIdentifier == actionIdentifier }) else { return nil }
        self = pick
    }
}
