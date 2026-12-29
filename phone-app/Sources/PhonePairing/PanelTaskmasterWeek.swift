// ABOUTME: The taskmaster's recent decisions as the Mac groups them by folder.
// ABOUTME: A folder can still have a live card when the pane that took an answer has gone.
import Foundation

/// The decisions the Mac read over the last days and how many lines it could not read.
public struct PanelTaskmasterWeek: Equatable, Sendable {
    public let days: Int
    public let unread: Int
    public let sessions: [Session]

    /// A folder in the record and the card that represents it now, when there is one.
    public struct Session: Equatable, Sendable {
        public let folder: String?
        public let pane: PanelSessionID?
        public let decisions: [Decision]
    }

    /// Typing means the Mac recorded the choice but has no final outcome for it.
    public enum Outcome: String, Equatable, Sendable {
        case answered, left, typing
    }

    /// Only the pane that took this answer can go back on it.
    public struct Decision: Equatable, Sendable {
        public let id: String
        public let at: Double
        public let outcome: Outcome
        public let code: String?
        public let reason: String?
        public let pane: PanelSessionID?
        public let questions: [Question]
    }

    /// A question left to the owner may never have reached the model.
    public struct Question: Equatable, Sendable {
        public let question: String
        public let option: String?
        public let sure: Int?
        public let reason: String?
        /// The sentence of the owner's extra prompt that allowed the answer.
        public let rule: String?

        init(question: String, option: String?, sure: Int?, reason: String?, rule: String? = nil) {
            self.question = question
            self.option = option
            self.sure = sure
            self.reason = reason
            self.rule = rule
        }
    }

    @Sendable static func read(_ fields: [String: Any]) throws(PanelAnswerProblem) -> Self {
        guard let days = fields["days"].flatMap(strictInt), days > 0,
              let unread = fields["unread"].flatMap(strictInt), unread >= 0,
              let sessions = fields["sessions"] as? [[String: Any]] else {
            throw .unexpectedFields(fields.keys.sorted())
        }
        return Self(days: days, unread: unread, sessions: try sessions.map(session))
    }

    private static func session(_ row: [String: Any]) throws(PanelAnswerProblem) -> Session {
        guard let decisions = row["decisions"] as? [[String: Any]] else {
            throw .unexpectedFields(row.keys.sorted())
        }
        return Session(folder: try nullableText("folder", row), pane: try pane(row),
                       decisions: try decisions.map(decision))
    }

    private static func decision(_ row: [String: Any]) throws(PanelAnswerProblem) -> Decision {
        guard let id = row["id"] as? String, !id.isEmpty,
              let at = row["at"].flatMap(strictDouble), at.isFinite,
              let name = row["outcome"] as? String, let outcome = Outcome(rawValue: name),
              let questions = row["questions"] as? [[String: Any]] else {
            throw .unexpectedFields(row.keys.sorted())
        }
        let code = try nullableText("code", row)
        let reason = try nullableText("reason", row)
        let target = try pane(row)
        guard (code != nil) == (outcome == .left), (reason != nil) == (outcome == .left),
              target == nil || outcome == .answered else { throw .unexpectedFields(row.keys.sorted()) }
        return Decision(id: id, at: at, outcome: outcome, code: code, reason: reason, pane: target,
                        questions: try questions.map(question))
    }

    private static func question(_ row: [String: Any]) throws(PanelAnswerProblem) -> Question {
        let sure = row["sure"].flatMap(strictInt)
        guard let text = row["question"] as? String,
              row["option"] == nil || row["option"] is String,
              row["reason"] == nil || row["reason"] is String,
              row["rule"] == nil || row["rule"] is String,
              row["sure"] == nil || (0...100).contains(sure ?? -1) else {
            throw .unexpectedFields(row.keys.sorted())
        }
        return Question(question: text, option: row["option"] as? String, sure: sure, reason: row["reason"] as? String,
                        rule: row["rule"] as? String)
    }

    private static func pane(_ row: [String: Any]) throws(PanelAnswerProblem) -> PanelSessionID? {
        guard let text = try nullableText("pane", row) else { return nil }
        guard let id = PanelSessionID(text) else { throw .unexpectedFields(row.keys.sorted()) }
        return id
    }

    /// A nullable field is always present, even when the Mac has no value for it.
    private static func nullableText(_ key: String, _ row: [String: Any]) throws(PanelAnswerProblem) -> String? {
        switch row[key] {
        case let text as String: return text
        case is NSNull: return nil
        default: throw .unexpectedFields(row.keys.sorted())
        }
    }
}
