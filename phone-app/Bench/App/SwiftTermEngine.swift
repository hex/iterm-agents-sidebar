// ABOUTME: SwiftTerm's iOS TerminalView behind the bench's engine protocol, drawing with Core Graphics or Metal.
// ABOUTME: Its key bar path is the one SwiftTerm's own accessory uses: fixed bytes, and sendKey* for cursor keys.
// ABOUTME: SwiftTerm has no encoder for Esc, Ctrl-C, Tab, Shift-Tab or Enter, so the app picks those bytes itself.
import SwiftTerm
import TermBenchKit
import UIKit

final class SwiftTermEngine: NSObject, TerminalEngine, TerminalViewDelegate {
    let kind: EngineKind
    let terminalView: TerminalView
    private let cols: Int
    private let rows: Int
    var onTitle: ((String) -> Void)?
    var onSend: (([UInt8]) -> Void)?
    var view: UIView { terminalView }

    init(cols: Int, rows: Int, font: UIFont, metal: Bool) {
        kind = metal ? .swiftTermMetal : .swiftTerm
        self.cols = cols
        self.rows = rows
        terminalView = TerminalView(frame: .zero, font: font,
                                    options: TerminalOptions(cols: cols, rows: rows, scrollback: 500))
        super.init()
        terminalView.terminalDelegate = self
        if metal {
            do { try terminalView.setUseMetal(true) } catch {
                fatalError("SwiftTerm's Metal renderer did not start: \(error)")
            }
        }
    }

    func feed(_ bytes: ArraySlice<UInt8>) {
        terminalView.feed(byteArray: bytes)
    }

    func press(_ key: BenchKey) {
        switch key {
        case .escape: terminalView.send([0x1b])
        case .ctrlC: terminalView.send([0x03])
        case .tab: terminalView.send([0x09])
        case .shiftTab: terminalView.send([0x1b, 0x5b, 0x5a])
        case .enter: terminalView.send([0x0d])
        case .up: terminalView.sendKeyUp()
        case .down: terminalView.sendKeyDown()
        case .left: terminalView.sendKeyLeft()
        case .right: terminalView.sendKeyRight()
        }
    }

    func source(of key: BenchKey) -> KeyBytesSource {
        switch key {
        case .escape, .ctrlC, .tab, .shiftTab, .enter: .app
        case .up, .down, .left, .right: .engine
        }
    }

    func screenRows() -> [String] {
        guard let snapshot = terminalView.terminalContentSnapshot(region: .viewport) else {
            fatalError("SwiftTerm's view has no terminal to snapshot")
        }
        return snapshot.rows.map { screenRowText($0.text) }
    }

    func gridSize() -> (cols: Int, rows: Int) {
        guard let snapshot = terminalView.terminalContentSnapshot(region: .viewport) else {
            fatalError("SwiftTerm's view has no terminal to snapshot")
        }
        return (snapshot.dimensions.cols, snapshot.dimensions.rows)
    }

    /// Forces the recording's grid after the view sized itself from its frame.
    func fitGrid() {
        if gridSize() != (cols, rows) { terminalView.resize(cols: cols, rows: rows) }
    }

    // MARK: TerminalViewDelegate

    func send(source: TerminalView, data: ArraySlice<UInt8>) { onSend?(Array(data)) }
    func setTerminalTitle(source: TerminalView, title: String) { onTitle?(title) }
    func sizeChanged(source: TerminalView, newCols: Int, newRows: Int) {}
    func hostCurrentDirectoryUpdate(source: TerminalView, directory: String?) {}
    func scrolled(source: TerminalView, position: Double) {}
    func requestOpenLink(source: TerminalView, link: String, params: [String: String]) {}
    func bell(source: TerminalView) {}
    func clipboardCopy(source: TerminalView, content: Data) {}
    func iTermContent(source: TerminalView, content: ArraySlice<UInt8>) {}
    func rangeChanged(source: TerminalView, startY: Int, endY: Int) {}
}
