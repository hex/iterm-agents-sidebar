// ABOUTME: The words shared by the phone and the car, including the limits of what the Mac could read.
import Foundation

public struct ChoiceRange: Equatable, Sendable {
    public let number: Int
    /// The numbered phrase in Line.text, in UTF-16 code units.
    public let range: NSRange
}

public struct Line: Equatable, Sendable {
    public let text: String
    public let choices: [ChoiceRange]

    init(text: String, choices: [ChoiceRange] = []) {
        self.text = text
        self.choices = choices
    }
}

/// What a permission lets the agent do. The voice and the screen word it each in their own way.
public enum Act: Equatable, Sendable {
    case command, change, use(String)

    public init(tool: String) {
        self = switch tool {
        case "Bash": .command
        case "Edit", "Write", "MultiEdit", "NotebookEdit": .change
        default: .use(tool)
        }
    }
}

enum Lines {
    static func notice(_ notice: Notice) -> Line {
        switch notice {
        case .nobody: Line(text: "Nobody waits.")
        case .unreachable: Line(text: "I can't reach your Mac.")
        case .notSetUp: Line(text: "Voice isn't set up.")
        }
    }

    static let changed = Delivery.notSent("The question was answered or changed.")
    static let missed = "I didn't understand. "
    static let skipped = Line(text: "Skipped.")

    static func count(_ n: Int) -> String {
        n == 1 ? "One agent waits. " : "\(number(n)) agents wait. "
    }

    static func warning(_ wait: Wait) -> String? {
        guard case .permission(let tool, _, _, true) = wait.kind else { return nil }
        switch Act(tool: tool) {
        case .command: return "The command goes on. I don't have the rest."
        case .change: return "I don't have the change."
        case .use: return "I don't have the details."
        }
    }

    static func question(_ wait: Wait, step: Int, prefix: String) -> Line {
        switch wait.kind {
        case .screen: return Line(text: prefix + "\(wait.session) needs its own screen.")
        case .choice(let questions):
            let asked = questions[step]
            let intro = "\(wait.session) asks: \(sentence(asked.text, ending: "?")) "
            return choices(asked.options.indices.map { $0 + 1 }, in: asked, prefix: prefix + intro)
        case .permission(let tool, let reason, let text, _):
            let action = switch Act(tool: tool) {
            case .command: "run a command"
            case .change: "change a file"
            case .use(let tool): "use " + tool
            }
            var line = sentence("\(wait.session) wants to \(action)" + (text.isEmpty ? "" : ": " + text))
            if let warning = warning(wait) { line += " " + warning }
            if !reason.isEmpty { line += " " + sentence(reason) }
            return Line(text: prefix + line + " Go ahead, or decline?")
        }
    }

    static func which(_ numbers: [Int], in asked: Asked, prefix: String) -> Line {
        choices(numbers, in: asked, prefix: prefix, suffix: " Which one?")
    }

    static func confirm(_ selection: Selection, for prompt: Prompt, prefix: String) -> Line {
        switch selection {
        case .allow: return Line(text: prefix + "Go ahead with it. Send it?")
        case .deny: return Line(text: prefix + "Decline it. Send it?")
        case .picks(let numbers):
            guard case .choice(let asked) = prompt else { preconditionFailure("Only choices have picks") }
            return choices(numbers, in: asked, prefix: prefix, suffix: " Send it?")
        }
    }

    static func words(_ selection: Selection, for wait: Wait, steps: [[Int]]) -> [String] {
        switch selection {
        case .allow: return ["Go ahead"]
        case .deny: return ["Decline"]
        case .picks(let picks):
            guard case .choice(let questions) = wait.kind else { preconditionFailure("Only choices have picks") }
            return zip(questions, steps + [picks]).flatMap { asked, numbers in
                numbers.map { asked.options[$0 - 1] }
            }
        }
    }

    static func delivery(_ result: Delivery) -> Line {
        switch result {
        case .sent: Line(text: "Sent.")
        case .notSent(let reason): Line(text: reason.isEmpty ? "Not sent." : "Not sent. " + sentence(capitalized(reason)))
        case .unknown: Line(text: "I can't tell if it arrived.")
        }
    }

    private static func choices(_ numbers: [Int], in asked: Asked, prefix: String, suffix: String = "") -> Line {
        var text = prefix
        var ranges: [ChoiceRange] = []
        for n in numbers {
            if !ranges.isEmpty { text += " " }
            let phrase = "\(number(n)), \(sentence(asked.options[n - 1]))"
            let range = NSRange(location: text.utf16.count, length: phrase.utf16.count)
            ranges.append(ChoiceRange(number: n, range: range))
            text += phrase
        }
        return Line(text: text + suffix, choices: ranges)
    }

    private static func number(_ n: Int) -> String {
        let word = numberWord(n)
        return word.prefix(1).uppercased() + word.dropFirst()
    }

    /// The Mac words a reason in lower case, for a card. A name such as iTerm2 keeps its own.
    private static func capitalized(_ text: String) -> String {
        text.dropFirst().first?.isUppercase == true ? text : text.prefix(1).uppercased() + text.dropFirst()
    }

    private static func sentence(_ text: String, ending: String = ".") -> String {
        if let last = text.last, ".!?…".contains(last) { return text }
        return text + ending
    }
}
