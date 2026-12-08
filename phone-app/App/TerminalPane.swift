// ABOUTME: Shows a terminal session's SwiftTerm view in SwiftUI, in the panel's ink; the session owns the view, so its
// ABOUTME: screen outlives a redraw of the screen around it.
import SwiftTerm
import SwiftUI

struct TerminalPane: UIViewRepresentable {
    let session: TerminalSession
    let ink: PanelInk

    func makeUIView(context: Context) -> TerminalView {
        paint(session.view)
        return session.view
    }

    func updateUIView(_ view: TerminalView, context: Context) {
        paint(view)
    }

    /// The pane's default colours are the panel's, so the terminal follows its light or dark look.
    private func paint(_ view: TerminalView) {
        let foreground = UIColor(ink.fg)
        let background = UIColor(ink.bg)
        if view.nativeForegroundColor != foreground { view.nativeForegroundColor = foreground }
        if view.nativeBackgroundColor != background { view.nativeBackgroundColor = background }
        view.backgroundColor = background
    }
}
