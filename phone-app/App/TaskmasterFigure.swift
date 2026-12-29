// ABOUTME: The Mac panel's taskmaster, a hooded monk with a visor, drawn from page.html's own paths: the icon that says
// ABOUTME: whether it is on, the figure that sits on a card of the list, and its one-ink mark for a menu.
import PhonePairing
import SwiftUI

/// Grey with a dark visor while it is off, green with a white one while it is on, and a light along the visor while the
/// model works. The inside of the hood is dark and the face light in both themes, so it never turns into its negative.
struct TaskmasterIcon: View {
    enum Mood: Equatable {
        case off, on, deciding

        init(_ taskmaster: PanelTaskmaster) {
            self = !taskmaster.on ? .off : taskmaster.deciding == nil ? .on : .deciding
        }
    }

    let mood: Mood
    let ink: PanelInk
    /// The points one unit of page.html's 24-unit drawing takes.
    let unit: CGFloat
    /// Seated on a card it has feet, turns its face down to the card and blinks now and then.
    var seated = false
    @Environment(\.accessibilityReduceMotion) private var still
    @State private var blinks = 0

    private static let dark = Color(.sRGB, red: 0x1c / 255, green: 0x1c / 255, blue: 0x1e / 255)
    private static let light = Color(.sRGB, red: 0xf7 / 255, green: 0xf7 / 255, blue: 0xfa / 255)
    private static let paleFace = Color(.sRGB, red: 0xc7 / 255, green: 0xc7 / 255, blue: 0xcc / 255)
    private static let offVisor = Color(.sRGB, red: 0x55 / 255, green: 0x55 / 255, blue: 0x5a / 255)

    var body: some View {
        let hood = mood == .off ? ink.hoodOff : ink.hoodOn
        ZStack(alignment: .topLeading) {
            if seated {
                ForEach([8.3, 15.7], id: \.self) { x in
                    Ellipse().fill(hood).overlay(Ellipse().fill(.black.opacity(0.28)))
                        .frame(width: 4.6 * unit, height: 5.8 * unit)
                        .offset(x: (x - 2.3) * unit, y: 21.7 * unit)
                }
            }
            ZStack(alignment: .topLeading) {
                part(PanelMark.hood).fill(hood)
                part(PanelMark.inside).fill(Self.dark)
                front.offset(x: seated ? -0.5 * unit : 0, y: seated ? 0.9 * unit : 0)
            }
            .rotationEffect(.degrees(seated ? -1.75 : 0), anchor: UnitPoint(x: 0.5, y: 23.0 / 24.0))
        }
        .frame(width: 24 * unit, height: (seated ? 28 : 24) * unit, alignment: .topLeading)
        .task(id: blinking) {
            while blinking, !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(5)) } catch { return }
                blinks += 1
            }
        }
        .accessibilityHidden(true)
    }

    private var blinking: Bool { seated && mood == .on && !still }

    private var front: some View {
        ZStack(alignment: .topLeading) {
            part(PanelMark.face).fill(mood == .off ? Self.paleFace : Self.light)
            part(PanelMark.mouth).stroke(Self.dark, style: StrokeStyle(lineWidth: 0.8 * unit, lineCap: .round))
            part(PanelMark.visor)
                .fill((mood == .off ? Self.offVisor : Self.light).opacity(mood == .deciding ? 0.38 : 1))
                // The visor shuts like an eyelid, twice.
                .keyframeAnimator(initialValue: 1.0, trigger: blinks) { visor, open in
                    visor.scaleEffect(y: open, anchor: UnitPoint(x: 0.5, y: 11.65 / 24))
                } keyframes: { _ in
                    LinearKeyframe(0.08, duration: 0.1)
                    LinearKeyframe(1, duration: 0.13)
                    LinearKeyframe(1, duration: 0.1)
                    LinearKeyframe(0.08, duration: 0.1)
                    LinearKeyframe(1, duration: 0.12)
                }
            if mood == .deciding { VisorLight(shape: part(PanelMark.visorLight), color: Self.light, travel: 3.45 * unit, still: still) }
        }
        .frame(width: 24 * unit, height: 24 * unit, alignment: .topLeading)
    }

    private func part(_ data: String) -> some Shape { PanelMark.Glyph(box: 24, d: data).size(width: 24 * unit, height: 24 * unit) }
}

/// The light that runs along the visor from one end to the other and back while the model works.
private struct VisorLight<Light: Shape>: View {
    let shape: Light
    let color: Color
    let travel: CGFloat
    let still: Bool
    @State private var atEnd = false

    var body: some View {
        shape.fill(color)
            .offset(x: still ? 0 : atEnd ? travel : -travel)
            .onAppear {
                guard !still else { return }
                withAnimation(.easeInOut(duration: 1.1).repeatForever(autoreverses: true)) { atEnd = true }
            }
    }
}

extension PanelMark.Glyph {
    /// The mark as a menu item's icon, which must be an image; the menu gives it its ink.
    @MainActor func menuIcon(side: CGFloat = 20) -> UIImage {
        let square = CGRect(x: 0, y: 0, width: side, height: side)
        return UIGraphicsImageRenderer(bounds: square).image { _ in
            UIColor.black.setFill()
            UIBezierPath(cgPath: path(in: square).cgPath).fill()
        }.withRenderingMode(.alwaysTemplate)
    }
}

// MARK: - On the list

/// The card sets the figure's distance from the right, even when it sits on an answer.
private struct TaskmasterSeat: PreferenceKey {
    struct Value {
        var card: Anchor<CGRect>?
        var answer: Anchor<CGRect>?
    }

    static var defaultValue: Value { Value() }

    static func reduce(value: inout Value, nextValue: () -> Value) {
        let next = nextValue()
        value.card = value.card ?? next.card
        value.answer = value.answer ?? next.answer
    }
}

extension View {
    /// Marks the card the taskmaster's figure sits on.
    func taskmasterSeat(_ taken: Bool) -> some View {
        transformAnchorPreference(key: TaskmasterSeat.self, value: .bounds) { seat, bounds in
            if taken { seat.card = bounds }
        }
    }

    func taskmasterAnswer(_ chosen: Bool) -> some View {
        anchorPreference(key: TaskmasterSeat.self, value: .bounds) { .init(answer: chosen ? $0 : nil) }
    }

    /// Draws the figure on the marked card of the list, its feet over the card's top edge; it goes to the next card it
    /// sits on in one hop. It scrolls with the cards and takes no touch.
    func taskmasterFigure(_ taskmaster: PanelTaskmaster?, on seat: String?, ink: PanelInk) -> some View {
        overlayPreferenceValue(TaskmasterSeat.self) { anchors in
            if let taskmaster, let seat, let card = anchors.card {
                TaskmasterOnCard(taskmaster: taskmaster, seat: seat, card: card, answer: anchors.answer, ink: ink)
            }
        }
    }
}

private struct TaskmasterOnCard: View {
    let taskmaster: PanelTaskmaster
    let seat: String
    let card: Anchor<CGRect>
    let answer: Anchor<CGRect>?
    let ink: PanelInk
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        GeometryReader { list in
            let edge = list[card]
            let top = still ? edge.minY : (answer.map { list[$0].minY } ?? edge.minY)
            // page.html's figure is 28 by 32 pixels, 28 in from the card's right edge, and rises 27 over its top.
            TaskmasterIcon(mood: .init(taskmaster), ink: ink, unit: px(28) / 24, seated: true)
                .offset(x: edge.maxX - px(56), y: top - px(27))
                .animation(still ? nil : .spring(duration: 0.42, bounce: 0.3), value: seat)
                .animation(still ? nil : .spring(duration: 0.42, bounce: 0.3), value: answer != nil)
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}
