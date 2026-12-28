// ABOUTME: The Details page over a session's tray: its model, effort, cost, lines, time and the rest that its card does not
// ABOUTME: say, what fills its context window, and its project's commits over twelve weeks.
import PhonePairing
import SwiftUI

struct PanelDetailsRows: View {
    let row: PanelRow
    let context: PanelContext
    let actions: PanelActions

    private var ink: PanelInk { context.ink }
    private var percent: String? { row.context.map { panelFigure($0) + "%" } }

    var body: some View {
        Section {
            ForEach(row.details(now: context.now), id: \.name) { detail in line(detail.name, detail.value) }
            if let colour = row.facts.colour {
                LabeledContent {
                    HStack(spacing: 6) {
                        RoundedRectangle(cornerRadius: 3).fill(ink.session(colour)).frame(width: 12, height: 12)
                        Text(colour.rawValue.capitalized).foregroundStyle(ink.dim)
                    }
                } label: { Text("Colour").foregroundStyle(ink.fg) }
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("details.line")
            }
            if let percent, !row.contextReadable { line("Context", percent) }
        }
        .listRowBackground(ink.card)
        if row.contextReadable, let session = PanelSessionID(row.sessionID) {
            Section {
                if let reading = actions.contexts[row.sessionID] {
                    PanelContextBlock(reading: reading, now: context.now, ink: ink, heads: false)
                }
                if actions.contexts[row.sessionID] != .reading {
                    Button(actions.contexts[row.sessionID] == nil ? "Read what fills it" : "Read it again") {
                        actions.readContext(session, subject: row.label)
                    }
                    .foregroundStyle(ink.fg)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("details.readContext")
                }
            } header: {
                Text(["Context", percent].compactMap { $0 }.joined(separator: " "))
            } footer: {
                Text("The Mac reads it with a fork of the conversation.")
            }
            .listRowBackground(ink.card)
        }
        if let commits = row.facts.commits {
            Section("Commits, 12 weeks") { PanelCommitSquares(commits: commits, now: context.now, ink: ink) }
                .listRowBackground(ink.card)
        }
    }

    private func line(_ name: String, _ value: String) -> some View {
        LabeledContent {
            Text(verbatim: value).foregroundStyle(ink.dim).multilineTextAlignment(.trailing).textSelection(.enabled)
        } label: { Text(name).foregroundStyle(ink.fg) }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("details.line")
    }
}

/// A square a day, darker for more commits, a column a week from Sunday.
private struct PanelCommitSquares: View {
    let commits: [Int]
    let now: Double
    let ink: PanelInk

    var body: some View {
        let grid = PanelCommitGrid(commits, today: Date(timeIntervalSince1970: now), calendar: .current)
        HStack(spacing: 4) {
            ForEach(Array(grid.weeks.enumerated()), id: \.offset) { _, week in
                VStack(spacing: 4) {
                    ForEach(Array(week.enumerated()), id: \.offset) { _, count in
                        RoundedRectangle(cornerRadius: 4).fill(shade(count)).aspectRatio(1, contentMode: .fit)
                    }
                }
            }
        }
        .padding(.vertical, 6)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(PanelWords.counted(grid.total, "commit"))
        .accessibilityIdentifier("details.commits")
    }

    private func shade(_ count: Int?) -> Color {
        guard let count else { return .clear }
        return switch PanelCommitGrid.level(count) {
        case 0: ink.dim.opacity(0.14)
        case 1: ink.lit.opacity(0.35)
        case 2: ink.lit.opacity(0.6)
        case 3: ink.lit.opacity(0.82)
        default: ink.lit
        }
    }
}
