// ABOUTME: Which iTerm2 window a capture may use: the one window whose title carries the run's marker, at the frame the
// ABOUTME: runbook read just before. Pure, so HelperCheck checks it without ScreenCaptureKit.
import CoreGraphics

struct ListedWindow {
    let id: Int
    let title: String?
    let frame: CGRect
}

let shortestMarker = 8

/// Why the window named may not be captured, or nil when it may. Frames tie (two maximised windows share one), so the
/// marker, a text the owner puts in the scratch window's title, says which window it is; the frame shows it has not
/// moved since the runbook read it, so a crop read from that frame still fits.
func scratchWindowProblem(_ windows: [ListedWindow], id: Int, frame: CGRect, marker: String) -> String? {
    guard marker.count >= shortestMarker else {
        return "the marker '\(marker)' is under \(shortestMarker) characters, too easily in another title"
    }
    let marked = windows.filter { $0.title?.contains(marker) == true }
    guard marked.count == 1 else {
        return "\(marked.count) of iTerm2's windows carry the marker '\(marker)' in their title, windows \(marked.map(\.id)); "
            + "exactly one must"
    }
    let window = marked[0]
    guard window.id == id else { return "window \(id) was named, but the marker '\(marker)' is in the title of window \(window.id)" }
    let moved = [window.frame.minX - frame.minX, window.frame.minY - frame.minY, window.frame.width - frame.width,
                 window.frame.height - frame.height].map(abs).max()!
    guard moved <= 0.5 else {
        return "window \(id) is at \(json(window.frame)) now, not the \(json(frame)) given; read its frame again"
    }
    return nil
}
