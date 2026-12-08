// ABOUTME: What the bench needs from a terminal engine: a view, bytes in, titles and outgoing bytes out, keys.
// ABOUTME: Both SwiftTerm's view and libghostty-vt with our renderer sit behind it, so every workload runs the same.
import TermBenchKit
import UIKit

enum EngineKind: String, CaseIterable {
    case swiftTerm = "swiftterm"
    case swiftTermMetal = "swiftterm-metal"
    case ghostty = "ghostty"

    var label: String {
        switch self {
        case .swiftTerm: "SwiftTerm"
        case .swiftTermMetal: "SwiftTerm Metal"
        case .ghostty: "Ghostty"
        }
    }
}

/// Who picks the bytes a key sends: the engine, from its encoder and its terminal's modes, or the app, as fixed bytes.
enum KeyBytesSource: String, Codable {
    case engine, app
}

protocol TerminalEngine: AnyObject {
    var kind: EngineKind { get }
    var view: UIView { get }
    /// Called on the main thread with every title the stream sets.
    var onTitle: ((String) -> Void)? { get set }
    /// Called on the main thread with bytes the engine sends up: keys and its replies to queries.
    var onSend: (([UInt8]) -> Void)? { get set }
    /// Hands bytes to the engine's parser. Safe from any thread; bytes keep their order.
    func feed(_ bytes: ArraySlice<UInt8>)
    /// Sends a key the way the app's key bar does.
    func press(_ key: BenchKey)
    /// Who picks the bytes `press` sends for `key`.
    func source(of key: BenchKey) -> KeyBytesSource
    /// The visible screen as text rows, trailing blanks trimmed.
    func screenRows() -> [String]
    /// The grid the engine has, which must equal the recording's.
    func gridSize() -> (cols: Int, rows: Int)
}

enum EngineFactory {
    /// A font whose cells fit `cols` columns into `width` points.
    static func font(fittingColumns cols: Int, into width: CGFloat) -> UIFont {
        var size: CGFloat = 16
        while size > 6 {
            let font = UIFont.monospacedSystemFont(ofSize: size, weight: .regular)
            let advance = ("W" as NSString).size(withAttributes: [.font: font]).width
            if advance * CGFloat(cols) <= width { return font }
            size -= 0.25
        }
        fatalError("no font fits \(cols) columns into \(width) points")
    }

    @MainActor
    static func make(_ kind: EngineKind, cols: Int, rows: Int, font: UIFont) -> TerminalEngine {
        switch kind {
        case .swiftTerm: SwiftTermEngine(cols: cols, rows: rows, font: font, metal: false)
        case .swiftTermMetal: SwiftTermEngine(cols: cols, rows: rows, font: font, metal: true)
        case .ghostty: GhosttyEngine(cols: cols, rows: rows, font: font)
        }
    }
}
