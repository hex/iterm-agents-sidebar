// ABOUTME: The facts a session menu shows from its card's row: the last report with its age, what it does and how far
// ABOUTME: along, then the branch, model and context strip.
import PhonePairing
import SwiftUI

/// The last report with its age trailing, followed by task progress when available.
struct PanelReportBody: View {
    let report: PanelTrayReport
    let ink: PanelInk

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                Text(report.activity).font(.body).foregroundStyle(ink.fg)
                Spacer(minLength: 8)
                if let age = report.age { Text(age).font(.footnote).foregroundStyle(ink.dim).fixedSize() }
            }
            if let percent = report.percent { progress(percent) }
        }
        .accessibilityElement(children: .combine)
    }

    /// The task's progress: a bar with no count, as the card draws it.
    private func progress(_ percent: Int) -> some View {
        GeometryReader { proxy in
            Capsule().fill(ink.rule)
                .overlay(alignment: .leading) {
                    Capsule().fill(ink.dim).frame(width: proxy.size.width * CGFloat(min(max(percent, 0), 100)) / 100)
                }
        }
        .frame(height: 4)
        .accessibilityLabel("\(percent)% done")
    }

}

/// Available facts under the sender, stacked at accessibility sizes.
struct PanelTrayFactsBlock: View {
    let cells: [PanelTrayFact]
    let ink: PanelInk
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let stacked = typeSize.isAccessibilitySize
        let layout = stacked ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2))
            : AnyLayout(HStackLayout(spacing: 4))
        return layout {
            ForEach(Array(cells.enumerated()), id: \.offset) { index, cell in
                if index > 0, !stacked { Text("·") }
                // The branch takes the room the others leave, and gives up its middle first.
                value(cell).layoutPriority(cell.isBranch ? 0 : 1)
                    .accessibilityLabel(cell.title).accessibilityValue(spoken(cell))
            }
        }
        .font(.subheadline).foregroundStyle(ink.dim)
    }

    private func spoken(_ cell: PanelTrayFact) -> String {
        switch cell {
        case let .host(name), let .branch(name), let .model(name): name
        case let .context(used): panelFigure(used) + "%"
        }
    }

    @ViewBuilder private func value(_ cell: PanelTrayFact) -> some View {
        switch cell {
        case let .branch(name):
            Text(name).lineLimit(1).truncationMode(.middle)
        case let .host(name), let .model(name):
            Text(name).lineLimit(1).fixedSize()
        case let .context(used):
            HStack(spacing: 6) {
                ZStack {
                    Circle().stroke(ink.rule, lineWidth: 2.5)
                    Circle().trim(from: 0, to: min(max(used, 0), 100) / 100)
                        .stroke(ink.dim, style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                }
                .frame(width: 13, height: 13)
                .accessibilityHidden(true)
                Text(panelFigure(used) + "%").monospacedDigit().fixedSize()
            }
        }
    }
}

extension PanelTrayFact {
    var title: String {
        switch self {
        case .host: "Runs on"
        case .branch: "Branch"
        case .model: "Model"
        case .context: "Context"
        }
    }

    var isBranch: Bool {
        if case .branch = self { true } else { false }
    }
}
