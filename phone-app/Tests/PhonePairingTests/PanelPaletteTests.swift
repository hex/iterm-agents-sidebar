// ABOUTME: Checks the panel's colours derived from the terminal background against what WebKit and Chrome resolve
// ABOUTME: from page.html's own rules, and the fixed palettes page.html uses when it follows no terminal.
import Testing
@testable import PhonePairing

private func hex(_ value: UInt32) -> String { String(format: "#%06x", value) }

@Test func darkDeviceWithLightTerminalUsesFixedDarkColours() {
    let frame = PanelFrame(groups: [], terminalBackground: "#fdf6e3")
    #expect(PanelPalette.of(terminalBackground: frame.terminalBackground, systemDark: true).theme == .light)
    let palette = PanelPalette.fixed(dark: true)
    #expect(palette.theme == .dark)
    #expect(palette.bg == 0x1c1c1e)
}

@Test func lightDeviceWithDarkTerminalUsesFixedLightColours() {
    let frame = PanelFrame(groups: [], terminalBackground: "#151728")
    #expect(PanelPalette.of(terminalBackground: frame.terminalBackground, systemDark: false).theme == .dark)
    let palette = PanelPalette.fixed(dark: false)
    #expect(palette.theme == .light)
    #expect(palette.bg == 0xf2f2f7)
}

// Read off page.html in Chrome beside a terminal background of #fdf6e3 (the design lab's round 3 probe).
@Test func aLightTerminalGivesTheCanvasAndCardsPageHtmlDerives() {
    let palette = PanelPalette.of(terminalBackground: "#fdf6e3", systemDark: true)
    #expect(palette.theme == .light)
    #expect([palette.bg, palette.card, palette.rule, palette.finishedBg, palette.blockedBg, palette.finishedRing].map(hex)
            == ["#f3ecd9", "#fffbf0", "#e4ddcb", "#e6edd9", "#ffe8cc", "#8db689"])
    #expect([palette.name, palette.taskTitle, palette.blockedBorder, palette.dim].map(hex)
            == ["#1c1c1e", "#1c1c1e", "#ff9500", "#6c6c70"])
}

// Read off page.html in Chrome beside a terminal background of #151728.
@Test func aDarkTerminalGivesTheCanvasCardsAndTintedNamesPageHtmlDerives() {
    let palette = PanelPalette.of(terminalBackground: "#151728", systemDark: false)
    #expect(palette.theme == .dark)
    #expect([palette.bg, palette.card, palette.rule, palette.finishedBg, palette.blockedBg, palette.finishedRing].map(hex)
            == ["#0e1021", "#151728", "#282a3d", "#1c2e32", "#4e3b34", "#2b7549"])
    #expect([palette.name, palette.taskTitle, palette.finishedTitle, palette.childName].map(hex)
            == ["#cbcfe8", "#a0a3b8", "#94a9ad", "#b2a99d"])
    #expect([palette.blockedBorder, palette.accentInk].map(hex) == ["#ff9f0a", "#0e1021"])
}

// page.html's stylesheet: the :root tokens, and the dark block macOS's dark theme takes.
@Test func withNoTerminalTheSystemThemePicksPageHtmlsFixedPalette() {
    let light = PanelPalette.of(terminalBackground: nil, systemDark: false)
    #expect(light.theme == .light)
    #expect([light.bg, light.card, light.finishedBg, light.blockedBg, light.blockedBorder, light.restedBg, light.neglectedBg]
            .map(hex) == ["#f2f2f7", "#ffffff", "#e8f5ec", "#fff3dc", "#ff9500", "#f6f6f9", "#eeeef2"])
    let dark = PanelPalette.of(terminalBackground: nil, systemDark: true)
    #expect(dark.theme == .dark)
    #expect([dark.bg, dark.card, dark.finishedBg, dark.blockedBg, dark.blockedBorder, dark.name, dark.restedBg, dark.neglectedBg]
            .map(hex) == ["#1c1c1e", "#2c2c2e", "#1f2e22", "#3a2500", "#ff9f0a", "#f2f2f7", "#272729", "#222224"])
}

// WCAG relative luminance of #777777 is 0.184, of #bbbbbb 0.497: dark below 0.4.
@Test func theTerminalsLuminancePicksTheTheme() {
    // Either side of page.html's 0.4: #a9a9a9 has a luminance of .397, #aaaaaa .402.
    #expect(PanelPalette.of(terminalBackground: "#a9a9a9", systemDark: false).theme == .dark)
    #expect(PanelPalette.of(terminalBackground: "#aaaaaa", systemDark: true).theme == .light)
    #expect(PanelPalette.of(terminalBackground: "#777777", systemDark: false).theme == .dark)
    #expect(PanelPalette.of(terminalBackground: "#bbbbbb", systemDark: true).theme == .light)
}
