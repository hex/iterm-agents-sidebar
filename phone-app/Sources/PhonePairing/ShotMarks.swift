// ABOUTME: The phone reads each camera mark independently, in fractions of the photo the model saw.
// ABOUTME: The answer overlay uses the frozen shot's own pixels, with the origin at the top left.
import CoreGraphics
import Foundation

public enum ShotMark: Equatable, Sendable {
    case box(CGRect, label: String?)
    case ring(CGRect, label: String?)
    case arrow(from: CGPoint, to: CGPoint, label: String?)
    case label(CGPoint, text: String)
}

public struct ShotMarks: Sendable {
    public static func parse(_ values: [Any]) -> [ShotMark] {
        var marks: [ShotMark] = []
        for value in values {
            if let fields = value as? [String: Any], let mark = parseMark(fields) {
                marks.append(mark)
                if marks.count == 16 { break }
            }
        }
        return marks
    }

    private static func unit(_ value: Any?) -> CGFloat? {
        guard let number = value.flatMap(strictDouble), number.isFinite, (0...1).contains(number) else { return nil }
        return CGFloat(number)
    }

    private static func point(_ value: Any?) -> CGPoint? {
        guard let pair = value as? [Any], pair.count == 2, let x = unit(pair[0]), let y = unit(pair[1]) else { return nil }
        return CGPoint(x: x, y: y)
    }

    /// The Mac counts Unicode code points after removing controls and bidi overrides and trimming the ends.
    private static func caption(_ value: Any?) -> String? {
        guard let raw = value as? String else { return nil }
        let scalars = raw.unicodeScalars.filter {
            $0.properties.generalCategory != .control && !(0x202A...0x202E).contains($0.value)
                && !(0x2066...0x2069).contains($0.value)
        }
        let text = String(scalars).trimmingCharacters(in: .whitespacesAndNewlines)
        return (1...40).contains(text.unicodeScalars.count) ? text : nil
    }

    private static func parseMark(_ fields: [String: Any]) -> ShotMark? {
        guard let kind = fields["kind"] as? String else { return nil }
        let label = caption(fields["label"])
        if fields["label"] != nil && label == nil { return nil }
        if kind == "arrow" {
            guard let from = point(fields["from"]), let to = point(fields["to"]) else { return nil }
            return .arrow(from: from, to: to, label: label)
        }
        guard let x = unit(fields["x"]), let y = unit(fields["y"]) else { return nil }
        if kind == "label" {
            guard let text = caption(fields["text"]) else { return nil }
            return .label(CGPoint(x: x, y: y), text: text)
        }
        guard let w = unit(fields["w"]), let h = unit(fields["h"]), w > 0, h > 0,
              x + w <= 1, y + h <= 1 else { return nil }
        let rect = CGRect(x: x, y: y, width: w, height: h)
        switch kind {
        case "box": return .box(rect, label: label)
        case "ring": return .ring(rect, label: label)
        default: return nil
        }
    }

    public enum Shape: Equatable, Sendable {
        case box(CGRect)
        case ellipse(CGRect)
        /// The shaft runs from start to tip. The head runs from left through the same tip to right.
        case arrow(from: CGPoint, to: CGPoint, left: CGPoint, right: CGPoint)
        case pill(center: CGPoint, text: String)
    }

    public let strokeWidth: CGFloat
    public let dash: [CGFloat]
    public let fontSize: CGFloat
    public let shapes: [Shape]

    public init(_ marks: [ShotMark], pixels: CGSize) {
        let edge = max(pixels.width, pixels.height)
        strokeWidth = edge * 0.006
        dash = [edge * 0.018, edge * 0.01]
        fontSize = edge * 0.03
        let scale = CGAffineTransform(scaleX: pixels.width, y: pixels.height)
        var shapes: [Shape] = []
        for mark in marks {
            switch mark {
            case let .box(rect, label), let .ring(rect, label):
                let bounds = rect.applying(scale)
                if case .box = mark { shapes.append(.box(bounds)) } else { shapes.append(.ellipse(bounds)) }
                if let label { shapes.append(.pill(center: bounds.origin, text: label)) }
            case let .arrow(from, to, label):
                let start = from.applying(scale), tip = to.applying(scale)
                shapes.append(Self.arrow(start, tip, depth: edge * 0.03))
                if let label { shapes.append(.pill(center: start, text: label)) }
            case let .label(point, text):
                shapes.append(.pill(center: point.applying(scale), text: text))
            }
        }
        self.shapes = shapes
    }

    /// Build the head along the shaft in pixels so a non-square photo cannot skew its angle.
    private static func arrow(_ start: CGPoint, _ tip: CGPoint, depth: CGFloat) -> Shape {
        let dx = tip.x - start.x, dy = tip.y - start.y
        let length = hypot(dx, dy)
        let factor = length > 0 ? min(depth / length, 1) : 0
        let x = dx * factor, y = dy * factor
        let base = CGPoint(x: tip.x - x, y: tip.y - y)
        return .arrow(from: start, to: tip,
                      left: CGPoint(x: base.x + y / 2, y: base.y - x / 2),
                      right: CGPoint(x: base.x - y / 2, y: base.y + x / 2))
    }
}
