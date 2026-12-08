// ABOUTME: A context read on the phone: the breakdown the Mac answered (used of the window, then each category's
// ABOUTME: tokens, as page.html's details card lists them), the read under way, or a breakdown the phone cannot read.
import SwiftUI

/// What a context read gave: `context_usage.parse`'s used and window token counts and its categories, in order.
struct PanelContextBreakdown: Equatable {
    struct Category: Equatable {
        let name: String
        let tokens: Int
    }

    let used: Int
    let window: Int
    let categories: [Category]

    /// The Mac's breakdown; nil when it carries no whole used and window counts or a category without a name and a
    /// whole count.
    init?(_ json: Data) {
        guard let fields = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any],
              let used = whole(fields["used"]), let window = whole(fields["window"]),
              let listed = fields["categories"] as? [[String: Any]] else { return nil }
        var categories: [Category] = []
        for category in listed {
            guard let name = category["name"] as? String, let tokens = whole(category["tokens"]) else { return nil }
            categories.append(Category(name: name, tokens: tokens))
        }
        self.used = used
        self.window = window
        self.categories = categories
    }
}

/// A JSON number that is a whole count, never a boolean.
private func whole(_ value: Any?) -> Int? {
    guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }
    return number as? Int
}

enum PanelContextReading: Equatable {
    case reading
    case read(PanelContextBreakdown)
    /// The Mac answered with a breakdown the phone cannot read.
    case unreadable
}

/// A token count, in thousands from 1,000: 3,100 as 3.1k, 200,000 as 200k.
func panelTokens(_ count: Int) -> String {
    guard count >= 1000 else { return String(count) }
    let thousands = Double(count) / 1000
    return thousands >= 100 || thousands == thousands.rounded() ? "\(Int(thousands.rounded()))k"
        : String(format: "%.1fk", thousands)
}

/// The card's context read, under its tiles.
struct PanelContextBlock: View {
    let reading: PanelContextReading
    let ink: PanelInk

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("CONTEXT").panelFont(10, .bold).tracking(px(0.5)).foregroundStyle(ink.dim)
                .accessibilityAddTraits(.isHeader)
            switch reading {
            case .reading:
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Reading on the Mac…").font(.footnote).foregroundStyle(ink.dim)
                }
                .frame(minHeight: 44)
            case .unreadable:
                Text("The phone can't read the breakdown the Mac sent.").font(.footnote).foregroundStyle(ink.dim)
            case let .read(breakdown):
                Text("\(panelTokens(breakdown.used)) of \(panelTokens(breakdown.window)) tokens")
                    .font(.subheadline.weight(.semibold)).foregroundStyle(ink.fg)
                    .accessibilityIdentifier("tray.context.used")
                ForEach(Array(breakdown.categories.enumerated()), id: \.offset) { _, category in
                    HStack {
                        Text(category.name).foregroundStyle(ink.fg)
                        Spacer(minLength: 8)
                        Text(panelTokens(category.tokens)).monospacedDigit().foregroundStyle(ink.dim)
                    }
                    .font(.footnote)
                    .accessibilityElement(children: .combine)
                }
            }
        }
        .padding(.top, 8)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("tray.context")
    }
}
