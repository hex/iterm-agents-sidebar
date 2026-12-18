// ABOUTME: A frozen camera image and the strokes and text added to it in top-left pixel coordinates.
// ABOUTME: Editing and burning use the same Core Text line breaks, independent of the view's zoom.
import CoreGraphics
import CoreText
import Foundation

public struct ShotCanvas: Sendable {
    public enum Item: Equatable, Sendable {
        case stroke([CGPoint])
        case text(String, CGPoint)
    }

    public enum Edit: Equatable, Sendable {
        case applied, thinned
        case strokeLimit, textLimit, characterLimit, lineLimit
        case emptyStroke, noSuchText
    }

    private let image: CGImage
    public private(set) var items: [Item] = []

    public init(_ image: CGImage) {
        self.image = image
    }

    public var frozen: CGImage { image }

    /// The text item's transparent pixels for the editor, with the same line breaks and outline as the burn.
    public func textPreview(_ text: String) -> CGImage? {
        guard let lines = lines(text) else { return nil }
        let font = font
        let advance = CTFontGetAscent(font) + CTFontGetDescent(font) + CTFontGetLeading(font)
        let height = Int(ceil(advance * CGFloat(lines.count) + weight))
        let width = lines.map { CTLineGetTypographicBounds($0, nil, nil, nil) }.max() ?? 0
        guard let context = CGContext(data: nil, width: Int(ceil(min(width + weight * 2, wrapWidth))), height: height,
                                      bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        context.setLineWidth(weight)
        context.setLineJoin(.round)
        draw(lines, at: CGPoint(x: 0, y: image.height - height), in: context)
        return context.makeImage()
    }

    private var edge: CGFloat { CGFloat(max(image.width, image.height)) }
    private var weight: CGFloat { edge * 0.008 }
    private var wrapWidth: CGFloat { CGFloat(image.width) * 0.60 }
    private var textCount: Int {
        items.reduce(into: 0) { count, item in
            if case .text = item { count += 1 }
        }
    }
    public var drawSpent: Bool { items.count - textCount >= 200 }
    public var textSpent: Bool { textCount >= 12 }

    public mutating func addStroke(_ points: [CGPoint]) -> Edit {
        guard !drawSpent else { return .strokeLimit }
        guard !points.isEmpty else { return .emptyStroke }
        if points.count > 2000 {
            items.append(.stroke((0..<2000).map { points[$0 * (points.count - 1) / 1999] }))
            return .thinned
        }
        items.append(.stroke(points))
        return .applied
    }

    public mutating func addText(_ text: String, at position: CGPoint) -> Edit {
        guard !textSpent else { return .textLimit }
        return putText(text, position, replacing: nil)
    }

    /// Moving or rewriting an item keeps its place in the drawing and undo order.
    public mutating func editText(at index: Int, to text: String, position: CGPoint) -> Edit {
        guard items.indices.contains(index), case .text = items[index] else { return .noSuchText }
        return putText(text, position, replacing: index)
    }

    private mutating func putText(_ text: String, _ position: CGPoint, replacing index: Int?) -> Edit {
        guard text.count <= 80 else { return .characterLimit }
        guard lines(text) != nil else { return .lineLimit }
        let item = Item.text(text, position)
        if let index { items[index] = item } else { items.append(item) }
        return .applied
    }

    public mutating func undo() {
        _ = items.popLast()
    }

    private var font: CTFont {
        let size = edge * 0.05
        guard let system = CTFontCreateUIFontForLanguage(.system, size, nil) else {
            preconditionFailure("CTFontCreateUIFontForLanguage failed for the system font at size \(size)")
        }
        guard let bold = CTFontCreateCopyWithSymbolicTraits(system, 0, nil, .boldTrait, .boldTrait) else {
            preconditionFailure("CTFontCreateCopyWithSymbolicTraits failed for bold at size 0 (inherit \(size))")
        }
        return bold
    }

    /// Empty paragraphs, including a final Return, occupy a line too. Reserve space for the outline.
    private func lines(_ text: String) -> [CTLine]? {
        let attributes: [NSAttributedString.Key: Any] = [
            .init(kCTFontAttributeName as String): font,
            .init(kCTForegroundColorFromContextAttributeName as String): true,
        ]
        var result: [CTLine] = []
        for paragraph in text.split(omittingEmptySubsequences: false, whereSeparator: \.isNewline) {
            let string = NSAttributedString(string: String(paragraph), attributes: attributes)
            let typesetter = CTTypesetterCreateWithAttributedString(string)
            var start = 0
            repeat {
                guard result.count < 3 else { return nil }
                let length = CTTypesetterSuggestLineBreak(typesetter, start, wrapWidth - weight)
                guard length > 0 || string.length == 0 else { return nil }
                result.append(CTTypesetterCreateLine(typesetter, CFRange(location: start, length: length)))
                start += length
            } while start < string.length
        }
        return result
    }

    /// Core Graphics draws the image upright. Convert only the annotations to its bottom-left coordinates.
    public func burn() -> Result<CGImage, PhotoPreparationFailure> {
        guard let space = CGColorSpace(name: CGColorSpace.sRGB) else {
            return .failure(.colorSpace)
        }
        return burn(in: CGContext(data: nil, width: image.width, height: image.height, bitsPerComponent: 8,
                                  bytesPerRow: 0, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
    }

    func burn(in context: CGContext?) -> Result<CGImage, PhotoPreparationFailure> {
        guard let context else {
            return .failure(.bitmap)
        }
        context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        context.setLineWidth(weight)
        context.setLineCap(.round)
        context.setLineJoin(.round)
        for item in items {
            switch item {
            case let .stroke(points):
                context.saveGState()
                context.translateBy(x: 0, y: CGFloat(image.height))
                context.scaleBy(x: 1, y: -1)
                if points.count == 1 {
                    context.setFillColor(red: 1, green: 149.0 / 255, blue: 0, alpha: 1)
                    context.fillEllipse(in: CGRect(origin: points[0], size: .zero).insetBy(dx: -weight / 2, dy: -weight / 2))
                } else {
                    context.setStrokeColor(red: 1, green: 149.0 / 255, blue: 0, alpha: 1)
                    context.beginPath()
                    context.addLines(between: points)
                    context.strokePath()
                }
                context.restoreGState()
            case let .text(text, position):
                guard let lines = lines(text) else {
                    return .failure(.textLayout)
                }
                draw(lines, at: position, in: context)
            }
        }
        guard let drawn = context.makeImage() else {
            return .failure(.drawing)
        }
        return .success(drawn)
    }

    private func draw(_ lines: [CTLine], at position: CGPoint, in context: CGContext) {
        let font = font
        let advance = CTFontGetAscent(font) + CTFontGetDescent(font) + CTFontGetLeading(font)
        let top = CGFloat(image.height) - position.y
        context.saveGState()
        context.clip(to: CGRect(x: position.x, y: 0, width: wrapWidth, height: top))
        context.setStrokeColor(gray: 0, alpha: 1)
        context.setFillColor(gray: 1, alpha: 1)
        context.textMatrix = .identity
        for mode: CGTextDrawingMode in [.stroke, .fill] {
            context.setTextDrawingMode(mode)
            var baseline = top - weight / 2 - CTFontGetAscent(font)
            for line in lines {
                context.textPosition = CGPoint(x: position.x + weight / 2, y: baseline)
                CTLineDraw(line, context)
                baseline -= advance
            }
        }
        context.restoreGState()
    }
}
