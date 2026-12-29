// ABOUTME: The Mac panel's colours as page.html resolves them: derived from the terminal background in oklch when the
// ABOUTME: frame carries one, else page.html's fixed light or dark palette. Colours are 0xRRGGBB.
import Foundation

public struct PanelPalette: Equatable, Sendable {
    public enum Theme: Equatable, Sendable { case light, dark }

    public let theme: Theme
    public let bg: UInt32
    public let fg: UInt32
    public let dim: UInt32
    public let rule: UInt32
    public let card: UInt32
    public let finishedBg: UInt32
    public let finishedRing: UInt32
    /// A card that has rested for long, and for very long: nearer the ground than a card is.
    public let restedBg: UInt32
    public let neglectedBg: UInt32
    public let blockedBg: UInt32
    public let blockedBorder: UInt32
    public let blockedText: UInt32
    public let warn: UInt32
    public let lit: UInt32
    public let litInk: UInt32
    public let sevOk: UInt32
    public let sevWarn: UInt32
    public let sevCrit: UInt32
    public let hot: UInt32
    public let alert: UInt32
    public let accentInk: UInt32
    /// A working card's name; following a dark terminal it takes a pale tint of the card's hue.
    public let name: UInt32
    /// A working card's report title; in the light theme the views draw it at 80% of this.
    public let taskTitle: UInt32
    /// A finished card's report title, tinted by its green wash on a dark terminal.
    public let finishedTitle: UInt32
    /// A subagent's name: a warm paper white on a dark terminal.
    public let childName: UInt32

    /// The palette page.html paints: the terminal's own when it follows one, else the system theme's.
    public static func of(terminalBackground: String?, systemDark: Bool) -> PanelPalette {
        guard let terminalBackground, let terminal = RGB(hex: terminalBackground) else {
            return fixed(dark: systemDark)
        }
        return terminal.luminance < 0.4 ? darkTerminal(terminal) : lightTerminal(terminal)
    }

    private struct Tokens {
        let fg: UInt32, dim: UInt32, sevOk: UInt32, blockedBorder: UInt32, blockedText: UInt32, warn: UInt32
        let lit: UInt32, litInk: UInt32, sevWarn: UInt32, sevCrit: UInt32, hot: UInt32, alert: UInt32

        static let light = Tokens(fg: 0x1c1c1e, dim: 0x6c6c70, sevOk: 0x228739, blockedBorder: 0xff9500,
                                  blockedText: 0x7a4100, warn: 0xa8420a, lit: 0x2f8f4e, litInk: 0x2a7d45,
                                  sevWarn: 0xc98a0b, sevCrit: 0xdc2626, hot: 0x2a6fd6, alert: 0xc2410c)
        static let dark = Tokens(fg: 0xf2f2f7, dim: 0x98989d, sevOk: 0x30d158, blockedBorder: 0xff9f0a,
                                 blockedText: 0xffd60a, warn: 0xde935f, lit: 0x8ec07c, litInk: 0x8ec07c,
                                 sevWarn: 0xd7af5f, sevCrit: 0xd75f5f, hot: 0x81a2be, alert: 0xfb8b5e)
    }

    private static func build(_ theme: Theme, _ tokens: Tokens, bg: RGB, card: RGB, rule: RGB, finishedBg: RGB,
                              restedBg: RGB, neglectedBg: RGB, blockedBg: RGB, accentInk: UInt32, name: UInt32, taskTitle: UInt32,
                              finishedTitle: UInt32, childName: UInt32) -> PanelPalette {
        PanelPalette(theme: theme, bg: bg.packed, fg: tokens.fg, dim: tokens.dim, rule: rule.packed, card: card.packed,
                     finishedBg: finishedBg.packed,
                     // color-mix(in srgb, var(--sev-ok) 45%, var(--card-border)), the card border being the rule.
                     finishedRing: RGB(packed: tokens.sevOk).mixedSRGB(rule, 0.45).packed,
                     restedBg: restedBg.packed, neglectedBg: neglectedBg.packed,
                     blockedBg: blockedBg.packed, blockedBorder: tokens.blockedBorder, blockedText: tokens.blockedText,
                     warn: tokens.warn, lit: tokens.lit, litInk: tokens.litInk, sevOk: tokens.sevOk,
                     sevWarn: tokens.sevWarn, sevCrit: tokens.sevCrit, hot: tokens.hot, alert: tokens.alert,
                     accentInk: accentInk, name: name, taskTitle: taskTitle, finishedTitle: finishedTitle,
                     childName: childName)
    }

    /// The phone and iPad use page.html's fixed colours for the device appearance, independent of the Mac frame.
    public static func fixed(dark: Bool) -> PanelPalette {
        let tokens = dark ? Tokens.dark : Tokens.light
        return build(dark ? .dark : .light, tokens,
                     bg: RGB(packed: dark ? 0x1c1c1e : 0xf2f2f7), card: RGB(packed: dark ? 0x2c2c2e : 0xffffff),
                     rule: RGB(packed: dark ? 0x3a3a3c : 0xe5e5ea),
                     finishedBg: RGB(packed: dark ? 0x1f2e22 : 0xe8f5ec),
                     restedBg: RGB(packed: dark ? 0x272729 : 0xf6f6f9), neglectedBg: RGB(packed: dark ? 0x222224 : 0xeeeef2),
                     blockedBg: RGB(packed: dark ? 0x3a2500 : 0xfff3dc),
                     accentInk: dark ? 0x1c1c1e : 0xffffff, name: tokens.fg, taskTitle: tokens.fg,
                     finishedTitle: tokens.fg, childName: tokens.fg)
    }

    /// :root[data-term-theme="light"]: the canvas .03 darker than the terminal, a card .015 lighter with 60% of its chroma.
    private static func lightTerminal(_ terminal: RGB) -> PanelPalette {
        let tokens = Tokens.light
        let term = terminal.oklch
        let card = OKLCh(l: min(1, term.l + 0.015), c: term.c * 0.6, h: term.h).rgb
        return build(.light, tokens,
                     bg: OKLCh(l: term.l - 0.03, c: term.c, h: term.h).rgb, card: card,
                     rule: OKLCh(l: term.l - 0.075, c: term.c, h: term.h).rgb,
                     finishedBg: card.mixedOKLab(RGB(packed: tokens.sevOk), 0.88),
                     restedBg: OKLCh(l: min(1, term.l + 0.0075), c: term.c * 0.6, h: term.h).rgb,
                     neglectedBg: OKLCh(l: term.l - 0.02, c: term.c, h: term.h).rgb,
                     blockedBg: card.mixedOKLab(RGB(packed: tokens.blockedBorder), 0.80),
                     accentInk: 0xffffff, name: tokens.fg, taskTitle: tokens.fg, finishedTitle: tokens.fg,
                     childName: tokens.fg)
    }

    /// :root[data-term-theme="dark"]: a card lifts .03 above the canvas, and names take a pale tint of their ground.
    private static func darkTerminal(_ terminal: RGB) -> PanelPalette {
        let tokens = Tokens.dark
        let term = terminal.oklch
        let bg = OKLCh(l: term.l - 0.03, c: term.c, h: term.h)
        let card = OKLCh(l: bg.l + 0.03, c: bg.c, h: bg.h).rgb
        let finishedBg = card.mixedOKLab(RGB(packed: tokens.sevOk), 0.86)
        func tint(_ ground: RGB, lightness: Double, chroma: Double) -> UInt32 {
            let lch = ground.oklch
            return OKLCh(l: lightness, c: min(chroma, lch.c), h: lch.h).rgb.packed
        }
        return build(.dark, tokens, bg: bg.rgb, card: card, rule: OKLCh(l: bg.l + 0.11, c: bg.c, h: bg.h).rgb,
                     finishedBg: finishedBg, restedBg: OKLCh(l: bg.l + 0.018, c: bg.c, h: bg.h).rgb,
                     neglectedBg: OKLCh(l: bg.l + 0.009, c: bg.c, h: bg.h).rgb, blockedBg: card.mixedOKLab(RGB(packed: tokens.blockedBorder), 0.72),
                     accentInk: bg.rgb.packed,
                     name: tint(card, lightness: 0.86, chroma: 0.035),
                     taskTitle: tint(card, lightness: 0.72, chroma: 0.03),
                     finishedTitle: tint(finishedBg, lightness: 0.72, chroma: 0.03),
                     childName: OKLCh(l: 0.74, c: 0.02, h: 75).rgb.packed)
    }
}

/// An sRGB colour with unrounded channels in 0...1, as CSS keeps them until it paints.
struct RGB {
    let r: Double, g: Double, b: Double

    init(r: Double, g: Double, b: Double) {
        self.r = r
        self.g = g
        self.b = b
    }

    init(packed: UInt32) {
        self.init(r: Double((packed >> 16) & 0xff) / 255, g: Double((packed >> 8) & 0xff) / 255,
                  b: Double(packed & 0xff) / 255)
    }

    init?(hex: String) {
        guard hex.utf8.count == 7, hex.first == "#", let value = UInt32(hex.dropFirst(), radix: 16) else { return nil }
        self.init(packed: value)
    }

    var packed: UInt32 {
        func channel(_ value: Double) -> UInt32 { UInt32((min(1, max(0, value)) * 255).rounded()) }
        return channel(r) << 16 | channel(g) << 8 | channel(b)
    }

    private static func linear(_ value: Double) -> Double {
        value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
    }

    private static func encoded(_ value: Double) -> Double {
        value <= 0.0031308 ? value * 12.92 : 1.055 * pow(value, 1 / 2.4) - 0.055
    }

    /// WCAG relative luminance, with page.html's termTheme threshold for the linear segment.
    var luminance: Double {
        let lin = [r, g, b].map { $0 <= 0.03928 ? $0 / 12.92 : pow(($0 + 0.055) / 1.055, 2.4) }
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    }

    var oklab: (l: Double, a: Double, b: Double) {
        let (lr, lg, lb) = (Self.linear(r), Self.linear(g), Self.linear(b))
        let l = cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb)
        let m = cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb)
        let s = cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb)
        return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
                1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)
    }

    init(oklab: (l: Double, a: Double, b: Double)) {
        let l = pow(oklab.l + 0.3963377774 * oklab.a + 0.2158037573 * oklab.b, 3)
        let m = pow(oklab.l - 0.1055613458 * oklab.a - 0.0638541728 * oklab.b, 3)
        let s = pow(oklab.l - 0.0894841775 * oklab.a - 1.2914855480 * oklab.b, 3)
        self.init(r: Self.encoded(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
                  g: Self.encoded(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
                  b: Self.encoded(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))
    }

    var oklch: OKLCh {
        let lab = oklab
        let degrees = atan2(lab.b, lab.a) * 180 / .pi
        return OKLCh(l: lab.l, c: hypot(lab.a, lab.b), h: degrees < 0 ? degrees + 360 : degrees)
    }

    /// color-mix(in oklab, self share, other).
    func mixedOKLab(_ other: RGB, _ share: Double) -> RGB {
        let (x, y) = (oklab, other.oklab)
        return RGB(oklab: (x.l * share + y.l * (1 - share), x.a * share + y.a * (1 - share),
                           x.b * share + y.b * (1 - share)))
    }

    /// color-mix(in srgb, self share, other).
    func mixedSRGB(_ other: RGB, _ share: Double) -> RGB {
        RGB(r: r * share + other.r * (1 - share), g: g * share + other.g * (1 - share),
            b: b * share + other.b * (1 - share))
    }
}

struct OKLCh {
    let l: Double, c: Double, h: Double

    var rgb: RGB {
        let radians = h * .pi / 180
        return RGB(oklab: (l, c * cos(radians), c * sin(radians)))
    }
}
