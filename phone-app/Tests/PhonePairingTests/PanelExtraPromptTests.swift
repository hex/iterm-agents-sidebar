// ABOUTME: Checks the owner's words for the taskmaster as the phone's box holds them: what a save sends, their count and
// ABOUTME: when the Mac would take them.
import Testing
@testable import PhonePairing

@Test func theExtraPromptIsSentWithoutBlankEndsAndCountedAsTheMacCountsIt() {
    let typed = PanelExtraPrompt("  You may push.\nAsk me 👩‍👩‍👧 first. \n\n")
    #expect(typed.words == "You may push.\nAsk me 👩‍👩‍👧 first.")
    // 13 letters, the line break, 7, the family's 5 code points, 7.
    #expect(typed.count == "33 of 2,000")
    #expect(PanelExtraPrompt(String(repeating: "a", count: 1999)).count == "1,999 of 2,000")
}

@Test func theRowShowsHowTheWordsBeginOnOneShortLine() {
    #expect(PanelExtraPrompt(" You may push.\n\nLeave  main to me. ").start == "You may push. Leave main to me.")
    #expect(PanelExtraPrompt(String(repeating: "a", count: 100)).start == String(repeating: "a", count: 100))
    #expect(PanelExtraPrompt(String(repeating: "a", count: 101)).start == String(repeating: "a", count: 99) + "…")
}

@Test func aSaveWaitsForWordsTheMacDoesNotHoldYetAndWouldTake() {
    let saved = "Leave main to me."
    let cases = [("Leave main to me.", false), (" Leave main to me. \n", false), ("", true), ("Leave it.", true),
                 (String(repeating: "a", count: 2000), true), (String(repeating: "a", count: 2001), false)]
    for (typed, savable) in cases {
        #expect(PanelExtraPrompt(typed).isSavable(over: saved) == savable, "\(typed.prefix(20)) (\(typed.count))")
    }
}
