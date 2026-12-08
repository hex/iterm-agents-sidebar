// ABOUTME: libghostty-vt behind the bench's engine protocol: parsing on its own queue, drawing on main.
// ABOUTME: Keys from the key bar and a hardware keyboard both go through libghostty's key encoder.
import GhosttyVt
import TermBenchKit
import UIKit

final class GhosttyEngine: TerminalEngine {
    let kind = EngineKind.ghostty
    private let core: GhosttyCore
    /// Owns `core`'s terminal: every write and key encoding runs here. The render state is read on main.
    private let parser = DispatchQueue(label: "termbench.ghostty.parser", qos: .userInteractive)
    private let renderView: GhosttyRenderView
    private let cols: Int
    private let rows: Int
    var onTitle: ((String) -> Void)?
    var onSend: (([UInt8]) -> Void)?
    var view: UIView { renderView }

    init(cols: Int, rows: Int, font: UIFont) {
        self.cols = cols
        self.rows = rows
        do { core = try GhosttyCore(cols: cols, rows: rows, scrollbackLines: 500) } catch {
            fatalError("libghostty-vt did not start a terminal: \(error)")
        }
        renderView = GhosttyRenderView(core: core, parser: parser, font: font)
        core.onTitle = { [weak self] title in DispatchQueue.main.async { self?.onTitle?(title) } }
        core.onReply = { [weak self] bytes in DispatchQueue.main.async { self?.onSend?(bytes) } }
        renderView.encodeKey = { [weak self] code, mods, unshifted, text in
            guard let self else { return }
            let bytes = parser.sync { self.core.encode(code, mods: mods, unshiftedCodepoint: unshifted, text: text) }
            onSend?(bytes)
        }
        renderView.sendText = { [weak self] text in self?.onSend?(Array(text.utf8)) }
    }

    func feed(_ bytes: ArraySlice<UInt8>) {
        parser.async { [core, renderView] in
            core.write(bytes)
            renderView.markWritten()
        }
    }

    func press(_ key: BenchKey) {
        let bytes = parser.sync { core.encode(key) }
        onSend?(bytes)
    }

    func source(of key: BenchKey) -> KeyBytesSource { .engine }

    func screenRows() -> [String] {
        parser.sync { core.screenRows() }
    }

    func gridSize() -> (cols: Int, rows: Int) { (cols, rows) }
}

/// A minimal CoreText renderer of libghostty-vt's render state: backgrounds, text runs, bold, inverse and a block
/// cursor. A display-link tick that follows a write asks for a copy of the terminal into the render state. The parser
/// queue makes it right after the write it is running, or after the last one when none is left, and main redraws once
/// it is done. Main never waits for the queue's backlog; it waits on `renderLock` only while one copy runs.
final class GhosttyRenderView: UIView, UIKeyInput {
    private let core: GhosttyCore
    private let parser: DispatchQueue
    private let font: UIFont
    private let boldFont: UIFont
    private let cell: CGSize
    private var displayLink: CADisplayLink?
    private let copies = CopyRequests()
    /// Held while the render state is copied from the terminal (parser queue) or drawn (main).
    private let renderLock = NSLock()
    var encodeKey: ((GhosttyKey, GhosttyMods, UInt32, String) -> Void)?
    var sendText: ((String) -> Void)?

    /// Whether anything was written since the last render-state copy, and whether main asked for a copy.
    private final class CopyRequests: @unchecked Sendable {
        private let lock = NSLock()
        private var written = false
        private var requested = false

        /// Parser queue, after a write.
        func wrote() { lock.lock(); written = true; lock.unlock() }

        /// Main, on a tick: asks for a copy when something was written since the last one and no request is pending.
        func request() -> Bool {
            lock.lock()
            defer { lock.unlock() }
            guard written, !requested else { return false }
            requested = true
            return true
        }

        /// Parser queue: true once per request. The copy that follows covers every write the queue has run.
        func take() -> Bool {
            lock.lock()
            defer { lock.unlock() }
            guard requested else { return false }
            requested = false
            written = false
            return true
        }
    }

    init(core: GhosttyCore, parser: DispatchQueue, font: UIFont) {
        self.core = core
        self.parser = parser
        self.font = font
        boldFont = UIFont.monospacedSystemFont(ofSize: font.pointSize, weight: .bold)
        let advance = ("W" as NSString).size(withAttributes: [.font: font]).width
        cell = CGSize(width: advance, height: ceil(font.lineHeight))
        super.init(frame: CGRect(x: 0, y: 0, width: advance * CGFloat(core.cols), height: cell.height * CGFloat(core.rows)))
        isOpaque = true
        contentMode = .redraw
    }

    required init?(coder: NSCoder) { fatalError("GhosttyRenderView is built in code") }

    override var intrinsicContentSize: CGSize {
        CGSize(width: cell.width * CGFloat(core.cols), height: cell.height * CGFloat(core.rows))
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        displayLink?.invalidate()
        displayLink = nil
        guard window != nil else { return }
        let link = CADisplayLink(target: self, selector: #selector(tick))
        link.add(to: .main, forMode: .common)
        displayLink = link
    }

    /// Parser queue, after each write: makes the copy a tick asked for, so it does not wait for the writes behind it.
    func markWritten() {
        copies.wrote()
        if copies.take() { copyRenderState() }
    }

    /// Parser queue: copies the terminal into the render state, then has main redraw when anything changed.
    private func copyRenderState() {
        renderLock.lock()
        let dirty = core.updateRenderState()
        renderLock.unlock()
        if dirty { DispatchQueue.main.async { [weak self] in self?.setNeedsDisplay() } }
    }

    @objc private func tick() {
        guard copies.request() else { return }
        // Makes the copy when no write is left to make it.
        parser.async { [weak self] in
            guard let self, self.copies.take() else { return }
            self.copyRenderState()
        }
    }

    private func color(_ rgb: ScreenCell.RGB) -> UIColor {
        UIColor(red: CGFloat(rgb.r) / 255, green: CGFloat(rgb.g) / 255, blue: CGFloat(rgb.b) / 255, alpha: 1)
    }

    override func draw(_ rect: CGRect) {
        guard let context = UIGraphicsGetCurrentContext() else { return }
        renderLock.lock()
        defer { renderLock.unlock() }
        let colors = core.colors()
        context.setFillColor(color(colors.background).cgColor)
        context.fill(bounds)
        var run = ""
        var runStart = CGPoint.zero
        var runAttributes: [NSAttributedString.Key: Any] = [:]
        var runKey: (ScreenCell.RGB, Bool, Int)?
        func flush() {
            if !run.isEmpty { (run as NSString).draw(at: runStart, withAttributes: runAttributes) }
            run = ""
            runKey = nil
        }
        core.visitCells { cell in
            var foreground = cell.foreground ?? colors.foreground
            var background = cell.background
            if cell.inverse {
                let swapped = background ?? colors.background
                background = foreground
                foreground = swapped
            }
            let origin = CGPoint(x: CGFloat(cell.col) * self.cell.width, y: CGFloat(cell.row) * self.cell.height)
            if let background {
                // Edges on device pixels, so neighbouring cells meet without an anti-aliased seam between them.
                let scale = self.contentScaleFactor
                let snap = { (value: CGFloat) in (value * scale).rounded() / scale }
                let right = origin.x + self.cell.width * (cell.wide ? 2 : 1)
                let bottom = origin.y + self.cell.height
                context.setFillColor(color(background).cgColor)
                context.fill(CGRect(x: snap(origin.x), y: snap(origin.y),
                                    width: snap(right) - snap(origin.x), height: snap(bottom) - snap(origin.y)))
            }
            let key = (foreground, cell.bold, cell.row)
            if cell.text.isEmpty || cell.wide || runKey == nil || runKey! != key {
                flush()
            }
            guard !cell.text.isEmpty else { return }
            if run.isEmpty {
                runStart = origin
                runAttributes = [.font: cell.bold ? boldFont : font, .foregroundColor: color(foreground)]
                runKey = key
            }
            run += cell.text
            if cell.wide { flush() }
        }
        flush()
        if let cursor = core.cursor() {
            context.setStrokeColor(color(colors.foreground).cgColor)
            context.stroke(CGRect(x: CGFloat(cursor.col) * cell.width + 0.5, y: CGFloat(cursor.row) * cell.height + 0.5,
                                  width: cell.width - 1, height: cell.height - 1))
        }
        core.markDrawn()
    }

    // MARK: Keyboard

    override var canBecomeFirstResponder: Bool { true }
    var hasText: Bool { true }
    func deleteBackward() { sendText?("\u{7f}") }

    func insertText(_ text: String) {
        if text == "\n" {
            encodeKey?(GHOSTTY_KEY_ENTER, 0, 0, "")
        } else {
            sendText?(text)
        }
    }

    override func pressesBegan(_ presses: Set<UIPress>, with event: UIPressesEvent?) {
        var handled = false
        for press in presses {
            guard let key = press.key, let code = Self.ghosttyKey(for: key.keyCode) else { continue }
            var mods: GhosttyMods = 0
            if key.modifierFlags.contains(.shift) { mods |= GhosttyMods(GHOSTTY_MODS_SHIFT) }
            if key.modifierFlags.contains(.control) { mods |= GhosttyMods(GHOSTTY_MODS_CTRL) }
            if key.modifierFlags.contains(.alternate) { mods |= GhosttyMods(GHOSTTY_MODS_ALT) }
            // The encoder takes printable text and codepoints only; UIKit reports Esc and Return as control characters.
            let isPrintable = { (scalar: Unicode.Scalar) in scalar.value >= 0x20 && scalar.value != 0x7f }
            let unshifted = key.charactersIgnoringModifiers.unicodeScalars.first.flatMap { isPrintable($0) ? $0.value : nil } ?? 0
            let controlText = !key.characters.unicodeScalars.allSatisfy(isPrintable)
            let text = key.modifierFlags.contains(.control) || controlText ? "" : key.characters
            encodeKey?(code, mods, unshifted, text)
            handled = true
        }
        if !handled { super.pressesBegan(presses, with: event) }
    }

    /// The keys the bench sends from a hardware keyboard; printable text goes through insertText.
    static func ghosttyKey(for usage: UIKeyboardHIDUsage) -> GhosttyKey? {
        switch usage {
        case .keyboardEscape: GHOSTTY_KEY_ESCAPE
        case .keyboardTab: GHOSTTY_KEY_TAB
        case .keyboardReturnOrEnter: GHOSTTY_KEY_ENTER
        case .keyboardUpArrow: GHOSTTY_KEY_ARROW_UP
        case .keyboardDownArrow: GHOSTTY_KEY_ARROW_DOWN
        case .keyboardLeftArrow: GHOSTTY_KEY_ARROW_LEFT
        case .keyboardRightArrow: GHOSTTY_KEY_ARROW_RIGHT
        case .keyboardC: GHOSTTY_KEY_C
        default: nil
        }
    }
}
