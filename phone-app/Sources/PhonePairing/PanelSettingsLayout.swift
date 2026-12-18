// ABOUTME: The decisions behind the phone's settings sheet, made as page.html's sheet makes them: which text size the
// ABOUTME: stepper shows and steps to, a child row's guide line and when it applies, tick bar values, closed folds.
import Foundation

/// page.html's Text size stepper: nine sizes from 0.8× to 1.6×, read as the size nearest the saved scale.
public struct PanelTextSize: Equatable, Sendable {
    public static let steps: [Double] = [0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6]
    private let index: Int

    /// The size nearest `scale`; of two as near, the smaller, as page.html's stepper reads it.
    public init(nearest scale: Double) {
        var best = 0
        for (index, step) in Self.steps.enumerated() where abs(step - scale) < abs(Self.steps[best] - scale) {
            best = index
        }
        self.index = best
    }

    private init(index: Int) {
        self.index = index
    }

    public var value: Double { Self.steps[index] }

    /// One step smaller; nil at the smallest size.
    public var smaller: PanelTextSize? { index > 0 ? PanelTextSize(index: index - 1) : nil }

    /// One step larger; nil at the largest size.
    public var larger: PanelTextSize? { index < Self.steps.count - 1 ? PanelTextSize(index: index + 1) : nil }

    /// The size as page.html writes it: two places with a final 0 dropped, so "1.0×" and "1.1×".
    public var figure: String {
        var places = String(format: "%.2f", value)
        if places.hasSuffix("0") { places.removeLast() }
        return places + "×"
    }
}

/// The guide line page.html draws beside an option row: on into the next row, or ending at this row's middle.
public enum PanelGuide: Equatable, Sendable {
    case through, end

    /// For rows in order, each named by the setting it needs (nil for a row of its own): an option's guide runs on
    /// while the next row needs the same setting and ends at the last of that run; a row of its own has none.
    public static func guides<Setting: Equatable>(_ needs: [Setting?]) -> [PanelGuide?] {
        needs.indices.map { index in
            guard let setting = needs[index] else { return nil }
            return index + 1 < needs.count && needs[index + 1] == setting ? .through : .end
        }
    }
}

/// What an option row needs before it applies, as page.html's settingOn reads it: a switch that is on, or a pick that is
/// not "off". A setting the Mac's answer lacks is neither.
public enum PanelSettingNeed: Equatable, Sendable {
    case switchOn(PanelToggle)
    /// project_commands at any place but off.
    case projectCommandsNotOff

    public func isMet(in values: [String: PanelSetting]) -> Bool {
        switch self {
        case let .switchOn(toggle):
            if case let .toggle(_, on)? = values[toggle.rawValue] { return on }
        case .projectCommandsNotOff:
            if case let .projectCommands(place)? = values["project_commands"] { return place != .off }
        }
        return false
    }
}

/// A number setting's tick bar: how far across its value fills the bar, and the value a drag lands on, in steps
/// counted from the range's start, as page.html's range input counts them.
public struct PanelTickScale: Equatable, Sendable {
    public let range: ClosedRange<Double>
    public let step: Double

    public init(range: ClosedRange<Double>, step: Double) {
        precondition(step > 0 && range.upperBound > range.lowerBound,
                     "a tick bar needs a positive step over a range that is not empty, not \(step) over \(range)")
        self.range = range
        self.step = step
    }

    /// How far across the bar `value` fills it, from 0 to 1.
    public func fraction(of value: Double) -> Double {
        min(max((value - range.lowerBound) / (range.upperBound - range.lowerBound), 0), 1)
    }

    /// The step nearest `value` within the range, with the floating point sum's stray last digits dropped.
    public func nearest(_ value: Double) -> Double {
        let clamped = min(max(value, range.lowerBound), range.upperBound)
        let steps = ((clamped - range.lowerBound) / step).rounded()
        let landed = ((range.lowerBound + steps * step) * 1e9).rounded() / 1e9
        return min(landed, range.upperBound)
    }

    /// The value a drag reaches from `start` once the finger has come `fraction` of the bar's length along it, back
    /// when negative. The drag sets off from where the thumb is drawn: the step nearest `start` within the range.
    public func value(from start: Double, draggedBy fraction: Double) -> Double {
        nearest(nearest(start) + fraction * (range.upperBound - range.lowerBound))
    }
}

/// The settings cards the Mac keeps folded, sheet_folds, as page.html reads and writes them.
public struct PanelSheetFolds: Equatable, Sendable {
    /// The folds a Mac whose answer has no sheet_folds keeps closed.
    public static let unsaid = ["on_card"]
    private let closed: [String]

    /// `saved` is the Mac's sheet_folds; nil when its answer has none.
    public init(saved: [String]?) {
        closed = saved ?? Self.unsaid
    }

    public func isOpen(_ fold: String) -> Bool {
        !closed.contains(fold)
    }

    /// The sheet_folds to save once a tap on `fold`'s title opens or closes it: every other fold as it was.
    public func toggling(_ fold: String) -> [String] {
        isOpen(fold) ? closed + [fold] : closed.filter { $0 != fold }
    }
}
