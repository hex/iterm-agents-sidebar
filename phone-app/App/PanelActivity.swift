// ABOUTME: The activity of the Mac's last seven days on the phone: the week's tokens, each day's prompts, tokens, lines and
// ABOUTME: pull requests, then each project's tokens and sessions, read from the Mac when it opens.
import PhonePairing
import SwiftUI

struct PanelActivityView: View {
    let actions: PanelActions
    /// Whether the tokens count cache reads is a setting of the Mac's, so its panel shows the same figures.
    let store: PanelSettingsStore
    @State private var report: PanelActivityWeek?
    @State private var unreadable = false
    @State private var failed = false

    var body: some View {
        List {
            if let report {
                let withCache = store.isOn(.activityCache)
                Section {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(report.summary(withCache: withCache)).font(.headline)
                        if let split = report.split(withCache: withCache) {
                            Text(split).font(.footnote).foregroundStyle(.secondary)
                        }
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("activity.week")
                    Picker("Tokens", selection: Binding(get: { withCache }, set: {
                        store.save(.toggle(.activityCache, $0), label: "Tokens")
                    })) {
                        Text("Uncached").tag(false)
                        Text("+ cache").tag(true)
                    }
                    .pickerStyle(.segmented)
                    .accessibilityIdentifier("activity.cache")
                }
                Section("Days") {
                    ForEach(Array(report.days.enumerated()), id: \.offset) { _, day in
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(day.date)
                                Spacer(minLength: 8)
                                Text(PanelWords.short(day.claude.count(withCache: withCache) + day.codex.count(withCache: withCache)))
                                    .accessibilityLabel("\(PanelWords.short(day.claude.count(withCache: withCache) + day.codex.count(withCache: withCache))) tokens")
                            }
                            .monospacedDigit()
                            Text(words(day)).font(.footnote).foregroundStyle(.secondary)
                        }
                        .frame(minHeight: 44, alignment: .leading)
                        .accessibilityElement(children: .combine)
                        .accessibilityIdentifier("activity.day")
                    }
                }
                Section("Projects") {
                    if report.projects.isEmpty { Text("No project had a session this week.").foregroundStyle(.secondary) }
                    ForEach(Array(report.projects(withCache: withCache).enumerated()), id: \.offset) { _, project in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(project.path.map { ($0 as NSString).lastPathComponent } ?? "No folder")
                                Text("\(project.sessions) sessions · \(project.pullRequests) PRs")
                                    .font(.footnote).foregroundStyle(.secondary)
                            }
                            Spacer(minLength: 8)
                            Text(PanelWords.short(project.tokens.count(withCache: withCache)))
                        }
                        .monospacedDigit()
                        .frame(minHeight: 44)
                        .accessibilityElement(children: .combine)
                    }
                }
            } else if unreadable {
                Text("The phone can't read the report the Mac sent.").foregroundStyle(.secondary)
            } else if failed {
                Text("The phone could not read the Mac's activity.").foregroundStyle(.secondary)
                panelSheetButton("Read it again", action: load)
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
