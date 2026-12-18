// ABOUTME: Turns a picked photo or annotated shot into the JPEG the app sends, its orientation in its pixels: by default at quality
// ABOUTME: 0.5, its long edge stepped down from 2,576 px until it fits in 256 KiB; at full size 2,576 px, at 0.8 and lower
// ABOUTME: until it fits in 3 MiB; then cut by PhotoSegments to the shape the Mac takes.
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// A JPEG the Mac's check_jpeg takes, at most `PhotoEncoding.byteLimit` bytes: only `PhotoEncoding.encode` makes one.
public struct PanelPhoto: Equatable, Sendable {
    public let jpeg: Data

    init(jpeg: Data) {
        self.jpeg = jpeg
    }
}

/// How large a photo goes out, which the owner picks for each send.
public enum PhotoSize: Sendable {
    /// At most `PhotoEncoding.mentionByteLimit` bytes at quality 0.5, the long edge stepped down until it fits: the
    /// Mac types it as an @ mention, which Claude Code attaches only up to that size.
    case fitted
    /// The long edge at 2,576 px, at the highest quality that fits in `PhotoEncoding.byteLimit`: the Mac pastes its
    /// path, which Claude Code turns into an image as it arrives.
    case full

    /// The long edges and JPEG qualities tried in turn, until one fits.
    var attempts: [(edge: Int, quality: Double)] {
        switch self {
        case .fitted: PhotoEncoding.fittedEdges.map { ($0, PhotoEncoding.lowestQuality) }
        case .full: PhotoEncoding.qualities.map { (PhotoSegments.maxEdge, $0) }
        }
    }

    /// The most bytes a photo of this size may have.
    var byteLimit: Int {
        switch self {
        case .fitted: PhotoEncoding.mentionByteLimit
        case .full: PhotoEncoding.byteLimit
        }
    }

    /// Why a photo is not sent when no attempt fits.
    var tooLarge: PhotoPreparationFailure {
        switch self {
        case .fitted: .overMention
        case .full: .tooLargeToSend
        }
    }
}

/// A photo `PhotoEncoding` made, with the long edge and the JPEG quality it chose.
struct EncodedPhoto {
    let photo: PanelPhoto
    let edge: Int
    let quality: Double
}

/// Only a JPEG that fails the Mac's checks carries a PhotoRefused.
public enum PhotoPreparationFailure: Error, Equatable, Sendable {
    case colorSpace, bitmap, textLayout, drawing, resize, jpeg
    case unreadable, overMention, tooLargeToSend
    case refused(PhotoRefused)

    /// A picked photo uses the same notice for an unreadable source and a failed conversion.
    public var words: String {
        switch self {
        case .overMention: "the photo is over 256 KiB even at \(PhotoEncoding.fittedFloorEdge) px; turn on Full size"
        case .tooLargeToSend: "the photo is too large to send"
        case let .refused(reason): reason.words
        case .unreadable, .colorSpace, .bitmap, .textLayout, .drawing, .resize, .jpeg:
            "the photo cannot be read"
        }
    }

    public var shotResult: PanelResult<ShotName> {
        switch self {
        case .colorSpace: .notSent("The phone could not create the shot's sRGB color space.")
        case .bitmap: .notSent("The phone could not create the bitmap for the shot.")
        case .textLayout: .notSent("The phone could not lay out the text on the shot.")
        case .drawing: .notSent("The phone could not make an image from the finished drawing.")
        case .resize: .notSent("The phone could not resize the shot.")
        case .jpeg: .notSent("The phone could not encode the shot as JPEG.")
        case .unreadable, .overMention, .tooLargeToSend, .refused: .refused(.declined(words))
        }
    }
}

public enum PhotoEncoding {
    /// The most bytes a photo may have (the gateway's 3 MiB): its base64 stays under the 5 MB the vision API takes.
    public static let byteLimit = 3_145_728
    /// The most bytes of a file Claude Code attaches from an @ mention, measured on Claude Code 2.1.340 and 2.1.341.
    public static let mentionByteLimit = 262_144
    /// The JPEG qualities a full-size photo tries in turn, until one fits.
    static let qualities = [0.8, 0.7, 0.6, lowestQuality]
    /// The lowest JPEG quality a photo goes out at, and the one a fitted photo takes.
    static let lowestQuality = 0.5
    /// The long edges a fitted photo tries in turn, from the Mac's 2,576 px down to 1,024 px, where even random
    /// noise, the content JPEG compresses worst, fits in 256 KiB at 0.5 when it is 4:3.
    static let fittedEdges = [PhotoSegments.maxEdge, 2304, 2048, 1800, 1568, 1400, 1280, 1152, fittedFloorEdge]
    /// The shortest long edge a fitted photo goes down to; past it the owner sends the photo at full size.
    static let fittedFloorEdge = 1024

    /// The bytes of a picked photo, in any format ImageIO reads, and its size -> the photo to send, or why there is
    /// none: it cannot be read, it is over the size's byte limit at every attempt, or what the encoder wrote is not a
    /// JPEG the Mac takes. No metadata of the picked photo reaches the result: the image is drawn anew and encoded with
    /// no properties.
    public static func encode(_ picked: Data, size: PhotoSize) -> Result<PanelPhoto, PhotoPreparationFailure> {
        encoded(picked, size: size, limit: size.byteLimit).map(\.photo)
    }

    /// An upright image with any annotations already drawn into its pixels.
    public static func encode(_ image: CGImage, size: PhotoSize) -> Result<PanelPhoto, PhotoPreparationFailure> {
        encode(image, size: size, jpeg: jpeg)
    }

    static func encode(_ image: CGImage, size: PhotoSize, jpeg: (CGImage, Double) -> Data?) -> Result<PanelPhoto, PhotoPreparationFailure> {
        encoded(size: size, limit: size.byteLimit, jpeg: jpeg) { edge in
            scaled(image, edge: edge)
        }.map(\.photo)
    }

    /// `encode` with a byte limit of its own, and the long edge and quality it chose.
    static func encoded(_ picked: Data, size: PhotoSize, limit: Int) -> Result<EncodedPhoto, PhotoPreparationFailure> {
        guard let source = CGImageSourceCreateWithData(picked as CFData, nil) else { return .failure(.unreadable) }
        return encoded(size: size, limit: limit) { edge in
            picture(source, edge: edge)
        }
    }

    /// Draw each edge once, reusing its pixels when only the quality changes.
    private static func encoded(size: PhotoSize, limit: Int, jpeg: (CGImage, Double) -> Data? = Self.jpeg,
                                draw: (Int) -> CGImage?) -> Result<EncodedPhoto, PhotoPreparationFailure> {
        var drawn: (edge: Int, image: CGImage)?
        for (edge, quality) in size.attempts {
            let image: CGImage
            if let drawn, drawn.edge == edge {
                image = drawn.image
            } else {
                guard let fresh = draw(edge) else { return .failure(.resize) }
                drawn = (edge, fresh)
                image = fresh
            }
            guard let encoded = jpeg(image, quality) else { return .failure(.jpeg) }
            switch PhotoSegments.filtered(Array(encoded)) {
            case let .failure(refused):
                return .failure(.refused(refused))
            case let .success(kept) where kept.count <= limit:
                return .success(EncodedPhoto(photo: PanelPhoto(jpeg: Data(kept)), edge: max(image.width, image.height),
                                             quality: quality))
            case .success:
                continue
            }
        }
        return .failure(size.tooLarge)
    }

    /// The picked photo drawn upright with its long edge at most `edge`; nil when ImageIO cannot draw it.
    private static func picture(_ source: CGImageSource, edge: Int) -> CGImage? {
        let options: [CFString: Any] = [
            kCGImageSourceThumbnailMaxPixelSize: edge,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceCreateThumbnailFromImageAlways: true,
        ]
        return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    }

    /// Resize from the original pixels on every attempt. Never enlarge a small image.
    private static func scaled(_ image: CGImage, edge: Int) -> CGImage? {
        let longest = max(image.width, image.height)
        guard longest > edge else { return image }
        let scale = Double(edge) / Double(longest)
        let width = max(1, Int((Double(image.width) * scale).rounded()))
        let height = max(1, Int((Double(image.height) * scale).rounded()))
        guard let space = CGColorSpace(name: CGColorSpace.sRGB),
              let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                                      space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
        context.interpolationQuality = .high
        context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
        return context.makeImage()
    }

    /// `image` as a JPEG at `quality`, with no properties of its own; nil when ImageIO writes none.
    private static func jpeg(_ image: CGImage, quality: Double) -> Data? {
        let out = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) else {
            return nil
        }
        CGImageDestinationAddImage(destination, image,
                                   [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
        guard CGImageDestinationFinalize(destination) else { return nil }
        return out as Data
    }
}
