// ABOUTME: What a session has under way beside its turn, as its card and its tray show it: the card's quiet line of
// ABOUTME: counts, its alarm chips and its worktree line, and the tray's rows, each opening a page of its own.
import PhonePairing
import SwiftUI
import UIKit

// MARK: - On the card

/// The card's quiet line: how many tasks are open, commands running and prompts scheduled.
struct PanelWorkLine: View {
    let counts: [PanelWorkCount]
    let ink: PanelInk
    @Environment(\.panelScale) private var scale

    var body: some View {
        panelChipLayout(spacing: px(5), scale: scale).callAsFunction {
            ForEach(Array(counts.enumerated()), id: \.offset) { index, count in
                if scale > 1, index > 0 { PanelFlowDot(size: 10, mono: true, ink: ink.dim, faint: true) }
                FactChip(glyph: count.glyph, glyphInk: ink.dim, text: count.words, ink: ink.dim, first: index == 0 || scale > 1)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(count.spoken)
            }
        }
        .panelLine(10, alignment: .leading)
    }
}

extension PanelWorkCount {
    var glyph: PanelMark.Glyph {
        switch self {
        case .tasks: PanelMark.tasks
        case .commands: PanelMark.shells
        case .scheduled: PanelMark.clock
        }
    }
}

/// What is heavy about the session, in one word on the warning tint.
struct PanelAlarmChip: View {
    let alarm: PanelAlarm
    let ink: PanelInk

    var body: some View {
        Text(alarm.word)
            .panelFont(10, .semibold, mono: true)
            .foregroundStyle(ink.warn)
            .padding(.horizontal, px(5))
            .padding(.vertical, px(2))
            .background(ink.sevWarn.opacity(0.2), in: .rect(cornerRadius: px(5)))
            // The facts line is shorter than the chip: the chip keeps its height and lets the line keep its own.
            .padding(.vertical, px(-4))
            .fixedSize()
            .accessibilityLabel(alarm.spoken)
    }
}

/// Whose worktree the card's session runs in, by the fork mark.
struct PanelWorktreeLine: View {
    let session: String
    let ink: PanelInk

    var body: some View {
        HStack(spacing: px(6)) {
            Mark(glyph: PanelMark.fork, size: 11, ink: ink.worktree)
            Text("worktree of \(session)").panelFont(11).foregroundStyle(ink.dim).panelLineLimit(1)
        }
        .panelLine(14.3, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

/// Whom the card's session is linked with, by the link mark.
struct PanelLinkedLine: View {
    let session: String
    let ink: PanelInk

    var body: some View {
        HStack(spacing: px(6)) {
            Mark(glyph: PanelMark.link, size: 11, ink: ink.dim)
            Text("linked with \(session)").panelFont(11).foregroundStyle(ink.dim).panelLineLimit(1)
        }
        .panelLine(14.3, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

/// The command a plain terminal runs now, behind moving dots.
struct PanelJobLine: View {
    let command: String
    let ink: PanelInk
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        HStack(spacing: px(6)) {
            Image(systemName: "ellipsis")
                .symbolEffect(.variableColor.iterative, options: .repeating, isActive: !still)
                .panelFont(11, .bold)
                .accessibilityHidden(true)
            Text(verbatim: command).panelFont(10, mono: true).panelLineLimit(1)
        }
        .foregroundStyle(ink.dim)
        .panelLine(14.3, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("running \(command)")
    }
}

/// The finished subagents a card counts instead of listing.
struct PanelFinishedLine: View {
    let count: Int
    let ink: PanelInk
    @Environment(\.panelScale) private var scale

    var body: some View {
        HStack(spacing: px(6)) {
            Mark(glyph: PanelMark.check, size: 9, ink: ink.lit).frame(width: px(8) * scale)
            Text("\(count) finished").panelFont(11).foregroundStyle(ink.dim)
        }
        .padding(.leading, px(28.5))
        .padding(.vertical, px(3))
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(count) finished subagents")
    }
}

// MARK: - In the tray

/// A row of the tray's list of what a session has under way, and the page it opens.
enum PanelWorkTopic: Hashable, Identifiable {
    case tasks, commands, scheduled, details
    /// By the alarm's title: its figure moves while the page is open.
    case alarm(String)

    var id: Self { self }
}

/// The tray's rows: tasks, commands, scheduled prompts and what is heavy, each opening its page, then a cache gone cold
/// and the way to the session's details.
struct PanelWorkRows: View {
    let row: PanelRow
    let context: PanelContext
    let actions: PanelActions
    @State private var opened: PanelWorkTopic?

    private struct Entry: Identifiable {
        /// Nil for a row that says all it has to.
        let topic: PanelWorkTopic?
        let symbol: String
        let title: String
        let figure: String
        var id: String { title }
    }

    private var entries: [Entry] {
        let settings = context.settings
        var entries: [Entry] = []
        for count in row.workCounts(settings) {
            switch count {
            case .tasks:
                entries.append(Entry(topic: .tasks, symbol: "checklist", title: "Tasks", figure: row.tasksFigure(settings)))
            case let .commands(running):
                entries.append(Entry(topic: .commands, symbol: "terminal", title: "Commands", figure: "\(running) running"))
            case .scheduled:
                entries.append(Entry(topic: .scheduled, symbol: "clock", title: "Scheduled",
                                     figure: row.scheduledFigure(now: context.now)))
            }
        }
        for alarm in row.work.alarms {
            entries.append(Entry(topic: .alarm(alarm.title), symbol: alarm.symbol, title: alarm.title, figure: alarm.figure))
        }
        if let cold = row.work.cache?.cold(now: context.now) {
            entries.append(Entry(topic: nil, symbol: "snowflake", title: "Cache", figure: cold))
        }
        if !row.details(now: context.now).isEmpty {
            entries.append(Entry(topic: .details, symbol: "info.circle", title: "Details",
                                 figure: row.detailsFigure(now: context.now)))
        }
        return entries
    }

    var body: some View {
        let entries = entries
        // An open page keeps the list it hangs from: its last entry can end while it is read.
        if !entries.isEmpty || opened != nil {
            VStack(spacing: 0) {
                ForEach(entries) { entry in
                    Group {
                        if let topic = entry.topic {
                            Button { opened = topic } label: { line(entry) }.buttonStyle(.plain)
                        } else {
                            line(entry)
                        }
                    }
                    .overlay(alignment: .top) {
                        if entry.id != entries.first?.id { Divider().padding(.leading, 44) }
                    }
                    .accessibilityIdentifier("tray.work")
                }
            }
            .background(context.ink.card, in: .rect(cornerRadius: 16))
            .sheet(item: $opened) { PanelWorkPage(topic: $0, row: row, context: context, actions: actions) }
        }
    }

    private func line(_ entry: Entry) -> some View {
        HStack(spacing: 10) {
            Image(systemName: entry.symbol).font(.system(size: 16)).foregroundStyle(context.ink.dim).frame(width: 20)
                .accessibilityHidden(true)
            Text(entry.title).font(.subheadline).foregroundStyle(context.ink.fg)
            Spacer(minLength: 8)
            Text(verbatim: entry.figure).font(.footnote).foregroundStyle(context.ink.dim).lineLimit(1)
            if entry.topic != nil {
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(context.ink.dim)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 14)
        .frame(maxWidth: .infinity, minHeight: 46)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

private extension PanelAlarm {
    var symbol: String {
        switch self {
        case .cpu: "cpu"
        case .memory: "memorychip"
        case .disk: "internaldrive"
        }
    }
}

/// One page of a session, over its tray: its tasks, its commands, its scheduled prompts, an alarm, or its details.
struct PanelWorkPage: View {
    let topic: PanelWorkTopic
    let row: PanelRow
    let context: PanelContext
    let actions: PanelActions

    private var ink: PanelInk { context.ink }

    var body: some View {
        PanelPage(title: title, ink: ink) {
            switch topic {
            case .tasks: tasks
            case .commands: commands
            case .scheduled: scheduled
            case let .alarm(name): alarm(name)
            case .details: PanelDetailsRows(row: row, context: context, actions: actions)
            }
        }
    }

    private var title: String {
        switch topic {
        case .tasks: "Tasks"
        case .commands: "Commands"
        case .scheduled: "Scheduled"
        case .details: "Details"
        case let .alarm(name): name
        }
    }

    @ViewBuilder private var tasks: some View {
        let open = row.openTasks(context.settings)
        Section {
            ForEach(open, id: \.id) { task in
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Image(systemName: task.started ? "square.inset.filled" : "square")
                        .foregroundStyle(task.started ? ink.lit : ink.dim)
                        .accessibilityLabel(task.started ? "Started" : "Open")
                    Text(verbatim: task.words).foregroundStyle(ink.fg)
                }
                .accessibilityElement(children: .combine)
            }
            if open.isEmpty { gone("No task is open now.") }
        } footer: {
            if row.work.tasksDone > 0 { Text("\(row.work.tasksDone) done") }
        }
        .listRowBackground(ink.card)
    }

    @ViewBuilder private var commands: some View {
        let running = row.runningCommands(context.settings)
        ForEach(Array(running.enumerated()), id: \.offset) { _, shell in
            HStack(alignment: .top, spacing: 8) {
                Text(verbatim: shell.command).font(.callout.monospaced()).foregroundStyle(ink.fg)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                Button { UIPasteboard.general.string = shell.command } label: {
                    Image(systemName: "doc.on.doc").foregroundStyle(ink.dim).frame(width: 44, height: 44).contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Copy \(shell.label)")
            }
        }
        .listRowBackground(ink.card)
        if running.isEmpty { gone("No command runs now.").listRowBackground(ink.card) }
    }

    @ViewBuilder private var scheduled: some View {
        ForEach(row.work.crons, id: \.id) { cron in
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: cron.prompt).foregroundStyle(ink.fg)
                Text(verbatim: cron.when).font(.footnote).foregroundStyle(ink.dim)
            }
            .accessibilityElement(children: .combine)
        }
        .listRowBackground(ink.card)
        if row.work.crons.isEmpty { gone("No prompt is scheduled now.").listRowBackground(ink.card) }
    }

    @ViewBuilder private func alarm(_ name: String) -> some View {
        if let alarm = row.work.alarms.first(where: { $0.title == name }) {
            Section {
                if case let .disk(use) = alarm {
                    ForEach(Array(use.places.enumerated()), id: \.offset) { _, place in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: place.name).foregroundStyle(ink.fg)
                                Text(verbatim: place.parent).font(.footnote).foregroundStyle(ink.dim).truncationMode(.middle)
                            }
                            .lineLimit(1)
                            Spacer(minLength: 8)
                            Text(PanelWords.gigabytes(place.gigabytes)).monospacedDigit().foregroundStyle(ink.dim)
                        }
                        .accessibilityElement(children: .combine)
                    }
                    if use.restGigabytes > 0 {
                        LabeledContent("In smaller folders and files", value: PanelWords.gigabytes(use.restGigabytes))
                            .foregroundStyle(ink.dim)
                    }
                }
            } header: {
                Text(verbatim: alarm.sentence).font(.body).foregroundStyle(ink.fg).textCase(nil)
            }
            .listRowBackground(ink.card)
        } else {
            gone("It is no longer heavy.").listRowBackground(ink.card)
        }
    }

    private func gone(_ words: String) -> some View { Text(words).foregroundStyle(ink.dim) }
}

/// A page of rows over the list or a tray, half the screen tall until it is drawn up.
struct PanelPage<Rows: View>: View {
    let title: String
    let ink: PanelInk
    @ViewBuilder let rows: Rows
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List { rows }
                .scrollContentBackground(.hidden)
                .navigationTitle(title)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Close", systemImage: "xmark") { dismiss() }.accessibilityIdentifier("page.close")
                    }
                }
        }
        .tint(ink.fg)
        .presentationDetents([.medium, .large])
        .presentationBackground(ink.bg)
    }
}
