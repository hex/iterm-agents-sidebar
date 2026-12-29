// ABOUTME: The app's glass surfaces: Liquid Glass from iOS 26, and a material below it, for a control, a bar or a panel,
// ABOUTME: and for a sheet's own background.
import SwiftUI

/// iOS 27 scales a height-detent sheet from 402 pt to 386 pt on iPhone 17 Pro.
/// At that scale a 46 pt target measures 44.2 pt on screen.
let panelSheetTarget: CGFloat = 46

/// Size the label so the whole frame accepts taps.
@MainActor
func panelSheetButton(_ title: String, action: @escaping () -> Void) -> some View {
    Button(action: action) {
        Text(title).frame(minWidth: panelSheetTarget, minHeight: panelSheetTarget).contentShape(.rect)
    }
}

extension View {
    /// A glyph on a button of fixed size: it follows the text size as far as the button has room for it.
    func panelButtonGlyph() -> some View { dynamicTypeSize(...DynamicTypeSize.accessibility1) }
}

/// A surface of glass in `shape`: iOS 26's Liquid Glass, or the regular material before it.
struct Glass<S: Shape>: ViewModifier {
    let shape: S
    /// Whether the glass answers a touch, as a control's does; a bar or a panel that holds controls does not.
    let interactive: Bool

    func body(content: Content) -> some View {
        if #available(iOS 26, *) {
            content.glassEffect(interactive ? .regular.interactive() : .regular, in: shape)
        } else {
            content.background(.regularMaterial, in: shape)
        }
    }
}

/// A sheet of glass: from iOS 26 the system draws its sheets in glass when they set no background of their own.
struct GlassSheet: ViewModifier {
    func body(content: Content) -> some View {
        if #available(iOS 26, *) {
            content
        } else {
            content.presentationBackground(.regularMaterial)
        }
    }
}

extension View {
    func glass(in shape: some Shape, interactive: Bool = true) -> some View {
        modifier(Glass(shape: shape, interactive: interactive))
    }

    func glassSheet() -> some View {
        modifier(GlassSheet())
    }
}
