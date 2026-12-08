// ABOUTME: Checks the panel's wording of ages and resets, worked from page.html's duration, waited, forHumans,
// ABOUTME: reportAge and untilReset, so the phone's cards say what the Mac's say.
import Testing
@testable import PhonePairing

@Test func agesAndResetsReadAsThePanelWritesThem() {
    #expect([0.4, 59, 60, 3599, 3600, 86399, 86400 * 3 + 5].map(PanelWords.duration)
            == ["<1m", "<1m", "1m", "59m", "1h", "23h", "3d"])
    #expect([12, 59.4, 89, 3570, 5400, 86400 * 2].map(PanelWords.forHumans)
            == ["12s", "59s", "1m", "1h", "1h 30m", "2d"])
    #expect([10, 125, 7300].map { PanelWords.reportAge(since: 1000, now: 1000 + $0) } == ["10s", "2m", "2h"])
    #expect([-5, 2280, 14400, 259200, 86400 + 3 * 3600 + 60].map { PanelWords.untilReset(at: 1000 + $0, now: 1000) }
            == ["now", "38m", "4h", "3d", "1d 3h"])
}

// Spoken, a passed reset is no "resets in now": the window has reset, and reads empty until the next reading.
@Test func aResetIsSpokenAsWhenItComesOrThatItCame() {
    #expect([2280, 0, -5].map { PanelWords.resetsIn(at: 1000 + $0, now: 1000) } == ["resets in 38m", "has reset", "has reset"])
}
