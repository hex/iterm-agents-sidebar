// ABOUTME: What the phone says of the taskmaster, in page.html's words: how a decision ended and when, its folders' names
// ABOUTME: and its sliders' stops, and where it shows: the card its figure sits on, a card's own line and menu item.
import Foundation

/// An option by its name: the taskmaster only ever picks the recommended one, so the agent's mark says nothing.
public func panelOptionName(_ option: String) -> String {
    guard let mark = option.range(of: #"\s*\(recommended\)\s*$"#, options: [.regularExpression, .caseInsensitive]) else {
        return option
    }
    return String(option[..<mark.lowerBound])
}

extension PanelTaskmasterWeek.Decision {
    /// How it ended: the options it picked with how sure the model was, or why the question stayed the owner's. The
    /// Mac's own reason fits a line for the codes not named here.
    public var outcomeWords: String {
        switch outcome {
        case .answered:
            return questions.map { question in
                [question.option.map(panelOptionName), question.sure.map { "\($0)%" }].compactMap { $0 }.joined(separator: " · ")
            }.joined(separator: ", ")
        case .typing:
            return "The panel stopped while it typed this answer"
        case .left:
            switch code {
            case "set": return "\(questions.count) questions asked together"
            case "recommendation": return "No single recommended option"
            case "leave": return "The model left it to you"
            case "owner": return "The model says it is yours to decide"
            case "folder": return "This project's questions are yours"
            case "back": return "You came back"
            case "later": return "Put off: you came back, or another prompt came up"
            default:
                let why = reason ?? ""
                return why.hasSuffix(".") ? String(why.dropLast()) : why
            }
        }
    }

    /// Its time today, and with its weekday on any other day.
    public func time(now: Double, in zone: TimeZone = .current) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let when = Date(timeIntervalSince1970: at)
        let clock = PanelWords.clock(at, in: zone)
        if calendar.isDate(when, inSameDayAs: Date(timeIntervalSince1970: now)) { return clock }
        let days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        return "\(days[calendar.component(.weekday, from: when) - 1]) \(clock)"
    }
}

extension PanelTaskmasterWeek.Session {
    /// How many of its decisions ended each way, those with none left out.
    public var counts: String {
        [(PanelTaskmasterWeek.Outcome.answered, "answered"), (.left, "left"), (.typing, "unclear")].compactMap { outcome, word in
            let count = decisions.filter { $0.outcome == outcome }.count
            return count > 0 ? "\(count) \(word)" : nil
        }.joined(separator: " · ")
    }
}

extension PanelTaskmasterWeek {
    /// How many decisions of the last days ended with `outcome`.
    public func count(_ outcome: Outcome) -> Int {
        sessions.reduce(0) { $0 + $1.decisions.filter { $0.outcome == outcome }.count }
    }

    /// Each folder by its last part, with as many of the parts before it as tell it from the others, case aside.
    public static func folderNames(_ folders: [String]) -> [String: String] {
        let parts = Dictionary(uniqueKeysWithValues: Set(folders).map { ($0, $0.split(separator: "/").map(String.init)) })
        return parts.reduce(into: [:]) { names, entry in
            let (folder, own) = entry
            let others = parts.filter { $0.key != folder }.values
            let shown = own.indices.reversed().first { from in
                let tail = own[from...].map { $0.lowercased() }
                return !others.contains { $0.suffix(tail.count).map { $0.lowercased() } == tail }
            } ?? own.startIndex
            names[folder] = own.isEmpty ? folder : own[shown...].joined(separator: "/")
        }
    }
}

/// The owner's sentence that allowed an answer, in page.html's words.
public func panelRuleWords(_ rule: String) -> String { "Your words: “\(rule)”" }

/// The values page.html offers for a number at a few stops, which stand equally far apart on its rail.
public struct PanelStops: Equatable, Sendable {
    public let values: [Int]
    /// What follows a value: "%" or " min".
    public let unit: String

    /// How sure the model must be before the taskmaster answers.
    public static let sureness = PanelStops(values: [60, 65, 70, 75, 80, 85, 90, 95], unit: "%")
    /// How many minutes a question waits first.
    public static let wait = PanelStops(values: [0, 5, 10, 15, 30, 60, 120], unit: " min")

    /// The stop nearest `value`, which the Mac may keep between two; of two as near, the lower.
    public func index(nearest value: Int) -> Int {
        values.indices.reduce(0) { abs(values[$1] - value) < abs(values[$0] - value) ? $1 : $0 }
    }

    /// A value in words; a question that waits 0 minutes is answered at once.
    public func figure(_ value: Int) -> String { value == 0 ? "Instant" : "\(value)\(unit)" }

    /// The stops' names under the rail: the unit is on the two ends alone.
    public var names: [String] {
        values.indices.map { $0 == 0 || $0 == values.count - 1 ? figure(values[$0]) : "\(values[$0])" }
    }
}

extension PanelRow {
    /// Whether the card offers to leave its folder's questions to the owner, as page.html's menu does while that changes
    /// something: the taskmaster is on, or the folder is left already. It answers Claude Code on this Mac alone.
    public func offersLeaving(taskmasterOn: Bool) -> Bool {
        (provider ?? "claude") == "claude" && host == nil && (taskmasterOn || leftToOwner)
    }
}

/// What the taskmaster answered in one session of a card, in its line's words.
public struct PanelTaskmasterLine: Equatable, Sendable {
    public let row: PanelRow
    public let words: String
}

extension PanelCardRows {
    public func shows(_ choice: PanelTaskmaster.Choice) -> Bool {
        ([lead] + waitingMates).contains { row in
            row.state == .blocked && row.sessionID == choice.session && row.question?.id == choice.question
        }
    }

    /// A line for each of the card's sessions the taskmaster answered in since its owner's last prompt there, its own
    /// first; a teammate's names it.
    public var taskmasterLines: [PanelTaskmasterLine] {
        ([lead] + teammates).filter { !$0.taskmasterAnswers.isEmpty }.map { row in
            let count = row.taskmasterAnswers.reduce(0) { $0 + $1.questions.count }
            return PanelTaskmasterLine(row: row, words: "Taskmaster answered \(count)" + (row.depth > 0 ? " in \(row.label)" : ""))
        }
    }

    /// Whether it offers answers to a question the taskmaster may take.
    fileprivate var asksTaskmaster: Bool {
        !lead.leftToOwner && ([lead].filter { $0.state == .blocked } + waitingMates).contains { !panelAnswers($0).isEmpty }
    }
}

extension PanelBuckets {
    /// The figure sits with its choice, then with the question it decides, then on the first card that asks
    /// and is not left to its owner, else on the first agent's card. None while it is off.
    public func taskmasterSeat(_ taskmaster: PanelTaskmaster?) -> String? {
        guard let taskmaster, taskmaster.on else { return nil }
        if let choice = taskmaster.choice, let chosen = card(holding: choice.session) { return chosen.id }
        let agents = sections.flatMap(\.cards).filter { $0.lead.state != nil }
        let deciding = taskmaster.deciding.flatMap { card(holding: $0) }
        return (deciding ?? agents.first(where: \.asksTaskmaster) ?? agents.first)?.id
    }
}
