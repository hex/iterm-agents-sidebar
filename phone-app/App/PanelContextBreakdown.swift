// ABOUTME: A context read on the phone: the breakdown the Mac answered (used of the window, then each category's tokens,
// ABOUTME: which opens to its items), the read under way, or a breakdown the phone cannot read.
import PhonePairing
import SwiftUI

enum PanelContextReading: Equatable {
    case reading
    /// With when it was read, epoch seconds.
    case read(PanelContextBreakdown, at: Double)
    /// The Mac answered with a breakdown the phone cannot read.
    case unreadable
}

/// A token count, in thousands from 1,000 and millions from 1,000,000: 3,100 as 3.1k, 200,000 as 200k, 1,000,000 as 1M.
func panelTokens(_ count: Int) -> String {
    guard count >= 1000 else { return String(count) }
    if count >= 1_000_000 { return PanelWords.short(count) }
    let thousands = Double(count) / 1000
    return thousands >= 100 || thousands == thousands.rounded() ? "\(Int(thousands.rounded()))k"
        : String(format: "%.1fk", thousands)
}

/// The card's context read, in its tray and on its Details page, which heads it itself.
struct PanelContextBlock: View {
    let reading: PanelContextReading
    let now: Double
    let ink: PanelInk
    var heads = true
    /// The categories whose items are open, by name.
    @State private var open: Set<String> = []

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if heads {
                Text("CONTEXT").panelFont(10, .bold).tracking(px(0.5)).foregroundStyle(ink.dim)
                    .accessibilityAddTraits(.isHeader)
            }
            switch reading {
            case .reading:
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Reading on the Mac…").font(.footnote).foregroundStyle(ink.dim)
                }
                .frame(minHeight: 44)
            case .unreadable:
                Text("The phone can't read the breakdown the Mac sent.").font(.footnote).foregroundStyle(ink.dim)
            case let .read(breakdown, at):
                Text("\(panelTokens(breakdown.used)) of \(panelTokens(breakdown.window)) tokens")
                    .font(.subheadline.weight(.semibold)).foregroundStyle(ink.fg)
                    .accessibilityIdentifier("tray.context.used")
                bar(breakdown)
                ForEach(breakdown.loaded, id: \.name) { category($0, inBar: true) }
                if breakdown.keptFree > 0 {
                    Text("\(panelTokens(breakdown.keptFree)) kept free for compaction").font(.footnote).foregroundStyle(ink.dim)
                }
                if !breakdown.onUse.isEmpty {
                    Text("Loaded on use, not counted").font(.footnote).foregroundStyle(ink.dim).padding(.top, 4)
                        .accessibilityAddTraits(.isHeader)
                    ForEach(breakdown.onUse, id: \.name) { category($0, inBar: false) }
                }
                Text("Read \(PanelWords.forHumans(now - at)) ago. All but Messages is what a new session here would load.")
                    .font(.footnote).foregroundStyle(ink.dim).padding(.top, 4)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("tray.context.age")
            }
        }
        .padding(.top, heads ? 8 : 0)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("tray.context")
    }

    /// The whole window as one bar: a colour for each part of what fills it, then what is kept free for compaction.
    private func bar(_ breakdown: PanelContextBreakdown) -> some View {
        GeometryReader { proxy in
            HStack(spacing: 0) {
                ForEach(breakdown.groups, id: \.group) { part in
                    ink.context(part.group).frame(width: width(part.tokens, of: breakdown, in: proxy.size.width))
                }
                ink.fg.opacity(0.22).frame(width: width(breakdown.keptFree, of: breakdown, in: proxy.size.width))
                Spacer(minLength: 0)
            }
        }
        .frame(height: 12)
        .background(ink.fg.opacity(0.1))
        .clipShape(.rect(cornerRadius: 4))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(breakdown.groups.map { "\($0.group.rawValue) \(panelTokens($0.tokens))" }.joined(separator: ", "))
    }

    private func width(_ tokens: Int, of breakdown: PanelContextBreakdown, in whole: CGFloat) -> CGFloat {
        whole * min(1, CGFloat(tokens) / CGFloat(max(breakdown.window, 1)))
    }

    /// A category's row, with the colour of its part when the bar holds it; one with items opens to them.
    @ViewBuilder private func category(_ category: PanelContextBreakdown.Category, inBar: Bool) -> some View {
        if let items = category.items {
            let isOpen = open.contains(category.name)
            Button { open.formSymmetricDifference([category.name]) } label: {
                line(category, inBar: inBar, chevron: isOpen ? "chevron.down" : "chevron.right").frame(minHeight: 44).contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityValue(isOpen ? "Open" : "Closed")
            .accessibilityIdentifier("tray.context.category")
            if isOpen { contents(items) }
        } else {
            line(category, inBar: inBar, chevron: nil)
        }
    }

    private func line(_ category: PanelContextBreakdown.Category, inBar: Bool, chevron: String?) -> some View {
        HStack(spacing: 6) {
            if inBar { RoundedRectangle(cornerRadius: 2).fill(ink.context(category.group)).frame(width: 9, height: 9) }
            Text(category.name).foregroundStyle(ink.fg)
            if let chevron { Image(systemName: chevron).font(.caption2.weight(.semibold)).foregroundStyle(ink.dim) }
            Spacer(minLength: 8)
            Text(panelTokens(category.tokens)).monospacedDigit().foregroundStyle(ink.dim)
        }
        .font(.footnote)
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private func contents(_ items: PanelContextBreakdown.Items) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            switch items {
            case let .unreadable(why):
                Text(verbatim: why)
            case let .listed(all):
                let (shown, rest) = all.shown(panelTokens)
                ForEach(Array(shown.enumerated()), id: \.offset) { _, item in
                    HStack {
                        Text(verbatim: item.name + (item.tools.map { " · \(PanelWords.counted($0, "tool"))" } ?? ""))
                            .lineLimit(1).truncationMode(.middle)
                        Spacer(minLength: 8)
                        Text(item.tokens.map(panelTokens) ?? item.below.map { "<\($0)" } ?? "").monospacedDigit()
                    }
                    .accessibilityElement(children: .combine)
                }
                if let rest { Text(rest) }
            }
        }
        .font(.caption).foregroundStyle(ink.dim)
        .padding(.leading, 12)
    }
}
