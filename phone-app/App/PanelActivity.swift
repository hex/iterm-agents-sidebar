// ABOUTME: The activity of the Mac's last seven days on the phone: each day's prompts, conversations, lines and pull
// ABOUTME: requests from Claude Code and turns from Codex, then each project's sessions, read from the Mac when it opens.
import PhonePairing
import SwiftUI

/// What the phone shows of an activity report: `activity.report`'s days, each with its Claude Code rows summed and its
/// Codex turns, and its projects.
struct PanelActivityWeek: Equatable {
    struct Day: Equatable {
        let date: String
        let prompts: Int
        let conversations: Int
        let added: Int
        let removed: Int
        let pullRequests: Int
        let codexTurns: Int
    }

    struct Project: Equatable {
        /// Its folder; nil for the rows no folder holds.
        let path: String?
        let sessions: Int
        let pullRequests: Int
    }

    let days: [Day]
    let projects: [Project]

    /// The Mac's report; nil when a day or a project lacks a count the phone shows.
    init?(_ json: Data) {
        guard let report = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any],
              let days = report["days"] as? [[String: Any]], let projects = report["projects"] as? [[String: Any]]
        else { return nil }
        var readDays: [Day] = []
        for day in days {
            guard let date = day["date"] as? String, let claude = day["claude"] as? [[String: Any]],
                  let codex = day["codex"] as? [[String: Any]] else { return nil }
            var prompts = 0, conversations = 0, added = 0, removed = 0, pullRequests = 0, turns = 0
            for row in claude {
                guard let rowPrompts = count(row["prompts"]), let rowConversations = count(row["conversations"]),
                      let lines = row["lines"] as? [String: Any], let rowAdded = count(lines["added"]),
                      let rowRemoved = count(lines["removed"]), let rowPRs = count(row["prs"]) else { return nil }
                prompts += rowPrompts
                conversations += rowConversations
                added += rowAdded
                removed += rowRemoved
                pullRequests += rowPRs
            }
            for thread in codex {
                guard let threadTurns = count(thread["turns"]) else { return nil }
                turns += threadTurns
            }
            readDays.append(Day(date: date, prompts: prompts, conversations: conversations, added: added,
                                removed: removed, pullRequests: pullRequests, codexTurns: turns))
        }
        var readProjects: [Project] = []
        for project in projects {
            guard let sessions = count(project["sessions"]), let pullRequests = count(project["prs"]) else { return nil }
            readProjects.append(Project(path: project["project"] as? String, sessions: sessions,
                                        pullRequests: pullRequests))
        }
        self.days = readDays
        self.projects = readProjects
    }
}

/// A JSON number that is a whole count, never a boolean.
private func count(_ value: Any?) -> Int? {
    guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }
    return number as? Int
}

struct PanelActivityView: View {
    let actions: PanelActions
    @State private var report: PanelActivityWeek?
    @State private var unreadable = false
    @State private var failed = false

    var body: some View {
        List {
            if let report {
                Section("Days") {
                    ForEach(Array(report.days.enumerated()), id: \.offset) { _, day in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(day.date).monospacedDigit()
                            Text(words(day)).font(.footnote).foregroundStyle(.secondary)
                        }
                        .frame(minHeight: 44, alignment: .leading)
                        .accessibilityElement(children: .combine)
                        .accessibilityIdentifier("activity.day")
                    }
                }
                Section("Projects") {
                    if report.projects.isEmpty { Text("No project had a session this week.").foregroundStyle(.secondary) }
                    ForEach(Array(report.projects.enumerated()), id: \.offset) { _, project in
                        HStack {
                            Text(project.path.map { ($0 as NSString).lastPathComponent } ?? "No folder")
                            Spacer(minLength: 8)
                            Text("\(project.sessions) sessions · \(project.pullRequests) PRs")
                                .monospacedDigit().foregroundStyle(.secondary)
                        }
                        .frame(minHeight: 44)
                        .accessibilityElement(children: .combine)
                    }
                }
            } else if unreadable {
                Text("The phone can't read the report the Mac sent.").foregroundStyle(.secondary)
            } else if failed {
                Text("The phone could not read the Mac's activity.").foregroundStyle(.secondary)
                Button("Read it again", action: load).frame(minHeight: 44)
            } else {
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Reading seven days of activity on the Mac…").foregroundStyle(.secondary)
                }
                .frame(minHeight: 44)
            }
        }
        .navigationTitle("Activity")
        .task { load() }
    }

    private func words(_ day: PanelActivityWeek.Day) -> String {
        var parts = ["\(day.prompts) prompts in \(day.conversations) conversations",
                     "+\(day.added) −\(day.removed) lines", "\(day.pullRequests) PRs"]
        if day.codexTurns > 0 { parts.append("\(day.codexTurns) Codex turns") }
        return parts.joined(separator: " · ")
    }

    private func load() {
        failed = false
        var answered = false
        actions.send(.activity, subject: "Activity", action: "Read activity", quietWhenAccepted: true,
                     answered: { read in
                         answered = true
                         if let week = PanelActivityWeek(read.json) { report = week } else { unreadable = true }
                     },
                     ended: { if !answered { failed = true } })
    }
}
