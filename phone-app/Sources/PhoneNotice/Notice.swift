// ABOUTME: A notice the Mac sent this phone: a question with its buttons or the result of a turn. Read from the JSON a
// ABOUTME: push seals, with exactly the spec's fields; what is wrong with another is named by its field, never its words.
import Foundation

public struct Notice: Equatable, Sendable {
    public enum Kind: String, Equatable, Sendable {
        case asks, finished
    }

    public struct Button: Equatable, Sendable {
        public let pick: NoticePick
        public let label: String
    }

    public let id: NoticeID
    public let kind: Kind
    public let session: String
    /// The id of the question, nil for a finished turn or a wait with no readable question.
    public let question: String?
    public let title: String
    public let text: String
    /// Empty for a finished turn or a question that only the session's card can answer.
    public let buttons: [Button]
}

/// Why a push holds no notice this phone can show.
public enum NoticeProblem: Error, Equatable, Sendable {
    case notBase64
    /// This phone's key does not open the seal: it is another key's, or it was cut or changed.
    case notOpened
    case notAnObject
    case missing(String)
    case unknown(String)
    /// The field holds a value of another type, or one outside what the spec gives it.
    case mistyped(String)
}

extension Notice {
    init(json: Data) throws(NoticeProblem) {
        guard let value = try? JSONSerialization.jsonObject(with: json), value is [String: Any] else { throw .notAnObject }
        let fields = try NoticeFields(value, at: "", named: ["notice", "kind", "session", "question", "title", "text", "buttons"])
        guard let id = NoticeID(try fields.text("notice")) else { throw .mistyped("notice") }
        guard let items = fields.values["buttons"] as? [Any] else { throw .mistyped("buttons") }
        guard let kind = Kind(rawValue: try fields.text("kind")) else { throw .mistyped("kind") }
        self.id = id
        self.kind = kind
        session = try fields.text("session")
        question = fields.values["question"] is NSNull ? nil : try fields.text("question")
        if kind == .finished {
            guard question == nil else { throw .mistyped("question") }
            guard items.isEmpty else { throw .mistyped("buttons") }
        }
        title = try fields.text("title")
        text = try fields.text("text")
        var buttons: [Button] = []
        for (index, item) in items.enumerated() {
            let button = try NoticeFields(item, at: "buttons[\(index)]", named: ["pick", "label"])
            guard let pick = NoticePick(json: button.values["pick"]) else { throw .mistyped(button.path("pick")) }
            buttons.append(Button(pick: pick, label: try button.text("label")))
        }
        self.buttons = buttons
    }
}

private extension NoticePick {
    /// "yes", "no" or a whole number from 1 to 4.
    init?(json: Any?) {
        switch json {
        case let word as String where word == "yes": self = .yes
        case let word as String where word == "no": self = .no
        case let number as NSNumber:
            // Safe to read as an Int only once it is neither JSON's true, which is an NSNumber too, nor a fraction.
            guard CFGetTypeID(number) != CFBooleanGetTypeID(), !CFNumberIsFloatType(number),
                  let option = NoticeOption(number.intValue) else { return nil }
            self = .option(option)
        default: return nil
        }
    }
}

/// One object of a notice with exactly the fields `names`, and where it stands in the notice.
private struct NoticeFields {
    let values: [String: Any]
    private let place: String

    init(_ value: Any, at place: String, named names: Set<String>) throws(NoticeProblem) {
        guard let values = value as? [String: Any] else { throw .mistyped(place) }
        self.values = values
        self.place = place
        if let missing = names.subtracting(values.keys).min() { throw .missing(path(missing)) }
        if let unknown = Set(values.keys).subtracting(names).min() { throw .unknown(path(unknown)) }
    }

    func path(_ name: String) -> String { place.isEmpty ? name : "\(place).\(name)" }

    func text(_ name: String) throws(NoticeProblem) -> String {
        guard let text = values[name] as? String else { throw .mistyped(path(name)) }
        return text
    }
}
