// ABOUTME: The pieces the settings sheet's pages are drawn from, in page.html's own language at the phone's 14/13 scale: a
// ABOUTME: card of rows, a row with its dotted rule or guide line, the small switch, the rail, the stepper, the menu.
import PhonePairing
import SwiftUI
import UIKit

/// A card of the settings' rows, with a title when it needs one.
struct PanelSettingCard<Content: View>: View {
    var title: String?
    let ink: PanelInk
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let title {
                Text(title)
                    .panelFont(12.5, .semibold)
                    .foregroundStyle(ink.fg)
                    .padding(.horizontal, 14)
                    .frame(maxWidth: .infinity, minHeight: 40, alignment: .leading)
                    .accessibilityAddTraits(.isHeader)
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: 14))
        .clipShape(.rect(cornerRadius: 14))
    }
}

/// A row of a card: a row of its own opens under a dotted rule, unless it is the card's first; a setting's option hangs
/// from the guide line instead.
struct PanelSettingLine<Content: View>: View {
    /// The guide line of an option row; nil for a row of its own.
    var guide: PanelGuide?
    /// How far down the row the guide line meets it; nil for its middle.
    var elbow: CGFloat?
    /// Whether the row is the first thing in its card.
    var first = false
    let ink: PanelInk
    @ViewBuilder let content: Content

    var body: some View {
        content
            .padding(.leading, guide == nil ? 14 : 26)
            .padding(.trailing, 14)
            .frame(maxWidth: .infinity, minHeight: panelSheetTarget, alignment: .leading)
            .overlay(alignment: .top) {
                if guide == nil, !first { PanelDottedRule(ink: ink) }
            }
            .overlay(alignment: .leading) {
                if let guide {
                    PanelGuideMark(guide: guide, elbow: elbow)
                        .stroke(ink.fg.opacity(0.14), lineWidth: px(1))
                        .frame(width: px(6))
                        .padding(.leading, 16)
                        .accessibilityHidden(true)
                }
            }
    }
}

/// What stands before a row that opens a page: a system symbol, or a mark of the panel's own.
enum PanelSettingIcon {
    case symbol(String), mark(PanelMark.Glyph)
}

/// A row that opens a page of the sheet: its icon, its name over what it is set to, and a chevron.
struct PanelSettingPageRow: View {
    let icon: PanelSettingIcon
    let name: String
    /// What the page's settings are now, in one line; nil for a page with none to tell.
    var summary: String?
    var first = false
    let ink: PanelInk

    var body: some View {
        HStack(spacing: 12) {
            Group {
                switch icon {
                case let .symbol(name): Image(systemName: name).resizable().scaledToFit()
                case let .mark(glyph): glyph
                }
            }
            .frame(width: 20, height: 20)
            .frame(width: 22)
            .foregroundStyle(ink.dim)
            VStack(alignment: .leading, spacing: 0) {
                Text(name).panelFont(12.5, .medium).foregroundStyle(ink.fg)
                if let summary {
                    Text(summary).panelFont(11).foregroundStyle(ink.dim).panelLineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(ink.dim)
        }
        .padding(.leading, 12)
        .padding(.trailing, 14)
        .padding(.vertical, 8)
        .frame(maxWidth: .infinity, minHeight: 54, alignment: .leading)
        .overlay(alignment: .top) {
            if !first { PanelDottedRule(ink: ink) }
        }
        .contentShape(.rect)
    }
}

/// A card's foot note, under the card, as page.html's set-foot.
struct PanelSettingFoot: View {
    let words: String
    let ink: PanelInk

    var body: some View {
        Text(words)
            .panelFont(11)
            .foregroundStyle(ink.dim)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 14)
            .padding(.top, -8)
    }
}

/// A setting's words on the left and its control on the right, over what the setting does when that needs saying; an
/// option whose setting is off reads faint and takes no change, as page.html's sheet draws it.
struct PanelSettingControlRow<Control: View>: View {
    let label: String
    var note: String?
    var dimmed = false
    let ink: PanelInk
    @ViewBuilder let control: Control

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: px(8)) {
                Text(label)
                    .panelFont(12)
                    .foregroundStyle(ink.fg)
                    .opacity(dimmed ? 0.4 : 1)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.vertical, px(4))
                    .accessibilityHidden(true)
                Spacer(minLength: px(8))
                control.disabled(dimmed).opacity(dimmed ? 0.4 : 1)
            }
            .frame(minHeight: panelSheetTarget)
            if let note {
                Text(note).panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
                    .padding(.top, -6)
                    .padding(.bottom, 10)
            }
        }
    }
}

/// The guide line beside an option: down the row's height, or to its elbow for the last of its run, the elbow a short
/// line out to the option.
private struct PanelGuideMark: Shape {
    let guide: PanelGuide
    /// How far down the elbow is; nil for the row's middle.
    let elbow: CGFloat?

    func path(in rect: CGRect) -> Path {
        let turn = elbow.map { rect.minY + $0 } ?? rect.midY
        var path = Path()
        path.move(to: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.minX, y: guide == .end ? turn : rect.maxY))
        path.move(to: CGPoint(x: rect.minX, y: turn))
        path.addLine(to: CGPoint(x: rect.maxX, y: turn))
        return path
    }
}

/// A setting's switch: the system's, drawn at page.html's small size in the panel's lit green. Its label is for
/// VoiceOver only; the row shows its own words beside it.
struct PanelSettingSwitch: View {
    let label: String
    let isOn: Binding<Bool>
    let ink: PanelInk

    var body: some View {
        Toggle(label, isOn: isOn)
            .labelsHidden()
            .tint(ink.lit)
            .scaleEffect(0.72, anchor: .trailing)
    }
}

/// A number setting as page.html draws it: its name with the value beside it, a rail filled up to the knob, and the
/// range's ends under the rail, or the name of every stop where it has few. A drag that sets off from the knob along the rail moves the value in the rail's steps,
/// by as far as the finger has come, and saves it once let go. A drag that sets off up or down, from the knob or
/// anywhere else on the row, scrolls the page, and a touch that goes nowhere changes nothing.
struct PanelSettingRail: View {
    /// How far down the row its name's middle is, where an option's guide line meets it.
    static let elbow: CGFloat = 20

    let label: String
    let value: Double
    let scale: PanelTickScale
    let figure: (Double) -> String
    /// The stops by name, one to each step of the scale, each marked on the rail; empty for a long range.
    var stops: [String] = []
    let ink: PanelInk
    let save: (Double) -> Void
    @State private var dragged: Double?
    /// The value the drag in hand set off from, kept for the whole drag whatever the Mac answers meanwhile.
    @State private var grabbed: Double?
    @Environment(\.isEnabled) private var isEnabled

    private let knob = px(16)
    /// Narrower than a tap so that a drag beside it reaches the page's scroll.
    private let thumb: CGFloat = 30

    var body: some View {
        let shown = dragged ?? value
        VStack(spacing: 0) {
            HStack(spacing: px(8)) {
                Text(label).panelFont(12).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: px(8))
                Text(figure(shown)).panelFont(12, .semibold).monospacedDigit()
            }
            .foregroundStyle(ink.fg)
            GeometryReader { row in rail(shown, travel: row.size.width - knob) }
                .frame(height: px(24))
                .padding(.horizontal, 1)
            Group {
                if stops.isEmpty {
                    HStack {
                        Text(figure(scale.range.lowerBound))
                        Spacer()
                        Text(figure(scale.range.upperBound))
                    }
                } else {
                    stopNames(at: scale.nearest(shown))
                }
            }
            .panelFont(10)
            .foregroundStyle(ink.dim)
            .padding(.top, -2)
        }
        .padding(.top, 12)
        .padding(.bottom, 8)
        .accessibilityElement()
        .accessibilityLabel(label)
        .accessibilityValue(figure(shown))
        .accessibilityAdjustableAction { direction in
            guard isEnabled else { return }
            // The Mac keeps some values past the rail's end: a step from there never goes the other way.
            switch direction {
            case .increment:
                let next = scale.nearest(value + scale.step)
                if next > value { save(next) }
            case .decrement:
                let next = scale.nearest(value - scale.step)
                if next < value { save(next) }
            @unknown default: break
            }
        }
    }

    /// Each stop's name under its mark, the two ends' names flush with the rail's.
    private func stopNames(at stop: Double) -> some View {
        GeometryReader { row in
            let travel = row.size.width - 2 - knob
            ForEach(stops.indices, id: \.self) { index in
                let edge: Alignment = index == 0 ? .leading : index == stops.count - 1 ? .trailing : .center
                let middle = 1 + knob / 2 + travel * scale.fraction(of: Double(index))
                Text(stops[index])
                    .fontWeight(Double(index) == stop ? .semibold : .regular)
                    .foregroundStyle(Double(index) == stop ? ink.fg : ink.dim)
                    .fixedSize()
                    .frame(width: 0, alignment: edge)
                    .offset(x: edge == .leading ? 1 : edge == .trailing ? row.size.width - 1 : middle)
            }
        }
        .frame(height: px(13))
    }

    /// The rail, its fill and its knob, which has `travel` points to go from one end of the range to the other.
    private func rail(_ shown: Double, travel: CGFloat) -> some View {
        let along = travel * scale.fraction(of: shown)
        return ZStack(alignment: .leading) {
            RoundedRectangle(cornerRadius: px(2)).fill(ink.fg.opacity(0.14)).frame(height: px(4))
            RoundedRectangle(cornerRadius: px(2)).fill(ink.lit).frame(width: along + knob / 2, height: px(4))
            ForEach(stops.indices, id: \.self) { index in
                Circle().fill(ink.fg.opacity(0.45)).frame(width: 3, height: 3)
                    .offset(x: knob / 2 - 1.5 + travel * scale.fraction(of: Double(index)))
            }
            Circle()
                .fill(.white)
                .overlay(Circle().stroke(.black.opacity(0.2), lineWidth: 0.5))
                .shadow(color: .black.opacity(0.27), radius: 1.5, y: 1)
                .frame(width: knob, height: knob)
                .offset(x: along)
            PanelRailThumb { moved in
                guard isEnabled else { return }
                let from = grabbed ?? value
                grabbed = from
                dragged = scale.value(from: from, draggedBy: moved / travel)
            } ended: { letGo in
                if letGo, let dragged { save(dragged) }
                dragged = nil
                grabbed = nil
            }
            .frame(width: thumb, height: panelSheetTarget)
            .offset(x: along + (knob - thumb) / 2)
        }
        .frame(height: px(24))
    }
}

/// The rail's knob under the finger: a drag that sets off along the rail is its own, and one that sets off up or
/// down is left to the page's scroll. It is a UIKit view because a SwiftUI gesture also takes a touch that comes down
/// a fingertip outside its shape, and holds the page's scroll for as long as it has the touch.
private struct PanelRailThumb: UIViewRepresentable {
    /// How far along the rail the drag has come from where it set off, in points.
    let moved: (CGFloat) -> Void
    /// The drag is over: let go, or taken away by the system when false.
    let ended: (_ letGo: Bool) -> Void

    func makeCoordinator() -> Drag { Drag(moved: moved, ended: ended) }

    func makeUIView(context: Context) -> UIView {
        let view = UIView()
        let pan = UIPanGestureRecognizer(target: context.coordinator, action: #selector(Drag.panned))
        pan.maximumNumberOfTouches = 1
        pan.delegate = context.coordinator
        view.addGestureRecognizer(pan)
        return view
    }

    func updateUIView(_ view: UIView, context: Context) {
        context.coordinator.moved = moved
        context.coordinator.ended = ended
    }

    @MainActor
    final class Drag: NSObject, UIGestureRecognizerDelegate {
        var moved: (CGFloat) -> Void
        var ended: (Bool) -> Void
        /// The finger the drag follows and where it touched down, across the window: the thumb moves under it, so its
        /// own view is no measure, and the pan's own travel leaves out the stretch before the drag began.
        private weak var finger: UITouch?
        private var down: CGFloat = 0

        init(moved: @escaping (CGFloat) -> Void, ended: @escaping (Bool) -> Void) {
            self.moved = moved
            self.ended = ended
        }

        func gestureRecognizer(_ recognizer: UIGestureRecognizer, shouldReceive touch: UITouch) -> Bool {
            // A second finger on the thumb is left out of a drag in hand.
            if let finger, finger.phase != .ended, finger.phase != .cancelled { return false }
            finger = touch
            down = touch.location(in: nil).x
            return true
        }

        func gestureRecognizerShouldBegin(_ recognizer: UIGestureRecognizer) -> Bool {
            // Safe: this delegate is set on the thumb's pan recognizer alone.
            let velocity = (recognizer as! UIPanGestureRecognizer).velocity(in: nil)
            return abs(velocity.x) > abs(velocity.y)
        }

        @objc func panned(_ pan: UIPanGestureRecognizer) {
            switch pan.state {
            case .began, .changed: moved(pan.location(in: nil).x - down)
            case .ended: ended(true)
            case .cancelled: ended(false)
            default: break
            }
        }
    }
}

/// page.html's Text size stepper: minus, the size, plus; each end leaves its button off.
struct PanelTextSizeStepper: View {
    let size: PanelTextSize
    let ink: PanelInk
    let save: (PanelTextSize) -> Void

    var body: some View {
        HStack(spacing: 0) {
            step("−", "Smaller text size", to: size.smaller)
            Text(size.figure)
                .panelFont(11, .semibold, mono: true)
                .monospacedDigit()
                .foregroundStyle(ink.fg)
                .padding(.horizontal, px(2))
                .frame(minWidth: px(34), minHeight: px(26))
                .overlay(alignment: .leading) { Rectangle().fill(ink.fg.opacity(0.12)).frame(width: 0.5) }
                .overlay(alignment: .trailing) { Rectangle().fill(ink.fg.opacity(0.12)).frame(width: 0.5) }
                .accessibilityLabel("Text size")
                .accessibilityValue(size.figure)
            step("+", "Larger text size", to: size.larger)
        }
        .background {
            // The box stays 26 high as on page.html. Each button keeps the full sheet tap target.
            RoundedRectangle(cornerRadius: px(7))
                .fill(ink.fg.opacity(0.05))
                .strokeBorder(ink.fg.opacity(0.16), lineWidth: 0.5)
                .frame(height: px(26))
        }
    }

    private func step(_ glyph: String, _ label: String, to next: PanelTextSize?) -> some View {
        Button {
            if let next { save(next) }
        } label: {
            Text(glyph)
                .panelFont(13, .medium)
                .foregroundStyle(ink.fg)
                .frame(width: panelSheetTarget, height: panelSheetTarget)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(next == nil)
        .opacity(next == nil ? 0.35 : 1)
        .accessibilityLabel(label)
    }
}

/// A choice setting: its current option in page.html's small box, which opens the options as a menu.
struct PanelSettingMenu: View {
    let label: String
    let options: [(value: String, label: String)]
    let current: String
    let ink: PanelInk
    let pick: (String) -> Void

    var body: some View {
        let shown = options.first { $0.value == current }?.label ?? current
        Menu {
            Picker(label, selection: Binding(get: { current }, set: pick)) {
                ForEach(options, id: \.value) { option in Text(option.label).tag(option.value) }
            }
        } label: {
            HStack(spacing: 4) {
                Text(shown).panelFont(11, .medium).foregroundStyle(ink.fg)
                Image(systemName: "chevron.up.chevron.down")
                    .font(.system(size: px(8), weight: .semibold))
                    .foregroundStyle(ink.dim)
            }
            .padding(.horizontal, px(6))
            .frame(height: px(24))
            .background(ink.fg.opacity(0.05), in: .rect(cornerRadius: px(7)))
            .overlay(RoundedRectangle(cornerRadius: px(7)).strokeBorder(ink.fg.opacity(0.16), lineWidth: 0.5))
            .frame(minHeight: panelSheetTarget)
            .contentShape(.rect)
        }
        .tint(ink.fg)
        .accessibilityLabel(label)
        .accessibilityValue(shown)
    }
}
