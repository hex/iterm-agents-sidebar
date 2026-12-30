// ABOUTME: Reads a complete GET /waiting reply in the order the Mac gave it.
// ABOUTME: A refusal names the offending field without quoting the question.
import Foundation

public struct Asked: Equatable, Sendable {
    public let text: String
    /// Choice number n names options[n - 1].
    public let options: [String]
    public let several: Bool
}

public struct Wait: Equatable, Sendable {
    public enum Kind: Equatable, Sendable {
        case permission(tool: String, reason: String, text: String, part: Bool)
        case choice([Asked])
        case screen
    }

    public let question: String?
    public let session: String
    public let kind: Kind
}

public enum WaitingProblem: Error, Equatable, Sendable {
    case notAnObject
    case missing(String)
    case unknown(String)
    case mistyped(String)
}

public struct Waiting: Equatable, Sendable {
    public let waiting: [Wait]

    public init(json: Data) throws(WaitingProblem) {
        guard let object = try? JSONSerialization.jsonObject(with: json) as? [String: Any] else { throw .notAnObject }
        _ = try Fields(object, at: "", named: ["waiting"])
        guard let items = object["waiting"] as? [Any] else { throw .mistyped("waiting") }
        var rows: [Wait] = []
        for (index, item) in items.enumerated() {
            rows.append(try Wait(item, at: "waiting[\(index)]"))
        }
        waiting = rows
    }
}

private extension Wait {
    init(_ item: Any, at place: String) throws(WaitingProblem) {
        guard let row = item as? [String: Any] else { throw .mistyped(place) }
        guard let kind = row["kind"] else { throw .missing(place + ".kind") }
        let common: Set<String> = ["question", "session", "kind"]
        let fields: Fields
        switch kind as? String {
        case "screen":
            fields = try Fields(row, at: place, named: common)
            guard row["question"] is NSNull else { throw .mistyped(fields.path("question")) }
            self.kind = .screen
        case "permission":
            fields = try Fields(row, at: place, named: common.union(["part", "tool", "reason", "text"]))
            let tool = try fields.text("tool")
            let text = try fields.text("text", empty: true)
            let part = try fields.flag("part")
            guard part || (tool == "Bash" && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                           && !text.hasSuffix("…") && !text.contains(where: \.isNewline)) else {
                throw .mistyped(fields.path("part"))
            }
            self.kind = .permission(tool: tool, reason: try fields.text("reason", empty: true), text: text, part: part)
        case "choice":
            fields = try Fields(row, at: place, named: common.union(["asked"]))
            guard let items = row["asked"] as? [Any], !items.isEmpty else { throw .mistyped(fields.path("asked")) }
            var asked: [Asked] = []
            for (index, value) in items.enumerated() {
                let path = fields.path("asked") + "[\(index)]"
                guard let entry = value as? [String: Any] else { throw .mistyped(path) }
                let step = try Fields(entry, at: path, named: ["text", "options", "several"])
                guard let options = entry["options"] as? [String], !options.isEmpty,
                      options.allSatisfy({ !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }) else {
                    throw .mistyped(step.path("options"))
                }
                asked.append(Asked(text: try step.text("text"), options: options, several: try step.flag("several")))
            }
            self.kind = .choice(asked)
        default:
            throw .mistyped(place + ".kind")
        }
        session = try fields.text("session")
        if self.kind == .screen {
            question = nil
        } else {
            let id = try fields.text("question")
            guard id.utf8.count == 32, id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                throw .mistyped(fields.path("question"))
            }
            question = id
        }
    }
}

private struct Fields {
    let values: [String: Any]
    let place: String

    init(_ values: [String: Any], at place: String, named names: Set<String>) throws(WaitingProblem) {
        self.values = values
        self.place = place
        if let missing = names.subtracting(values.keys).min() { throw .missing(path(missing)) }
        if let extra = Set(values.keys).subtracting(names).min() { throw .unknown(path(extra)) }
    }

    func path(_ name: String) -> String { place.isEmpty ? name : "\(place).\(name)" }

    func text(_ name: String, empty: Bool = false) throws(WaitingProblem) -> String {
        guard let value = values[name] as? String,
              empty || !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw .mistyped(path(name))
        }
        return value
    }

    func flag(_ name: String) throws(WaitingProblem) -> Bool {
        guard let value = values[name] as? NSNumber, CFGetTypeID(value) == CFBooleanGetTypeID() else {
            throw .mistyped(path(name))
        }
        return value.boolValue
    }
}
