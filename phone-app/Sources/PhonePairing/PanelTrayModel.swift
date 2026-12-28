// ABOUTME: The facts a session menu shows under the name and in the report,
// ABOUTME: all read from the card's own row.

/// One cell of a session menu's strip of facts.
public enum PanelTrayFact: Equatable, Sendable {
    /// The other machine it runs on.
    case host(String)
    case branch(String)
    case model(String)
    /// The share of the context window in use, 0 to 100.
    case context(Double)
}

/// The session's last report as its menu words it: how long ago, what it was doing and how far along.
public struct PanelTrayReport: Equatable, Sendable {
    /// "40s ago"; nil when the report carries no time.
    public let age: String?
    public let activity: String
    public let percent: Int?

    public init(age: String?, activity: String, percent: Int?) {
        self.age = age
        self.activity = activity
        self.percent = percent
    }
}

/// What a session menu shows about its card beyond the card's face. The strip shows branch and model whatever the
/// card's show_branch and show_model say, and a fact the row does not have takes no cell.
public struct PanelTrayFacts: Equatable, Sendable {
    /// Confirmed actions cannot be retried from a toast. Name the control to use again.
    public static func confirmAgain(_ action: String) -> String {
        let verb = action == "Close" || action == "/clear" ? "Confirm" : "Hold"
        return "\(verb) \(action) again to send it."
    }

    public let cells: [PanelTrayFact]
    /// An age or progress bar accompanies activity text and never appears alone.
    public let report: PanelTrayReport?

    public init(_ row: PanelRow, now: Double) {
        var cells: [PanelTrayFact] = []
        if let host = row.host { cells.append(.host(host)) }
        if let branch = row.branch { cells.append(.branch(branch)) }
        if let model = row.model { cells.append(.model(model)) }
        if let used = row.context { cells.append(.context(used)) }
        self.cells = cells
        guard let task = row.shownTask, let activity = task.activity, activity.contains(where: { !$0.isWhitespace }) else {
            report = nil
            return
        }
        let age = task.reportedAt.map { PanelWords.reportAge(since: $0, now: now) + " ago" }
        report = PanelTrayReport(age: age, activity: activity, percent: task.percent)
    }

    /// Who asks on a waiting card's menu, by its provider's mark: "Claude asks" or "Codex asks"; nil for an agent the
    /// panel has no mark for.
    public static func asker(_ row: PanelRow) -> String? {
        switch PanelProviderMark.of(row) {
        case .claude?: "Claude asks"
        case .openai?: "Codex asks"
        case .omp?: "omp asks"
        case nil: nil
        }
    }
}
