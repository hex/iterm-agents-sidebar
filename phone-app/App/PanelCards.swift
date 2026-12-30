// ABOUTME: The Mac panel's session card, drawn from a /live frame row the way page.html draws it in the cards style
// ABOUTME: with the name anatomy and the provider mark in the corner; page.html's lengths scaled by 14/13.
import PhonePairing
import SwiftUI

/// Every page.html length is multiplied by this: the panel's 13px body text draws at 14pt on the phone.
private let k: CGFloat = 14.0 / 13.0
func px(_ value: CGFloat) -> CGFloat { value * k }

extension EnvironmentValues {
    /// How far the iOS text size scales the panel's type: 1 at the default size, where the cards keep the Mac panel's
    /// sizes; set from a `PanelTextScale`.
    @Entry var panelScale: CGFloat = 1
}

/// The iOS text size as a factor of the default's body. It never goes under 1, for the panel's smallest type is already
/// as small as iOS sets any.
@propertyWrapper struct PanelTextScale: DynamicProperty {
    /// A scaled metric is rounded to a pixel: a base of 1 would skip whole text sizes.
    @ScaledMetric(relativeTo: .body) private var hundred: CGFloat = 100

    var wrappedValue: CGFloat { max(1, hundred / 100) }
}

/// A page.html font size, grown with the iOS text size.
struct PanelFont: ViewModifier {
    let size: CGFloat
    let weight: Font.Weight
    let mono: Bool
    /// A weight between the named ones, such as page.html's 650.
    var exactWeight: UIFont.Weight?
    @Environment(\.panelScale) private var scale

    func body(content: Content) -> some View {
        let points = px(size) * scale
        if let exactWeight {
            content.font(Font(UIFont.systemFont(ofSize: points, weight: exactWeight)))
        } else {
            content.font(.system(size: points, weight: weight, design: mono ? .monospaced : .default))
        }
    }
}

/// A line of text in a page.html box of fixed height: the box at the default size, and at a larger text size a box
/// that grows with the type and lets the line wrap.
struct PanelLine: ViewModifier {
    let height: CGFloat
    var alignment: Alignment = .center
    @Environment(\.panelScale) private var scale

    func body(content: Content) -> some View {
        if scale > 1 {
            content.frame(minHeight: px(height) * scale, alignment: alignment)
        } else {
            content.frame(height: px(height) * scale, alignment: alignment)
        }
    }
}

/// page.html's one-line cut at the default size; at a larger text size the line wraps instead.
struct PanelLineLimit: ViewModifier {
    let lines: Int
    @Environment(\.panelScale) private var scale

    func body(content: Content) -> some View { content.lineLimit(scale > 1 ? nil : lines) }
}

extension View {
    func panelFont(_ size: CGFloat, _ weight: Font.Weight = .regular, mono: Bool = false) -> some View {
        modifier(PanelFont(size: size, weight: weight, mono: mono))
    }

    func panelLine(_ height: CGFloat, alignment: Alignment = .center) -> some View {
        modifier(PanelLine(height: height, alignment: alignment))
    }

    func panelLineLimit(_ lines: Int) -> some View { modifier(PanelLineLimit(lines: lines)) }
}

/// Chips laid out left to right, onto the next line when the line is full: a facts line at a large text size.
struct PanelFlow: Layout {
    let spacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = rows(subviews, width: proposal.width ?? .infinity)
        return CGSize(width: rows.map(\.width).max() ?? 0,
                      height: rows.map(\.height).reduce(0, +) + spacing * CGFloat(max(0, rows.count - 1)))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        var placed = Set<Int>()
        for row in rows(subviews, width: proposal.width ?? .infinity) {
            var x = bounds.minX
            for (index, size) in zip(row.indices, row.sizes) {
                subviews[index].place(at: CGPoint(x: x, y: y + (row.height - size.height) / 2),
                                      proposal: ProposedViewSize(size))
                placed.insert(index)
                x += size.width + spacing
            }
            y += row.height + spacing
        }
        // A middot left out where a line breaks is given no room, which a PanelFlowDot draws as nothing.
        for index in subviews.indices where !placed.contains(index) {
            subviews[index].place(at: bounds.origin, proposal: .zero)
        }
    }

    private struct Row {
        var indices: [Int] = []
        var sizes: [CGSize] = []
        var width: CGFloat = 0
        var height: CGFloat = 0
    }

    private func rows(_ subviews: Subviews, width: CGFloat) -> [Row] {
        var rows: [Row] = []
        var row = Row()
        // A middot goes with the chip after it, on that chip's line, and only between two chips of one line.
        var dot: (index: Int, size: CGSize)?
        for index in subviews.indices {
            if subviews[index][PanelFlowSeparator.self] {
                dot = (index, subviews[index].sizeThatFits(.unspecified))
                continue
            }
            // A chip wider than the line gets the line's width, and wraps inside it.
            let size = subviews[index].sizeThatFits(ProposedViewSize(width: width, height: nil))
            let gap = spacing + (dot.map { $0.size.width + spacing } ?? 0)
            // A line that gets back the width it asked for differs from it by a rounding, and still fits.
            if row.width + gap + size.width > width + 0.5, !row.indices.isEmpty {
                rows.append(row)
                row = Row()
            }
            if let dot, !row.indices.isEmpty {
                row.indices.append(dot.index)
                row.sizes.append(dot.size)
                row.width += spacing + dot.size.width
                row.height = max(row.height, dot.size.height)
            }
            dot = nil
            row.width = row.indices.isEmpty ? size.width : row.width + spacing + size.width
            row.height = max(row.height, size.height)
            row.indices.append(index)
            row.sizes.append(size)
        }
        if !row.indices.isEmpty { rows.append(row) }
        return rows
    }
}

/// Marks a PanelFlowDot for PanelFlow.
struct PanelFlowSeparator: LayoutValueKey {
    static let defaultValue = false
}

/// The middot between two chips of a flowing line. PanelFlow sets it only between two chips of one line and gives it
/// no room where the line breaks, where the clip draws nothing, so no line starts or ends with one.
struct PanelFlowDot: View {
    let size: CGFloat
    var mono = false
    let ink: Color
    /// A facts line's middot is faint, as page.html's .mchip::before.
    var faint = false

    var body: some View {
        Text("·")
            .panelFont(size, mono: mono)
            .foregroundStyle(ink)
            .opacity(faint ? 0.6 : 1)
            .fixedSize()
            .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity)
            .clipped()
            .accessibilityHidden(true)
            .layoutValue(key: PanelFlowSeparator.self, value: true)
    }
}

/// A row of chips: page.html's single line at the default size, flowing onto more lines at a larger text size.
func panelChipLayout(spacing: CGFloat, scale: CGFloat) -> AnyLayout {
    scale > 1 ? AnyLayout(PanelFlow(spacing: spacing)) : AnyLayout(HStackLayout(spacing: spacing))
}

/// The palette's colours as SwiftUI colours, handed down the panel's views.
struct PanelInk {
    let palette: PanelPalette

    private func color(_ hex: UInt32) -> Color {
        Color(.sRGB, red: Double((hex >> 16) & 0xff) / 255, green: Double((hex >> 8) & 0xff) / 255,
              blue: Double(hex & 0xff) / 255)
    }

    var dark: Bool { palette.theme == .dark }
    var bg: Color { color(palette.bg) }
    var fg: Color { color(palette.fg) }
    var dim: Color { color(palette.dim) }
    var rule: Color { color(palette.rule) }
    var card: Color { color(palette.card) }
    var finishedBg: Color { color(palette.finishedBg) }
    var finishedRing: Color { color(palette.finishedRing) }
    var restedBg: Color { color(palette.restedBg) }
    var neglectedBg: Color { color(palette.neglectedBg) }
    var blockedBg: Color { color(palette.blockedBg) }
    var blockedBorder: Color { color(palette.blockedBorder) }
    var blockedText: Color { color(palette.blockedText) }
    var warn: Color { color(palette.warn) }
    var lit: Color { color(palette.lit) }
    var litInk: Color { color(palette.litInk) }
    var sevOk: Color { color(palette.sevOk) }
    var sevWarn: Color { color(palette.sevWarn) }
    var sevCrit: Color { color(palette.sevCrit) }
    var hot: Color { color(palette.hot) }
    var alert: Color { color(palette.alert) }
    /// Words that say a turn or a job failed, dark enough to read on a light card.
    var failed: Color { color(dark ? 0xff6961 : 0xd70015) }
    var accentInk: Color { color(palette.accentInk) }
    var name: Color { color(palette.name) }
    var taskTitle: Color { color(palette.taskTitle) }
    var finishedTitle: Color { color(palette.finishedTitle) }
    var childName: Color { color(palette.childName) }
    /// The light card edge's pale ring, rgb(205 205 205 / .14); dark draws the rule instead.
    var edgeRing: Color { dark ? rule : Color(.sRGB, red: 205 / 255, green: 205 / 255, blue: 205 / 255, opacity: 0.14) }
    /// The taskmaster's hood while it is on, and its ON badge, whose words need a darker green in light.
    var hoodOn: Color { color(dark ? 0x30d158 : 0x1f9d45) }
    var hoodOff: Color { color(dark ? 0x8e8e93 : 0x8a8a90) }
    var onBadge: Color { color(dark ? 0x30d158 : 0x1a7f37) }
    var onBadgeInk: Color { color(dark ? 0x0b2912 : 0xffffff) }
    var taskmasterPick: Color { color(dark ? 0x30d158 : 0x17752f) }
    var taskmasterPickInk: Color { color(dark ? 0x06240e : 0xffffff) }
    /// Words on the panel's orange.
    var onOrange: Color { color(dark ? 0x241300 : 0x2e1800) }
    /// A worktree's fork mark.
    var worktree: Color { color(dark ? 0xc79bea : 0xa15bd6) }
    static let claude = Color(.sRGB, red: 0xd9 / 255, green: 0x77 / 255, blue: 0x57 / 255)
    static let openai = Color(.sRGB, red: 0x10 / 255, green: 0xa3 / 255, blue: 0x7f / 255)

    func session(_ colour: PanelSessionColour) -> Color { color(colour.hex) }

    /// A part of the context bar, page.html's --ctx colours.
    func context(_ group: PanelContextBreakdown.Group) -> Color {
        switch group {
        case .conversation: color(dark ? 0x3987e5 : 0x2a78d6)
        case .system: color(dark ? 0xd95926 : 0xeb6834)
        case .memory: color(dark ? 0x199e70 : 0x1baf7a)
        case .agents: color(dark ? 0xc98500 : 0xeda100)
        }
    }

    /// A port's pill by the language of its program, page.html's --kind colours; the others stay grey.
    func port(_ kind: PanelPort.Kind) -> Color? {
        switch kind {
        case .js: color(dark ? 0xcb9adf : 0x793393)
        case .python: color(dark ? 0x85b1ee : 0x1f58ad)
        case .ruby: color(dark ? 0xf08c96 : 0x9c2a37)
        case .other: nil
        }
    }

    func meter(_ used: Double) -> Color { used >= 90 ? sevCrit : used >= 70 ? sevWarn : sevOk }
}

/// What every card on screen reads besides its row: the colours, the card settings and the clock.
struct PanelContext {
    let ink: PanelInk
    let settings: PanelCardSettings
    /// Epoch seconds the ages are measured against.
    let now: Double
}

/// A page.html mark at its CSS size; silent unless it is given words, as a provider's mark is.
struct Mark: View {
    let glyph: PanelMark.Glyph
    let size: CGFloat
    let ink: Color
    var spoken: String?
    @Environment(\.panelScale) private var scale

    var body: some View {
        let mark = glyph.fill(ink).frame(width: px(size) * scale, height: px(size) * scale)
        if let spoken {
            mark.accessibilityElement().accessibilityLabel(spoken)
        } else {
            mark.accessibilityHidden(true)
        }
    }
}

extension PanelProviderMark {
    var glyph: PanelMark.Glyph {
        switch self {
        case .claude: PanelMark.claude
        case .openai: PanelMark.openai
        case .omp: PanelMark.omp
        }
    }

    /// Its colour on a card: omp has none of its own and takes the facts' ink.
    func colour(_ ink: PanelInk) -> Color {
        switch self {
        case .claude: PanelInk.claude
        case .openai: PanelInk.openai
        case .omp: ink.dim
        }
    }

    var spoken: String {
        switch self {
        case .claude: "Claude"
        case .openai: "Codex"
        case .omp: "omp"
        }
    }
}

// MARK: - What a card shows

/// The tinted state pill: state ink on a tint, a 6px dot before the word, 18px tall; Done is solid green with no dot.
struct PanelPill: View {
    let face: CardFace
    let ink: PanelInk

    var body: some View {
        switch face {
        case .done:
            Text("Done")
                .panelFont(10, .semibold)
                .foregroundStyle(ink.accentInk)
                .padding(.horizontal, px(8))
                .panelLine(18)
                .background(ink.sevOk, in: .capsule)
        default:
            let (word, wordInk, tint) = parts
            HStack(spacing: px(5)) {
                Circle().fill(wordInk).frame(width: px(6), height: px(6))
                Text(word).panelFont(10, .semibold).lineLimit(1)
            }
            .foregroundStyle(wordInk)
            .padding(.leading, px(7))
            .padding(.trailing, px(8))
            .panelLine(18)
            .background(tint, in: .capsule)
            .fixedSize()
        }
    }

    private var parts: (String, Color, Color) {
        switch face {
        case .waiting: (face.word, ink.warn, ink.sevWarn.opacity(0.2))
        case .working: ("Working", ink.litInk, ink.lit.opacity(0.14))
        case let .long(figure): ("Long \(figure)", ink.warn, ink.warn.opacity(0.16))
        case .idle, .done: ("Idle", ink.dim, ink.fg.opacity(0.08))
        case .exited: ("Exited", ink.dim, ink.fg.opacity(0.08))
        case .noReport: ("No report", ink.dim, ink.fg.opacity(0.08))
        }
    }
}

/// One chip of the facts line; every chip after the first opens with a middot.
struct FactChip: View {
    var glyph: PanelMark.Glyph?
    var glyphInk: Color
    let text: String
    var ink: Color
    var first = false
    var splitsBranch = false
    @Environment(\.panelScale) private var scale

    var body: some View {
        HStack(spacing: px(3)) {
            if !first {
                Text("·").opacity(0.6).padding(.trailing, px(2)).accessibilityHidden(true)
            }
            if let glyph { Mark(glyph: glyph, size: 9, ink: glyphInk) }
            if splitsBranch, let cut = text.lastIndex(of: "/") {
                // A slashed branch keeps at least six characters of its leaf (page.html .mleaf);
                // the prefix gives way first, with an ellipsis (page.html .mpre).
                HStack(spacing: 0) {
                    Text(text[...cut]).truncationMode(.tail)
                    Text(text[text.index(after: cut)...]).fixedSize().frame(minWidth: px(6 * 6.02), alignment: .leading)
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(text)
            } else {
                Text(text)
            }
        }
        .panelFont(10, mono: true)
        .foregroundStyle(ink)
        .panelLineLimit(1)
        .fixedSize(horizontal: !splitsBranch && scale <= 1, vertical: true)
    }
}

/// A figure as the panel prints it: whole numbers without a decimal point.
func panelFigure(_ value: Double) -> String {
    value.rounded() == value ? String(PanelWords.whole(value)) : String(format: "%.1f", value)
}

/// The other machine it runs on, branch, model and the context figure once it reaches the warning threshold, in 10px
/// mono, then a chip for what the Mac calls heavy about it.
struct PanelFacts: View {
    let row: PanelRow
    let context: PanelContext

    private var chips: [(glyph: PanelMark.Glyph, text: String, alert: Bool, branch: Bool)] {
        var chips: [(PanelMark.Glyph, String, Bool, Bool)] = []
        if let host = row.host { chips.append((PanelMark.host, host, false, false)) }
        if context.settings.showBranch, let branch = row.branch { chips.append((PanelMark.branch, branch, false, true)) }
        if context.settings.showModel, let model = row.model { chips.append((PanelMark.model, model, false, false)) }
        if let used = row.context, used >= context.settings.contextThreshold {
            chips.append((PanelMark.gauge, panelFigure(used) + "%", true, false))
        }
        return chips
    }

    var hasChips: Bool { !chips.isEmpty || !row.work.alarms.isEmpty }
    @Environment(\.panelScale) private var scale

    var body: some View {
        let ink = context.ink
        panelChipLayout(spacing: px(5), scale: scale).callAsFunction {
            ForEach(Array(chips.enumerated()), id: \.offset) { index, chip in
                let chipInk = chip.alert ? ink.alert : ink.dim
                // A flowing line draws its middots apart, so a line that breaks leaves them out.
                if scale > 1, index > 0 { PanelFlowDot(size: 10, mono: true, ink: chipInk, faint: true) }
                FactChip(glyph: chip.glyph, glyphInk: chipInk, text: chip.text, ink: chipInk,
                         first: index == 0 || scale > 1, splitsBranch: chip.branch)
            }
            ForEach(row.work.alarms, id: \.word) { PanelAlarmChip(alarm: $0, ink: ink) }
        }
        .panelLine(10, alignment: .leading)
    }
}

/// The first port a card's sessions listen on and how many more there are, page.html's port pills.
struct PanelPortPills: View {
    let ports: [PanelPort]
    let ink: PanelInk

    var body: some View {
        if let first = ports.first {
            HStack(spacing: px(2)) {
                pill(":\(first.listener.port)", ink.port(first.kind))
                if ports.count > 1 { pill("+\(ports.count - 1)", nil) }
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Listening on port \(first.listener.port)" + (ports.count > 1 ? " and \(ports.count - 1) more" : ""))
        }
    }

    private func pill(_ text: String, _ tint: Color?) -> some View {
        Text(verbatim: text)
            .panelFont(10, .semibold)
            .monospacedDigit()
            .foregroundStyle(tint ?? ink.dim)
            .padding(.horizontal, px(4))
            .panelLine(16)
            .background(tint?.opacity(0.14) ?? ink.fg.opacity(0.08), in: .rect(cornerRadius: px(4)))
            .fixedSize()
    }
}

/// The estimate as a row of ticks: 3px on, 3px off, the done ones green.
struct TickBar: View {
    let percent: Int
    let ink: PanelInk

    var body: some View {
        Canvas { canvas, size in
            let tick = px(3)
            var x: CGFloat = 0
            let filled = size.width * CGFloat(percent) / 100
            while x < size.width {
                let rect = CGRect(x: x, y: 0, width: min(tick, size.width - x), height: size.height)
                canvas.fill(Path(rect), with: .color(x < filled ? ink.lit : ink.fg.opacity(0.16)))
                x += 2 * tick
            }
        }
        .frame(height: px(3))
        .accessibilityLabel("\(percent)% done")
    }
}

/// The report under the name: its title, what it is doing with its age, then the ticks; or Complete.
struct PanelReport: View {
    let task: PanelTask
    let face: CardFace?
    /// What the card's sessions listen on, at the end of the title's line.
    let ports: [PanelPort]
    let context: PanelContext
    @Environment(\.panelScale) private var scale

    var body: some View {
        let ink = context.ink
        let settings = context.settings
        VStack(alignment: .leading, spacing: px(6)) {
            HStack(spacing: px(5)) {
                // A note may name no title; page.html then draws the rest of it under an empty one.
                Text(task.title ?? "")
                    .panelFont(11, .medium)
                    .foregroundStyle(face == .done ? ink.finishedTitle : ink.taskTitle)
                    .opacity(ink.dark ? 1 : 0.8)
                    .panelLineLimit(1)
                if !ports.isEmpty {
                    Spacer(minLength: 0)
                    PanelPortPills(ports: ports, ink: ink)
                }
            }
            .panelLine(14.3, alignment: .leading)
            if task.done == true {
                HStack(spacing: px(3)) {
                    Mark(glyph: PanelMark.checked, size: 9, ink: ink.sevOk)
                    Text("Complete").panelFont(11, .semibold).foregroundStyle(ink.sevOk)
                }
                .panelLine(14.3)
            } else if let status = status {
                panelChipLayout(spacing: px(5), scale: scale).callAsFunction {
                    if let activity = status.activity { Text(activity).panelLineLimit(1) }
                    if status.activity != nil, status.age != nil {
                        if scale > 1 { PanelFlowDot(size: 11, ink: ink.dim) } else { Text("·").accessibilityHidden(true) }
                    }
                    if let age = status.age {
                        HStack(spacing: px(3)) {
                            Mark(glyph: PanelMark.clock, size: 9, ink: ink.dim)
                            Text(age)
                        }
                    }
                }
                .panelFont(11)
                .foregroundStyle(ink.dim)
                .panelLine(14.3, alignment: .leading)
            }
            if settings.showTaskBar, let percent = task.percent, task.done != true, face?.resting != true, !task.isStale(now: context.now) {
                TickBar(percent: percent, ink: ink).padding(.top, px(2))
            }
        }
    }

    private var status: (activity: String?, age: String?)? {
        let activity = context.settings.showTaskActivity ? task.activityWords(now: context.now) : nil
        let age = context.settings.showTaskAge ? task.reportedAt.map { PanelWords.reportAge(since: $0, now: context.now) } : nil
        return activity == nil && age == nil ? nil : (activity, age)
    }
}

/// What a waiting card asks: why the agent wants to run something, then the tool and its whole command in mono, or the
/// question.
struct PanelAsk: View {
    let question: PanelQuestion
    let answer: PanelAnswering
    let ink: PanelInk
    @Environment(\.panelScale) private var scale

    var body: some View {
        Group {
            switch question {
            case let .gate(tool, summary, _, reason):
                VStack(alignment: .leading, spacing: px(6)) {
                    if let reason, !reason.isEmpty { Text(reason).panelFont(11) }
                    HStack(alignment: .firstTextBaseline, spacing: px(5)) {
                        Text(tool).panelFont(11, .semibold)
                        if let summary, !summary.isEmpty { Text(summary).panelFont(10.5, mono: true) }
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
            case let .choice(text, _, more, _, set, _, header):
                let words = answer.words(text, set)
                let remaining = set.isEmpty ? more : set.count - 1 - (answer.mark?.steps ?? 0)
                let asked = [words, remaining.flatMap { $0 > 0 ? "+\($0) more" : nil }].compactMap { $0 }.joined(separator: " ")
                let heading = Text(verbatim: answer.heading(header, set).map { "\($0) " } ?? "").fontWeight(.semibold)
                Text("\(heading)\(Text(verbatim: asked))")
                    .panelFont(11)
                    .panelLineLimit(3)
            }
        }
        .foregroundStyle(ink.blockedText)
        .frame(minHeight: px(14.85) * scale, alignment: .leading)
    }
}

/// page.html's answer rows under what a session asks, 11.5px on a tint of the amber ink, kept 44 pt tall for a thumb.
struct PanelAnswerRows: View {
    let row: PanelRow
    let ink: PanelInk
    let actions: PanelActions?
    let answer: PanelAnswering

    var body: some View {
        if let asked = answer.asked, !panelAnswers(row).isEmpty, let session = PanelSessionID(row.sessionID) {
            PanelAnswers(asked: asked, row: row, session: session, answer: answer, ink: ink, actions: actions,
                         surface: .card, onQuestionEnded: nil)
                .padding(.leading, px(26))
                .padding(.trailing, px(10))
                .padding(.top, px(-2))
                .padding(.bottom, px(10))
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("panel.answers.\(row.sessionID)")
        }
    }
}

/// Who waits and what they ask, above the teammate's own buttons.
struct PanelMateHeader: View {
    let mate: PanelRow
    let ink: PanelInk
    let answer: PanelAnswering

    var body: some View {
        VStack(alignment: .leading, spacing: px(1)) {
            Text(PanelCardRows.waitingWords(mate))
                .panelFont(11.5, .semibold)
                .foregroundStyle(ink.blockedText)
            if let question = mate.question { PanelAsk(question: question, answer: answer, ink: ink) }
        }
        .padding(.horizontal, px(10))
        .padding(.top, px(3))
        .padding(.bottom, px(8))
        .accessibilityElement(children: .combine)
    }
}

/// A session waiting on you whose row the app could not read, a teammate or the card's own lead: who waits, as far as
/// its label reads, and that what it asks is not shown, so the card still says why it is in Needs you.
struct PanelUnreadableGate: View {
    let who: String
    let ink: PanelInk

    var body: some View {
        VStack(alignment: .leading, spacing: px(1)) {
            Text("\(who) is waiting on you")
                .panelFont(11.5, .semibold)
                .foregroundStyle(ink.blockedText)
            Text("The phone can't read what it asks.")
                .panelFont(11)
                .foregroundStyle(ink.blockedText)
        }
        .padding(.horizontal, px(10))
        .padding(.top, px(3))
        .padding(.bottom, px(8))
        .accessibilityElement(children: .combine)
    }
}

// MARK: - Children

/// One line under a card: a subagent or a teammate, an elbow from the line above, stacked dots (a tick once finished, a
/// red cross for a Codex job that failed), its name over how it stands, its model and how long it ran.
struct PanelChildLine: View {
    let child: PanelChild
    let provider: PanelProviderMark?
    let ink: PanelInk
    @Environment(\.panelScale) private var scale

    private var name: String { child.name }
    private var model: String? { child.model }
    private var ran: String? { child.ran }
    private var finished: Bool { child.finished }
    /// Four levels in, a line has no more room to give.
    private var indent: CGFloat { px(14) * CGFloat(min(child.depth, 4)) }

    private var failed: Bool {
        if case .subagent(.failed) = child.kind { true } else { false }
    }

    /// A teammate's state as its card would word it, or how a Codex job failed, in the ink of that word.
    private var state: (word: String, ink: Color)? {
        switch child.kind {
        case let .subagent(.failed(phase)): (phase, ink.failed)
        case .teammate(.blocked?): ("Waiting", ink.warn)
        case .teammate(.working?): ("Working", ink.litInk)
        case .teammate(.idle?): ("Idle", ink.dim)
        case .teammate(.exited?): ("Exited", ink.dim)
        case .teammate(.unknown?): ("No report", ink.dim)
        case .subagent(.running), .subagent(.finished), .teammate(nil): nil
        }
    }

    private var spoken: String {
        let kind: String = switch child.kind {
        case .subagent(.running): "subagent, running"
        case .subagent(.finished): "subagent, finished"
        case let .subagent(.failed(phase)): "subagent, \(phase)"
        case .teammate: "teammate" + (state.map { ", " + $0.word.lowercased() } ?? "")
        }
        let context = child.context.map { "context at \(panelFigure($0))%" }
        return ([name, kind] + [child.doing, model, context, child.cost, ran].compactMap { $0 }).joined(separator: ", ")
    }

    private var facts: [(glyph: PanelMark.Glyph?, glyphInk: Color, text: String, ink: Color)] {
        var facts: [(PanelMark.Glyph?, Color, String, Color)] = []
        if let state { facts.append((nil, state.ink, state.word, state.ink)) }
        if let model { facts.append((provider?.glyph, provider?.colour(ink) ?? ink.dim, model, ink.dim)) }
        if let context = child.context { facts.append((PanelMark.gauge, ink.alert, panelFigure(context) + "%", ink.alert)) }
        if let cost = child.cost { facts.append((nil, ink.dim, cost, ink.dim)) }
        if let ran { facts.append((nil, ink.dim, ran, ink.dim)) }
        return facts
    }

    var body: some View {
        HStack(alignment: .top, spacing: px(6)) {
            Group {
                if finished {
                    Mark(glyph: PanelMark.check, size: 9, ink: ink.lit)
                } else if failed {
                    Mark(glyph: PanelMark.cross, size: 9, ink: ink.failed)
                } else {
                    VStack(spacing: px(1.5)) {
                        ForEach(0..<3, id: \.self) { _ in
                            Circle().fill(ink.dim.opacity(0.55)).frame(width: px(2), height: px(2))
                        }
                    }
                }
            }
            .frame(width: px(8) * scale, height: px(8))
            .padding(.top, px(3))
            VStack(alignment: .leading, spacing: px(0.6)) {
                HStack(spacing: px(5)) {
                    if let colour = child.colour {
                        RoundedRectangle(cornerRadius: px(2)).fill(ink.session(colour)).frame(width: px(7), height: px(7))
                    }
                    Text(name)
                        .panelFont(12, .medium)
                        .tracking(px(-0.24))
                        .foregroundStyle(ink.childName)
                        .panelLineLimit(1)
                }
                .panelLine(14.4, alignment: .leading)
                if let doing = child.doing {
                    Text(verbatim: doing).panelFont(11).foregroundStyle(ink.dim).panelLineLimit(1)
                        .panelLine(14.3, alignment: .leading)
                }
                if !facts.isEmpty {
                    panelChipLayout(spacing: px(5), scale: scale).callAsFunction {
                        ForEach(Array(facts.enumerated()), id: \.offset) { index, fact in
                            if scale > 1, index > 0 { PanelFlowDot(size: 10, mono: true, ink: ink.dim, faint: true) }
                            FactChip(glyph: fact.glyph, glyphInk: fact.glyphInk, text: fact.text, ink: fact.ink,
                                     first: index == 0 || scale > 1)
                        }
                    }
                    .panelLine(10, alignment: .leading)
                }
            }
            .opacity(finished ? 0.5 : 1)
        }
        .padding(.leading, px(28.5) + indent)
        .padding(.vertical, px(3))
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(alignment: .topLeading) {
            Elbow()
                .stroke(ink.rule, lineWidth: px(1))
                .frame(width: px(8), height: px(9))
                .offset(x: px(14.5) + indent)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken)
    }
}

/// The 1px rule down from the row above and across to the child's mark, its corner rounded 3px.
private struct Elbow: Shape {
    func path(in rect: CGRect) -> Path {
        var path = Path()
        let radius = px(3)
        path.move(to: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY - radius))
        path.addQuadCurve(to: CGPoint(x: rect.minX + radius, y: rect.maxY), control: CGPoint(x: rect.minX, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY))
        return path
    }
}

// MARK: - The card

/// page.html's agent card in the cards style: the name line with its pill and corner mark, then the ask and its
/// answers, or the report, the facts and the children.
struct PanelCard: View {
    let rows: PanelCardRows
    let context: PanelContext
    var selected = false
    var actions: PanelActions?
    var open: (() -> Void)?
    /// Opens a teammate's own tray, by its session.
    var openMate: ((String) -> Void)?
    @Environment(\.dynamicTypeSize) private var typeSize

    private var row: PanelRow { rows.lead }
    /// Waiting while its session or a teammate of it waits on you.
    private var face: CardFace? { rows.face(now: context.now) }
    /// The card's own session asks: its question and answers stand in for its report and children.
    private var asking: Bool { row.state == .blocked }
    private var waits: Bool { face?.waits == true }
    private var children: (shown: [PanelChild], folded: Int) { rows.childLines(settings: context.settings, now: context.now) }
    private var washed: Bool { face == .done && context.settings.finishedWash }

    var body: some View {
        let ink = context.ink
        let answer = PanelAnswering(row, sent: actions?.marks[row.sessionID])
        VStack(alignment: .leading, spacing: 0) {
            if let open {
                Button(action: open) { nameRow(answer).contentShape(.rect) }
                    .buttonStyle(.plain)
                    .accessibilityRepresentation {
                        Button(action: open) {
                            VStack(alignment: .leading) {
                                nameRow(answer)
                                if asking { shownOptions(row, answer) }
                                ForEach(rows.waitingMates, id: \.sessionID) { mate in
                                    let reply = PanelAnswering(mate, sent: actions?.marks[mate.sessionID])
                                    PanelMateHeader(mate: mate, ink: ink, answer: reply)
                                    shownOptions(mate, reply)
                                }
                                details
                            }
                        }
                        .accessibilityIdentifier("panel.sessionCard")
                        .accessibilityActions {
                            if let openMate {
                                ForEach(rows.waitingMates, id: \.sessionID) { mate in
                                    Button("Open \(mate.label)") { openMate(mate.sessionID) }
                                }
                            }
                        }
                    }
            } else {
                nameRow(answer)
            }
            if asking { PanelAnswerRows(row: row, ink: ink, actions: actions, answer: answer) }
            ForEach(rows.waitingMates, id: \.sessionID) { mate in
                let reply = PanelAnswering(mate, sent: actions?.marks[mate.sessionID])
                VStack(alignment: .leading, spacing: 0) {
                    PanelMateHeader(mate: mate, ink: ink, answer: reply)
                        .allowsHitTesting(false)
                        .accessibilityHidden(open != nil)
                    PanelAnswerRows(row: mate, ink: ink, actions: actions, answer: reply)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .background {
                    // What it asks and an option it only shows open its own tray; VoiceOver has that as a card's action.
                    if let openMate {
                        Button { openMate(mate.sessionID) } label: { Color.clear.contentShape(.rect) }
                            .buttonStyle(.plain)
                            .accessibilityHidden(true)
                    }
                }
            }
            details
                .allowsHitTesting(false)
                .accessibilityHidden(open != nil)
            teammates
            let commands = row.cardCommands(context.settings.projectCommands)
            if !commands.isEmpty, let session = PanelSessionID(row.sessionID) {
                PanelCommandChips(commands: commands, row: row, session: session, ink: ink, actions: actions)
            }
        }
        .padding(.vertical, px(4))
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            // The name carries the VoiceOver action. Gaps and noninteractive lines reach this opener.
            if let open {
                Button(action: open) { Color.clear.contentShape(.rect) }
                    .buttonStyle(.plain)
                    .accessibilityHidden(true)
            }
        }
        .background(ground, in: .rect(cornerRadius: px(8)))
        .modifier(PanelEdge(kind: waits ? .waiting : washed ? .finished : .plain, ink: ink))
        .overlay {
            if selected {
                // The panel's keyboard focus: a 1px --hot outline with a 3px halo of it at 22%.
                RoundedRectangle(cornerRadius: px(8)).strokeBorder(ink.hot, lineWidth: px(1)).allowsHitTesting(false)
                RoundedRectangle(cornerRadius: px(11)).stroke(ink.hot.opacity(0.22), lineWidth: px(3)).padding(px(-1.5))
                    .allowsHitTesting(false)
            }
        }
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder private func shownOptions(_ row: PanelRow, _ answer: PanelAnswering) -> some View {
        if case let .shown(options) = answer.asked, !panelAnswers(row).isEmpty {
            Text(options.joined(separator: ", "))
        }
    }

    private var details: some View {
        let ink = context.ink
        return VStack(alignment: .leading, spacing: 0) {
            ForEach(rows.taskmasterLines, id: \.row.sessionID) { line in
                PanelTaskmasterCardLine(words: line.words, ink: ink)
            }
            if rows.unreadableLead != nil { PanelUnreadableGate(who: row.label, ink: ink) }
            ForEach(Array(rows.waitingUnreadableMates.enumerated()), id: \.offset) { _, mate in
                PanelUnreadableGate(who: mate.label ?? mate.sessionID ?? "A teammate", ink: ink)
            }
            if !asking {
                let subagents = children.shown.filter { $0.session == nil }
                VStack(spacing: 0) {
                    if children.folded > 0 { PanelFinishedLine(count: children.folded, ink: ink) }
                    ForEach(Array(subagents.enumerated()), id: \.offset) { _, child in
                        PanelChildLine(child: child, provider: PanelProviderMark.of(row), ink: ink)
                    }
                }
                .padding(.bottom, subagents.isEmpty && children.folded == 0 ? 0 : px(4))
            }
        }
    }

    /// Its teammates, each a session of its own: a tap on one opens its tray. One that waits has its question on the card
    /// in place of a line.
    @ViewBuilder private var teammates: some View {
        let mates = children.shown.filter { $0.session != nil && $0.kind != .teammate(.blocked) }
        if !mates.isEmpty {
            VStack(spacing: 0) {
                ForEach(Array(mates.enumerated()), id: \.offset) { _, child in
                    let line = PanelChildLine(child: child, provider: PanelProviderMark.of(row), ink: context.ink)
                    if let openMate, let session = child.session {
                        Button { openMate(session) } label: {
                            line.frame(minHeight: 44, alignment: .top).contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("panel.teammate")
                    } else {
                        line
                    }
                }
            }
            .padding(.bottom, px(4))
        }
    }

    private var ground: Color {
        if waits { return context.ink.blockedBg }
        if washed { return context.ink.finishedBg }
        switch row.rested {
        case 0: return context.ink.card
        case 1: return context.ink.restedBg
        default: return context.ink.neglectedBg
        }
    }

    private var nameInk: Color {
        switch face {
        case .waiting?: context.ink.blockedText
        case .done?: context.ink.fg
        case .working?, .long?: context.ink.name
        case nil where row.work.job != nil: context.ink.name
        case .idle?, .exited?, .noReport?, nil: context.ink.dim
        }
    }

    /// 650 on a waiting card, between semibold and bold; 600 while it works or its shell runs a program; 500 at rest.
    private var nameFont: PanelFont {
        switch face {
        case .waiting?: PanelFont(size: 14, weight: .semibold, mono: false, exactWeight: UIFont.Weight(rawValue: 0.35))
        case .working?, .long?: PanelFont(size: 14, weight: .semibold, mono: false)
        case nil where row.work.job != nil: PanelFont(size: 14, weight: .semibold, mono: false)
        case .idle?, .done?, .exited?, .noReport?, nil: PanelFont(size: 14, weight: .medium, mono: false)
        }
    }

    private var facts: PanelFacts { PanelFacts(row: row, context: context) }
    private var report: PanelTask? { context.settings.showTask ? row.shownTask : nil }

    private var name: some View {
        HStack(spacing: px(5)) {
            Text(row.label)
                .modifier(nameFont)
                .tracking(px(-0.28))
                .foregroundStyle(nameInk)
                .panelLineLimit(1)
            if row.remoteControl {
                Mark(glyph: PanelMark.remote, size: 11, ink: context.ink.dim, spoken: "Remote Control on")
            }
        }
        .panelLine(18, alignment: .leading)
    }

    @ViewBuilder private var badges: some View {
        if let face { PanelPill(face: face, ink: context.ink).padding(.top, px(1)) }
        // A lead the app could not read names no provider it can stand behind.
        if rows.unreadableLead == nil, let mark = PanelProviderMark.of(row) {
            Mark(glyph: mark.glyph, size: 15, ink: mark.colour(context.ink), spoken: mark.spoken).padding(.top, px(3))
        }
    }

    private func nameRow(_ answer: PanelAnswering) -> some View {
        let padding = report != nil || asking ? px(8) : px(5)
        return VStack(alignment: .leading, spacing: 0) {
            if typeSize.isAccessibilitySize {
                // At an accessibility size the name keeps the card's width: the pill and the mark take a line of
                // their own under it.
                VStack(alignment: .leading, spacing: px(4)) {
                    name
                    HStack(alignment: .top, spacing: px(6)) { badges }
                }
            } else {
                HStack(alignment: .top, spacing: px(6)) {
                    name
                    Spacer(minLength: 0)
                    badges
                }
            }
            if let failed = row.failedTurn {
                PanelFailedTurn(words: failed, ink: context.ink).padding(.top, px(6))
            }
            if let session = rows.worktreeOf { PanelWorktreeLine(session: session, ink: context.ink).padding(.top, px(5)) }
            if let session = rows.linkedWith { PanelLinkedLine(session: session, ink: context.ink).padding(.top, px(5)) }
            if let command = row.work.job { PanelJobLine(command: command, ink: context.ink).padding(.top, px(5)) }
            if asking {
                if let question = row.question {
                    PanelAsk(question: question, answer: answer, ink: context.ink).padding(.top, px(8)).padding(.bottom, px(3))
                }
                if let elsewhere = row.answerElsewhere {
                    Text(verbatim: elsewhere).panelFont(11).foregroundStyle(context.ink.blockedText)
                        .fixedSize(horizontal: false, vertical: true).padding(.top, px(6))
                }
            } else if let report {
                PanelReport(task: report, face: face, ports: rows.ports, context: context).padding(.top, px(4))
                if facts.hasChips { facts.padding(.top, px(15)) }
            } else if facts.hasChips || !rows.ports.isEmpty {
                HStack(spacing: px(5)) {
                    if facts.hasChips { facts }
                    if !rows.ports.isEmpty {
                        Spacer(minLength: 0)
                        PanelPortPills(ports: rows.ports, ink: context.ink)
                    }
                }
                .padding(.top, px(7))
            }
            let counts = asking ? [] : row.workCounts(context.settings)
            if !counts.isEmpty { PanelWorkLine(counts: counts, ink: context.ink).padding(.top, px(9)) }
            if let handOff = rows.handOff {
                Text(verbatim: handOff).panelFont(11).foregroundStyle(context.ink.dim).panelLineLimit(2)
                    .fixedSize(horizontal: false, vertical: true).padding(.top, px(7))
            }
            if let status = row.photoSend {
                Text(verbatim: status.line)
                    .panelFont(11)
                    .foregroundStyle(context.ink.dim)
                    .panelLineLimit(1)
                    .panelLine(14.3, alignment: .leading)
                    .padding(.top, px(6))
            }
        }
        .padding(.horizontal, px(10))
        .padding(.vertical, padding)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// What a resting card's last turn failed on, behind a red cross.
struct PanelFailedTurn: View {
    let words: String
    let ink: PanelInk

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: px(6)) {
            Mark(glyph: PanelMark.cross, size: 9, ink: ink.failed)
            Text(words).panelFont(11).foregroundStyle(ink.failed).panelLineLimit(3)
        }
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .combine)
    }
}

/// How a card stands on the canvas: a soft lift and a faint ring in light, a 1px ring in dark; a waiting card's
/// 2px amber ring inside its edge; a finished card's 1px green ring outside it.
struct PanelEdge: ViewModifier {
    enum Kind { case plain, waiting, finished }
    let kind: Kind
    let ink: PanelInk

    @ViewBuilder func body(content: Content) -> some View {
        switch kind {
        case .waiting:
            content.overlay {
                RoundedRectangle(cornerRadius: px(8)).strokeBorder(ink.blockedBorder, lineWidth: px(2))
                    .allowsHitTesting(false)
            }
        case .finished:
            content.overlay {
                RoundedRectangle(cornerRadius: px(9)).strokeBorder(ink.finishedRing, lineWidth: px(1)).padding(px(-1))
                    .allowsHitTesting(false)
            }
        case .plain:
            if ink.dark {
                content.overlay {
                    RoundedRectangle(cornerRadius: px(9)).strokeBorder(ink.edgeRing, lineWidth: px(1)).padding(px(-1))
                        .allowsHitTesting(false)
                }
            } else {
                content
                    .shadow(color: Color(white: 35 / 255).opacity(0.03), radius: px(2), y: px(2))
                    .shadow(color: Color(white: 35 / 255).opacity(0.04), radius: px(1), y: px(1))
                    .overlay {
                        RoundedRectangle(cornerRadius: px(10)).strokeBorder(ink.edgeRing, lineWidth: px(2)).padding(px(-2))
                            .allowsHitTesting(false)
                    }
            }
        }
    }
}

// MARK: - The list's heads, the limits

/// The attention order's head: an uppercase word and its count, 10px, in the dim ink.
struct BucketHead: View {
    let word: String
    let count: Int
    let ink: PanelInk

    var body: some View {
        HStack(spacing: px(5)) {
            Text(word.uppercased()).panelFont(10, .bold).tracking(px(0.5))
            Text("\(count)").panelFont(10, .medium)
        }
        .foregroundStyle(ink.dim)
        .panelLine(10)
        .padding(.horizontal, px(4))
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
    }
}

/// One of the foot's meter rows: label, a 3px track with its fill and pace tick, the percent and the reset.
struct MeterRow: View {
    let window: PanelWindow
    let now: Double
    let ink: PanelInk
    var active = true
    /// The label's own ink: a reserve's row is named in the warning ink, as page.html's .win.reserve.
    var labelInk: Color?
    @Environment(\.panelScale) private var scale

    var body: some View {
        Group {
            if scale > 1 {
                // At a large text size the words take a line of their own over the track, which keeps its width.
                VStack(alignment: .leading, spacing: px(3)) {
                    HStack(spacing: px(6)) {
                        Text(window.label).foregroundStyle(labelInk ?? ink.dim)
                        Spacer(minLength: 0)
                        percent
                        reset
                    }
                    track.frame(height: px(6))
                }
            } else {
                HStack(spacing: px(6)) {
                    Text(window.label).foregroundStyle(labelInk ?? ink.dim).lineLimit(1).frame(width: px(38), alignment: .leading)
                    track
                    percent.frame(width: px(28), alignment: .trailing)
                    reset.frame(width: px(38), alignment: .trailing)
                }
                .frame(height: px(15))
            }
        }
        .panelFont(10, mono: true)
        .foregroundStyle(ink.dim)
        .opacity(active ? 1 : 0.75)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(window.label) \(PanelWords.whole(window.used.rounded()))% used"
                            + (window.aheadOfPace ? ", ahead of pace" : "")
                            + (window.resetsAt.map { ", " + PanelWords.resetsIn(at: $0, now: now) } ?? ""))
    }

    private var track: some View {
        GeometryReader { proxy in
            ZStack(alignment: .leading) {
                Capsule().fill(ink.fg.opacity(0.12))
                Capsule().fill(ink.meter(window.used))
                    .frame(width: proxy.size.width * CGFloat(min(100, max(0, window.used))) / 100)
                if let pace = window.paceExpected {
                    Rectangle().fill(ink.fg).frame(width: px(1), height: px(6))
                        .offset(x: proxy.size.width * CGFloat(pace) / 100)
                }
            }
            .frame(height: px(3))
            .frame(maxHeight: .infinity)
        }
    }

    private var percent: some View {
        Text("\(PanelWords.whole(window.used.rounded()))%")
            .fontWeight(window.used >= 90 || window.aheadOfPace ? .semibold : .regular)
            .foregroundStyle(window.used >= 90 ? ink.sevCrit : window.aheadOfPace ? ink.warn : ink.dim)
    }

    private var reset: some View {
        Text(window.resetsAt.map { PanelWords.untilReset(at: $0, now: now) } ?? "")
    }
}

/// An account's head line: its provider mark, its name in 10px mono, the check on the one sessions run on.
struct AccountLine: View {
    let name: String
    let codex: Bool
    let active: Bool
    let ink: PanelInk
    /// The model a new Codex session starts on, with its effort.
    var model: String?

    var body: some View {
        HStack(spacing: px(6)) {
            Mark(glyph: codex ? PanelMark.openai : PanelMark.claude, size: 12, ink: codex ? ink.fg : PanelInk.claude)
            Text(name)
                .panelFont(10, active || codex ? .semibold : .regular, mono: true)
                .foregroundStyle(ink.fg)
                .opacity(active || codex ? 0.85 : 0.75)
            if active { Mark(glyph: PanelMark.checked, size: 12, ink: ink.sevOk) }
            if let model { Text(verbatim: model).panelFont(10, mono: true).foregroundStyle(ink.dim).panelLineLimit(1) }
        }
        .panelLine(17)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(codex ? ["Codex", model.map { "new sessions on \($0)" }].compactMap { $0 }.joined(separator: ", ") : active ? "\(name), Claude, active account" : "\(name), Claude")
    }
}
