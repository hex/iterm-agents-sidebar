// ABOUTME: Reports touches across the app window without handling the gestures.
import SwiftUI
import UIKit

struct TouchActivityMonitor: UIViewRepresentable {
    let onTouch: @MainActor () -> Void

    func makeUIView(context: Context) -> MonitorView {
        let view = MonitorView()
        view.onTouch = onTouch
        return view
    }

    func updateUIView(_ view: MonitorView, context: Context) {
        view.onTouch = onTouch
    }

    static func dismantleUIView(_ view: MonitorView, coordinator: Void) {
        view.detach()
    }

    final class MonitorView: UIView, UIGestureRecognizerDelegate {
        var onTouch: (@MainActor () -> Void)?

        private lazy var recognizer: UITapGestureRecognizer = {
            let recognizer = UITapGestureRecognizer()
            recognizer.delegate = self
            return recognizer
        }()

        override func didMoveToWindow() {
            super.didMoveToWindow()
            detach()
            window?.addGestureRecognizer(recognizer)
        }

        func detach() {
            recognizer.view?.removeGestureRecognizer(recognizer)
        }

        func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer, shouldReceive touch: UITouch) -> Bool {
            onTouch?()
            return false
        }
    }
}
