// ABOUTME: libghostty-vt's terminal as one Swift object: bytes in, replies and titles out, keys encoded.
// ABOUTME: Reads the screen through the render-state API, the same calls the bench's renderer draws from.
import Foundation
import GhosttyVt

/// One cell of the screen as the render state gives it, for a renderer or a text dump.
public struct ScreenCell {
    public struct RGB: Equatable { public let r, g, b: UInt8 }

    public let row: Int
    public let col: Int
    /// The cell's grapheme cluster; empty for a blank cell.
    public let text: String
    /// Wide characters take this cell and the next; the next is not visited.
    public let wide: Bool
    public let foreground: RGB?
    public let background: RGB?
    public let bold: Bool
    public let inverse: Bool
}

public final class GhosttyCore {
    public enum Failure: Error, CustomStringConvertible {
        case call(String, Int32)
        public var description: String {
            switch self { case .call(let name, let result): "\(name) answered \(result)" }
        }
    }

    public let cols: Int
    public let rows: Int
    // style.h's GHOSTTY_STYLE_FLAG_BOLD and _INVERSE, which Swift cannot import (cast macros).
    private static let boldFlag: GhosttyStyleFlags = 1 << 0
    private static let inverseFlag: GhosttyStyleFlags = 1 << 4
    private let terminal: GhosttyTerminal
    private let renderState: GhosttyRenderState
    private var rowIterator: GhosttyRenderStateRowIterator?
    private var rowCells: GhosttyRenderStateRowCells?
    private let encoder: GhosttyKeyEncoder
    private let keyEvent: GhosttyKeyEvent

    /// Bytes the terminal answers with (device attributes, status reports); they go back up the socket.
    public var onReply: (([UInt8]) -> Void)?
    /// A title the stream set (OSC 0 or 2).
    public var onTitle: ((String) -> Void)?

    private static func check(_ name: String, _ result: GhosttyResult) throws {
        guard result == GHOSTTY_SUCCESS else { throw Failure.call(name, Int32(result.rawValue)) }
    }

    public init(cols: Int, rows: Int, scrollbackLines: Int) throws {
        self.cols = cols
        self.rows = rows
        var terminal: GhosttyTerminal?
        try Self.check("ghostty_terminal_new", ghostty_terminal_new(nil, &terminal, UInt16(cols), UInt16(rows)))
        var renderState: GhosttyRenderState?
        try Self.check("ghostty_render_state_new", ghostty_render_state_new(nil, &renderState))
        var rowIterator: GhosttyRenderStateRowIterator?
        try Self.check("ghostty_render_state_row_iterator_new", ghostty_render_state_row_iterator_new(nil, &rowIterator))
        var rowCells: GhosttyRenderStateRowCells?
        try Self.check("ghostty_render_state_row_cells_new", ghostty_render_state_row_cells_new(nil, &rowCells))
        var encoder: GhosttyKeyEncoder?
        try Self.check("ghostty_key_encoder_new", ghostty_key_encoder_new(nil, &encoder))
        var keyEvent: GhosttyKeyEvent?
        try Self.check("ghostty_key_event_new", ghostty_key_event_new(nil, &keyEvent))
        self.terminal = terminal!
        self.renderState = renderState!
        self.rowIterator = rowIterator
        self.rowCells = rowCells
        self.encoder = encoder!
        self.keyEvent = keyEvent!

        var lines = scrollbackLines
        try Self.check("scrollback lines", ghostty_terminal_set(self.terminal, GHOSTTY_TERMINAL_OPT_SCROLLBACK_MAX_LINES, &lines))
        var bytes = Int.max
        try Self.check("scrollback bytes", ghostty_terminal_set(self.terminal, GHOSTTY_TERMINAL_OPT_SCROLLBACK_MAX_BYTES, &bytes))

        let userdata = Unmanaged.passUnretained(self).toOpaque()
        try Self.check("userdata", ghostty_terminal_set(self.terminal, GHOSTTY_TERMINAL_OPT_USERDATA, userdata))
        let writePty: GhosttyTerminalWritePtyFn = { _, userdata, data, length in
            guard let userdata, let data else { return }
            let core = Unmanaged<GhosttyCore>.fromOpaque(userdata).takeUnretainedValue()
            core.onReply?(Array(UnsafeBufferPointer(start: data, count: length)))
        }
        try Self.check("write_pty", ghostty_terminal_set(self.terminal, GHOSTTY_TERMINAL_OPT_WRITE_PTY,
                                                         unsafeBitCast(writePty, to: UnsafeRawPointer.self)))
        let titleChanged: GhosttyTerminalTitleChangedFn = { terminal, userdata in
            guard let userdata else { return }
            let core = Unmanaged<GhosttyCore>.fromOpaque(userdata).takeUnretainedValue()
            var title = GhosttyString()
            guard ghostty_terminal_get(terminal, GHOSTTY_TERMINAL_DATA_TITLE, &title) == GHOSTTY_SUCCESS,
                  let pointer = title.ptr else { return }
            let text = String(decoding: UnsafeBufferPointer(start: pointer, count: title.len), as: UTF8.self)
            core.onTitle?(text)
        }
        try Self.check("title_changed", ghostty_terminal_set(self.terminal, GHOSTTY_TERMINAL_OPT_TITLE_CHANGED,
                                                             unsafeBitCast(titleChanged, to: UnsafeRawPointer.self)))
    }

    deinit {
        ghostty_key_event_free(keyEvent)
        ghostty_key_encoder_free(encoder)
        ghostty_render_state_row_cells_free(rowCells)
        ghostty_render_state_row_iterator_free(rowIterator)
        ghostty_render_state_free(renderState)
        ghostty_terminal_free(terminal)
    }

    public func write(_ bytes: ArraySlice<UInt8>) {
        bytes.withUnsafeBufferPointer { buffer in
            ghostty_terminal_vt_write(terminal, buffer.baseAddress, buffer.count)
        }
    }

    /// Copies the terminal into the render state; true when anything needs drawing.
    @discardableResult
    public func updateRenderState() -> Bool {
        precondition(ghostty_render_state_update(renderState, terminal) == GHOSTTY_SUCCESS, "render state update failed")
        var dirty = GHOSTTY_RENDER_STATE_DIRTY_FALSE
        precondition(ghostty_render_state_get(renderState, GHOSTTY_RENDER_STATE_DATA_DIRTY, &dirty) == GHOSTTY_SUCCESS)
        return dirty != GHOSTTY_RENDER_STATE_DIRTY_FALSE
    }

    public func markDrawn() {
        precondition(ghostty_render_state_clean(renderState) == GHOSTTY_SUCCESS)
    }

    public struct Colors { public let foreground, background: ScreenCell.RGB }

    public func colors() -> Colors {
        var colors = GhosttyRenderStateColors()
        colors.size = MemoryLayout<GhosttyRenderStateColors>.size
        precondition(ghostty_render_state_get(renderState, GHOSTTY_RENDER_STATE_DATA_COLORS, &colors) == GHOSTTY_SUCCESS)
        return Colors(foreground: .init(r: colors.foreground.r, g: colors.foreground.g, b: colors.foreground.b),
                      background: .init(r: colors.background.r, g: colors.background.g, b: colors.background.b))
    }

    /// The cursor's cell in the viewport, or nil when it is hidden or off screen.
    public func cursor() -> (col: Int, row: Int)? {
        var cursor = GhosttyRenderStateCursor()
        cursor.size = MemoryLayout<GhosttyRenderStateCursor>.size
        precondition(ghostty_render_state_get(renderState, GHOSTTY_RENDER_STATE_DATA_CURSOR, &cursor) == GHOSTTY_SUCCESS)
        guard cursor.visible, cursor.viewport_has_value else { return nil }
        return (Int(cursor.viewport_x), Int(cursor.viewport_y))
    }

    /// Visits every cell of the render state's viewport, row by row. Call `updateRenderState` first.
    public func visitCells(_ body: (ScreenCell) -> Void) {
        precondition(ghostty_render_state_get(renderState, GHOSTTY_RENDER_STATE_DATA_ROW_ITERATOR, &rowIterator) == GHOSTTY_SUCCESS)
        var utf8 = [UInt8](repeating: 0, count: 64)
        var row = 0
        while ghostty_render_state_row_iterator_next(rowIterator) {
            precondition(ghostty_render_state_row_get(rowIterator, GHOSTTY_RENDER_STATE_ROW_DATA_CELLS, &rowCells) == GHOSTTY_SUCCESS)
            var col = 0
            while ghostty_render_state_row_cells_next(rowCells) {
                defer { col += 1 }
                var raw = GhosttyCell()
                precondition(ghostty_render_state_row_cells_get(rowCells, GHOSTTY_RENDER_STATE_ROW_CELLS_DATA_RAW, &raw) == GHOSTTY_SUCCESS)
                var wide = GHOSTTY_CELL_WIDE_NARROW
                precondition(ghostty_cell_get(raw, GHOSTTY_CELL_DATA_WIDE, &wide) == GHOSTTY_SUCCESS)
                if wide == GHOSTTY_CELL_WIDE_SPACER_TAIL || wide == GHOSTTY_CELL_WIDE_SPACER_HEAD { continue }
                var length = 0
                let text: String = utf8.withUnsafeMutableBufferPointer { buffer in
                    var out = GhosttyBuffer(ptr: buffer.baseAddress, cap: buffer.count, len: 0)
                    precondition(ghostty_render_state_row_cells_get(rowCells, GHOSTTY_RENDER_STATE_ROW_CELLS_DATA_GRAPHEMES_UTF8, &out) == GHOSTTY_SUCCESS,
                                 "a grapheme longer than 64 bytes at row \(row) col \(col)")
                    length = out.len
                    return String(decoding: UnsafeBufferPointer(start: buffer.baseAddress, count: length), as: UTF8.self)
                }
                var style = GhosttyStyle()
                precondition(ghostty_render_state_row_cells_get(rowCells, GHOSTTY_RENDER_STATE_ROW_CELLS_DATA_STYLE, &style) == GHOSTTY_SUCCESS)
                var foreground = GhosttyColorRgb(), background = GhosttyColorRgb()
                let hasForeground = ghostty_render_state_row_cells_get(rowCells, GHOSTTY_RENDER_STATE_ROW_CELLS_DATA_FG_COLOR, &foreground) == GHOSTTY_SUCCESS
                let hasBackground = ghostty_render_state_row_cells_get(rowCells, GHOSTTY_RENDER_STATE_ROW_CELLS_DATA_BG_COLOR, &background) == GHOSTTY_SUCCESS
                body(ScreenCell(row: row, col: col, text: text, wide: wide == GHOSTTY_CELL_WIDE_WIDE,
                                foreground: hasForeground ? .init(r: foreground.r, g: foreground.g, b: foreground.b) : nil,
                                background: hasBackground ? .init(r: background.r, g: background.g, b: background.b) : nil,
                                bold: style.flags & Self.boldFlag != 0,
                                inverse: style.flags & Self.inverseFlag != 0))
            }
            row += 1
        }
    }

    /// The viewport as text, one string per row, trailing blanks trimmed, as tmux's capture-pane prints it.
    public func screenRows() -> [String] {
        updateRenderState()
        var lines = [String](repeating: "", count: rows)
        visitCells { cell in lines[cell.row] += cell.text.isEmpty ? " " : cell.text }
        return lines.map(screenRowText)
    }

    /// Encodes one key press with the terminal's current modes (cursor keys, keypad, kitty flags).
    public func encode(_ key: BenchKey) -> [UInt8] {
        precondition(ghostty_key_encoder_set_from_terminal(encoder, terminal) == GHOSTTY_SUCCESS)
        let (code, mods, unshifted): (GhosttyKey, GhosttyMods, UInt32) = switch key {
        case .escape: (GHOSTTY_KEY_ESCAPE, 0, 0)
        case .ctrlC: (GHOSTTY_KEY_C, GhosttyMods(GHOSTTY_MODS_CTRL), UInt32(UnicodeScalar("c").value))
        case .tab: (GHOSTTY_KEY_TAB, 0, 0)
        case .shiftTab: (GHOSTTY_KEY_TAB, GhosttyMods(GHOSTTY_MODS_SHIFT), 0)
        case .enter: (GHOSTTY_KEY_ENTER, 0, 0)
        case .up: (GHOSTTY_KEY_ARROW_UP, 0, 0)
        case .down: (GHOSTTY_KEY_ARROW_DOWN, 0, 0)
        case .left: (GHOSTTY_KEY_ARROW_LEFT, 0, 0)
        case .right: (GHOSTTY_KEY_ARROW_RIGHT, 0, 0)
        }
        return encode(code, mods: mods, unshiftedCodepoint: unshifted, text: "")
    }

    /// Encodes a key press the platform described: its key, modifiers and the text it produces.
    public func encode(_ code: GhosttyKey, mods: GhosttyMods, unshiftedCodepoint: UInt32, text: String) -> [UInt8] {
        precondition(ghostty_key_encoder_set_from_terminal(encoder, terminal) == GHOSTTY_SUCCESS)
        precondition(ghostty_key_event_set_action(keyEvent, GHOSTTY_KEY_ACTION_PRESS) == GHOSTTY_SUCCESS)
        precondition(ghostty_key_event_set_key(keyEvent, code) == GHOSTTY_SUCCESS)
        precondition(ghostty_key_event_set_mods(keyEvent, mods) == GHOSTTY_SUCCESS)
        precondition(ghostty_key_event_set_unshifted_codepoint(keyEvent, unshiftedCodepoint) == GHOSTTY_SUCCESS)
        var buffer = [UInt8](repeating: 0, count: 128)
        var written = 0
        let result: GhosttyResult = text.utf8CString.withUnsafeBufferPointer { utf8 in
            let string = GhosttyString(ptr: UnsafeRawPointer(utf8.baseAddress!).assumingMemoryBound(to: UInt8.self),
                                       len: utf8.count - 1)
            precondition(ghostty_key_event_set_utf8(keyEvent, string) == GHOSTTY_SUCCESS)
            return ghostty_key_encoder_encode(encoder, keyEvent, &buffer, buffer.count, &written)
        }
        precondition(result == GHOSTTY_SUCCESS, "key encoding failed: \(result)")
        return Array(buffer[0..<written])
    }
}
