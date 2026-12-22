// ABOUTME: Lets Simulator UI tests read the key window's accessibility stops without consulting the automation tree.
#if DEBUG && targetEnvironment(simulator)
import SwiftUI
import UIKit

struct PanelAccessibilityProbe: UIViewRepresentable {
    func makeUIView(context: Context) -> Probe {
        let view = Probe()
        view.isUserInteractionEnabled = false
        view.isAccessibilityElement = true
        view.accessibilityIdentifier = "test.panelStops"
        return view
    }

    func updateUIView(_ uiView: Probe, context: Context) {}

    private struct Stop: Encodable {
        let identifier: String?
        let label: String
        let frame: CGRect
    }

    final class Probe: UIView {
        private var reading = false

        override var accessibilityValue: String? {
            get {
                guard !reading, let window, window.isKeyWindow else { return nil }
                reading = true
                defer { reading = false }
                var stops: [Stop] = []
                var seen = Set<ObjectIdentifier>()
                func visit(_ node: NSObject) {
                    guard node !== self, seen.insert(ObjectIdentifier(node)).inserted,
                          !node.accessibilityElementsHidden else { return }
                    if let view = node as? UIView, view.isHidden || view.alpha == 0 { return }
                    if node.isAccessibilityElement {
                        // A node can implement the getter without declaring UIAccessibilityIdentification.
                        let getter = #selector(getter: UIAccessibilityIdentification.accessibilityIdentifier)
                        let identifier = node.responds(to: getter)
                            ? node.perform(getter)?.takeUnretainedValue() as? String : nil
                        guard identifier != self.accessibilityIdentifier else { return }
                        stops.append(Stop(identifier: identifier, label: node.accessibilityLabel ?? "",
                                          frame: node.accessibilityFrame))
                    } else if let children = node.accessibilityElements {
                        for case let child as NSObject in children { visit(child) }
                    } else if let view = node as? UIView {
                        for child in view.subviews { visit(child) }
                    }
                }
                visit(window)
                guard let data = try? JSONEncoder().encode(stops) else { return nil }
                return String(decoding: data, as: UTF8.self)
            }
            set { super.accessibilityValue = newValue }
        }
    }
}
#endif
