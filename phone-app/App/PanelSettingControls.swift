// ABOUTME: The pieces the settings sheet is drawn from, in page.html's own language at the phone's 14/13 scale: a topic
// ABOUTME: card that may fold, a row with its dotted rule or guide line, the small switch, the tick bar, the stepper, the menu.
import PhonePairing
import SwiftUI
import UIKit

/// One topic of the settings as a card: its title, which folds the card when it is a fold's, then its rows.
struct PanelSettingCard<Content: View>: View {
    /// The card's title; nil for a card that only holds a line or two, such as the sheet's reading.
    let title: String?
    let ink: PanelInk
    /// Whether the rows show and what a tap on the title does, for a card that folds; nil for one that never folds.
    var fold: (open: Bool, toggle: () -> Void)?
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let title {
                if let fold {
                    Button(action: fold.toggle) { head(title, open: fold.open) }
                        .buttonStyle(.plain)
                        .accessibilityValue(fold.open ? "open" : "folded")
                } else {
                    head(title, open: nil).accessibilityAddTraits(.isHeader)
                }
            }
            if fold?.open ?? true { content }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: px(8)))
        .overlay(RoundedRectangle(cornerRadius: px(8)).strokeBorder(ink.rule, lineWidth: 1))
        .clipShape(.rect(cornerRadius: px(8)))
    }

    /// The title line, with the chevron a fold turns: right while folded, down while open.
    private func head(_ title: String, open: Bool?) -> some View {
        HStack(spacing: px(8)) {
            Text(title).panelFont(12.5, .semibold).foregroundStyle(ink.fg)
            Spacer(minLength: 0)
            if let open {
                Image(systemName: "chevron.right")
                    .font(.system(size: px(10), weight: .semibold))
                    .foregroundStyle(ink.dim)
                    .rotationEffect(.degrees(open ? 90 : 0))
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, px(10))
        .frame(maxWidth: .infinity, minHeight: px(34), alignment: .leading)
        .contentShape(.rect)
    }
}

/// A row of a card: a row of its own opens under a dotted rule; a setting's option hangs from the guide line instead.
struct PanelSettingLine<Content: View>: View {
    /// The guide line of an option row; nil for a row of its own.
    let guide: PanelGuide?
    let ink: PanelInk
    @ViewBuilder let content: Content

    var body: some View {
        content
            .padding(.leading, px(guide == nil ? 10 : 22))
            .padding(.trailing, px(10))
            .padding(.vertical, px(5))
            .frame(maxWidth: .infinity, minHeight: px(34), alignment: .leading)
            .overlay(alignment: .top) {
                if guide == nil { PanelDottedRule(ink: ink) }
            }
            .overlay(alignment: .leading) {
                if let guide {
                    PanelGuideMark(guide: guide)
                        .stroke(ink.fg.opacity(0.14), lineWidth: px(1))
                        .frame(width: px(6))
                        .padding(.leading, px(12))
                        .accessibilityHidden(true)
                }
            }
    }
}

/// The guide line beside an option: down the row's height, or to its middle for the last of its run, with a short
/// elbow out to the option at the middle.
private struct PanelGuideMark: Shape {
    let guide: PanelGuide

    func path(in rect: CGRect) -> Path {
        var path = Path()
        path.move(to: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.minX, y: guide == .end ? rect.midY : rect.maxY))
        path.move(to: CGPoint(x: rect.minX, y: rect.midY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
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

/// A number setting as page.html draws it: a bar of ticks filled up to the value, then the value. The fill's end is
/// the thumb: a drag that sets off from it along the bar moves the value in the bar's steps, by as far as the finger
/// has come, and saves it once let go. A drag that sets off up or down, from the thumb or anywhere else on the row,
/// scrolls the sheet, and a touch that goes nowhere changes nothing.
struct PanelSettingTicks: View {
    let label: String
    let value: Double
    let scale: PanelTickScale
    let figure: (Double) -> String
    let ink: PanelInk
    let save: (Double) -> Void
    @State private var dragged: Double?
    /// The value the drag in hand set off from, kept for the whole drag whatever the Mac answers meanwhile.
    @State private var grabbed: Double?
    @Environment(\.isEnabled) private var isEnabled

    private let width = px(96)
    /// Narrower than a tap so that a drag beside it reaches the sheet's scroll.
    private let thumb: CGFloat = 30

    var body: some View {
        let shown = dragged ?? value
        HStack(spacing: px(8)) {
            ZStack(alignment: .leading) {
                PanelTickBar(fraction: scale.fraction(of: shown), ink: ink).frame(height: px(4))
                PanelTickThumb { along in
                    guard isEnabled else { return }
                    let from = grabbed ?? value
                    grabbed = from
                    dragged = scale.value(from: from, draggedBy: along / width)
                } ended: { letGo in
                    if letGo, let dragged { save(dragged) }
                    dragged = nil
                    grabbed = nil
                }
                .frame(width: thumb, height: panelSheetTarget)
                .offset(x: width * scale.fraction(of: shown) - thumb / 2)
            }
            .frame(width: width, height: panelSheetTarget)
            Text(figure(shown))
                .panelFont(10, .semibold, mono: true)
                .monospacedDigit()
                .foregroundStyle(ink.dim)
                .frame(minWidth: px(30), alignment: .trailing)
        }
        .accessibilityElement()
        .accessibilityLabel(label)
        .accessibilityValue(figure(shown))
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment: save(scale.nearest(value + scale.step))
            case .decrement: save(scale.nearest(value - scale.step))
            @unknown default: break
            }
        }
    }
}

/// The tick bar's thumb under the finger: a drag that sets off along the bar is its own, and one that sets off up or
/// down is left to the sheet's scroll. It is a UIKit view because a SwiftUI gesture also takes a touch that comes down
/// a fingertip outside its shape, and holds the sheet's scroll for as long as it has the touch.
private struct PanelTickThumb: UIViewRepresentable {
    /// How far along the bar the drag has come from where it set off, in points.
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

/// The tick bar: dashes three points on and three off, lit up to `fraction` of the way across.
private struct PanelTickBar: View {
    let fraction: Double
    let ink: PanelInk

    var body: some View {
        Canvas { context, size in
            let dash = px(3)
            var ticks = Path()
            var x: CGFloat = 0
            while x < size.width {
                ticks.addRect(CGRect(x: x, y: 0, width: min(dash, size.width - x), height: size.height))
                x += dash * 2
            }
            context.fill(ticks, with: .color(ink.fg.opacity(0.16)))
            context.clip(to: Path(CGRect(x: 0, y: 0, width: size.width * fraction, height: size.height)))
            context.fill(ticks, with: .color(ink.lit))
        }
        .clipShape(.rect(cornerRadius: px(2)))
        .accessibilityHidden(true)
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
