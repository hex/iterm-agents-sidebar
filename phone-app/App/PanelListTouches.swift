// ABOUTME: Observe the session scroll view's first touch and last lift without taking taps or pans.
import SwiftUI
import UIKit

struct PanelListTouches: UIViewRepresentable {
    let touching: @MainActor (Bool) -> Void

    func makeUIView(context: Context) -> Anchor {
        let anchor = Anchor()
        anchor.isUserInteractionEnabled = false
        anchor.watcher.touching = touching
        return anchor
    }

    func updateUIView(_ view: Anchor, context: Context) {
        view.watcher.touching = touching
    }

    static func dismantleUIView(_ view: Anchor, coordinator: Void) {
        view.detach()
    }

    /// The anchor sits behind the scroll content. Only touches in this scroll view count.
    final class Anchor: UIView, UIGestureRecognizerDelegate {
        let watcher = Watcher()

        override func didMoveToWindow() {
            super.didMoveToWindow()
            detach()
            guard window != nil else { return }
            var parent = superview
            while let view = parent, !(view is UIScrollView) { parent = view.superview }
            watcher.delegate = self
            watcher.cancelsTouchesInView = false
            watcher.delaysTouchesBegan = false
            watcher.delaysTouchesEnded = false
            parent?.addGestureRecognizer(watcher)
        }

        func detach() {
            watcher.finish()
            watcher.view?.removeGestureRecognizer(watcher)
        }

        func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer,
                               shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer) -> Bool { true }
    }

    final class Watcher: UIGestureRecognizer {
        var touching: (@MainActor (Bool) -> Void)?
        private var fingers = Set<UITouch>()

        override func canPrevent(_ other: UIGestureRecognizer) -> Bool { false }
        override func canBePrevented(by other: UIGestureRecognizer) -> Bool { false }

        override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
            let first = fingers.isEmpty
            fingers.formUnion(touches)
            if first { touching?(true) }
        }

        override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) {
            fingers.subtract(touches)
            if fingers.isEmpty {
                touching?(false)
                state = .failed
            }
        }

        override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) {
            touchesEnded(touches, with: event)
        }

        func finish() {
            guard !fingers.isEmpty else { return }
            fingers.removeAll()
            touching?(false)
        }

        override func reset() {
            finish()
            super.reset()
        }
    }
}
