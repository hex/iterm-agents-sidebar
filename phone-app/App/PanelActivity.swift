// ABOUTME: The activity of the Mac's last seven days on the phone: the week's prompts and tokens, a bar for each day that a
// ABOUTME: tap shows alone, then what each project took and did, read from the Mac when it opens.
import PhonePairing
import SwiftUI

struct PanelActivityView: View {
    let actions: PanelActions
    /// Whether the tokens count cache reads is a setting of the Mac's, so its panel shows the same figures.
    let store: PanelSettingsStore
    @State private var report: PanelActivityWeek?
    @State private var unreadable = false
    @State private var failed = false
    /// The day shown alone, by its index in the week; nil for the week.
    @State private var day: Int?
    /// Whether the projects past the first rows are listed too.
    @State private var listsAll = false

    var body: some View {
        List {
            if let report {
                let span = report.span(day: day, withCache: store.isOn(.activityCache))
                Section { figures(report, span) }
                if span.tokens == 0, span.prompts == 0 {
                    Section { nothing(report) }
                }
                if !span.projects.isEmpty || !span.scratch.isEmpty {
                    Section("Projects") { projects(span) }
                }
                if report.unreadLogs > 0 {
                    Section {} footer: {
                        Text("\(PanelWords.counted(report.unreadLogs, "log")) not counted in full").font(.footnote)
                            .accessibilityIdentifier("activity.unread")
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

    // MARK: The week

    private func figures(_ report: PanelActivityWeek, _ span: PanelActivitySpan) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("\(day.map { name(report.days[$0].date, long: true) } ?? PanelWords.counted(report.days.count, "day")) · \(span.words)")
                .font(.headline)
                .accessibilityIdentifier("activity.week")
            Picker("Tokens", selection: Binding(get: { store.isOn(.activityCache) }, set: {
                store.save(.toggle(.activityCache, $0), label: "Tokens")
            })) {
                Text("Uncached").tag(false)
                Text("+ cache").tag(true)
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("activity.cache")
            if span.claude > 0, span.codex > 0 { split(span) }
            bars(report)
        }
        .padding(.vertical, 4)
    }

    /// Whose the tokens are, the larger share first.
    private func split(_ span: PanelActivitySpan) -> some View {
        let shares = [("Claude", span.claude, PanelInk.claude), ("Codex", span.codex, PanelInk.openai)]
        let ordered = span.claude >= span.codex ? shares : shares.reversed()
        return HStack(spacing: 8) {
            Text("\(ordered[0].0) \(PanelWords.short(ordered[0].1))").fontWeight(.semibold)
            GeometryReader { proxy in
                HStack(spacing: 2) {
                    Capsule().fill(ordered[0].2)
                        .frame(width: max(0, proxy.size.width - 2) * CGFloat(ordered[0].1) / CGFloat(span.tokens))
                    Capsule().fill(ordered[1].2)
                }
            }
            .frame(height: 7)
            .accessibilityHidden(true)
            Text("\(ordered[1].0) \(PanelWords.short(ordered[1].1))").fontWeight(.semibold)
        }
        .font(.footnote)
        .monospacedDigit()
        .accessibilityElement(children: .combine)
    }

    /// A bar a day; the last, today's, is darker while no day is picked. Seven columns hold their figures up to the
    /// largest text size below the accessibility ones; a tap on a day shows its figure in the line above at any size.
    private func bars(_ report: PanelActivityWeek) -> some View {
        let counts = report.days.map { $0.tokens(withCache: store.isOn(.activityCache)) }
        let most = max(counts.max() ?? 0, 1)
        return HStack(alignment: .bottom, spacing: 0) {
            ForEach(Array(report.days.enumerated()), id: \.offset) { index, shown in
                Button { day = day == index ? nil : index } label: {
                    VStack(spacing: 1) {
                        RoundedRectangle(cornerRadius: 5)
                            .fill(day == index ? AnyShapeStyle(Color.panelOrange)
                                  : AnyShapeStyle(.secondary.opacity(day == nil && index == report.days.count - 1 ? 1 : 0.45)))
                            .frame(height: max(3, 96 * CGFloat(counts[index]) / CGFloat(most)))
                            .frame(height: 96, alignment: .bottom)
                            .padding(.horizontal, 3.5)
                            .padding(.bottom, 4)
                        Text(PanelWords.short(counts[index])).fontWeight(.semibold)
                        Text(name(shown.date)).foregroundStyle(day == index ? .primary : .secondary)
                    }
                    .font(.caption)
                    .monospacedDigit()
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .frame(maxWidth: .infinity)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(name(shown.date, long: true)), \(PanelWords.short(counts[index])) tokens")
                .accessibilityAddTraits(day == index ? .isSelected : [])
                .accessibilityIdentifier("activity.day")
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    @ViewBuilder private func nothing(_ report: PanelActivityWeek) -> some View {
        if let day {
            Text("Nothing on \(name(report.days[day].date, long: true)).").foregroundStyle(.secondary)
            panelSheetButton("Show the week") { self.day = nil }
        } else {
            Text("No prompts or tokens in Claude Code or Codex over the last 7 days.").foregroundStyle(.secondary)
        }
    }

    // MARK: Projects

    @ViewBuilder private func projects(_ span: PanelActivitySpan) -> some View {
        let listed = listsAll ? span.projects : Array(span.projects.prefix(PanelActivitySpan.rows))
        ForEach(Array(listed.enumerated()), id: \.offset) { _, project in
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("\(Text(verbatim: project.name.parents).foregroundStyle(.secondary))\(Text(verbatim: project.name.name))")
                        .lineLimit(1).truncationMode(.middle)
                    Text(project.facts.words).font(.footnote).foregroundStyle(.secondary)
                }
                Spacer(minLength: 8)
                Text(PanelWords.short(project.tokens))
            }
            .monospacedDigit()
            .frame(minHeight: 44)
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("activity.project")
        }
        if !listsAll, !span.rest.isEmpty {
            Button { listsAll = true } label: {
                rest("+\(PanelWords.counted(span.rest.count, "more project"))", span.rest).contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint("Lists them.")
            .accessibilityIdentifier("activity.more")
        }
        if !span.scratch.isEmpty { rest(PanelWords.counted(span.scratch.count, "scratch folder"), span.scratch) }
    }

    private func rest(_ words: String, _ projects: [PanelActivitySpan.Project]) -> some View {
        HStack {
            Text(words)
            Spacer(minLength: 8)
            Text(PanelWords.short(projects.reduce(0) { $0 + $1.tokens })).monospacedDigit()
        }
        .foregroundStyle(.secondary)
        .frame(minHeight: 44)
        .accessibilityElement(children: .combine)
    }

    /// A day of the report, "2026-12-23", as "Wed" or "Wed 23 Dec" in the phone's language.
    private func name(_ date: String, long: Bool = false) -> String {
        let parts = date.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, let noon = Calendar(identifier: .gregorian)
            .date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2], hour: 12)) else { return date }
        let style = Date.FormatStyle.dateTime.weekday(.abbreviated)
        return noon.formatted(long ? style.day().month(.abbreviated) : style)
    }

    private func load() {
        if let captured = actions.capturedActivity { return report = captured }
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
