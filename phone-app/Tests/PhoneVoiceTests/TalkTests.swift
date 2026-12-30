// ABOUTME: What the owner of a conversation has to do with the sound, and what a screen shows beside the conversation.
import Foundation
import Testing
@testable import PhoneVoice

private let web = Wait(question: String(repeating: "1", count: 32), session: "Web shop", kind: .choice([
    Asked(text: "café 𝄞?", options: ["merge now", "use red", "use blue"], several: false),
]))

/// The conversation after `events`, with what the last of them asked for.
private func after(_ events: [Event]) -> (talk: Talk, steps: [Talk.Step]) {
    var talk = Talk()
    var steps: [Talk.Step] = []
    for event in events { steps = talk.handle(event) }
    return (talk, steps)
}

private let speaking: [Event] = [.begin, .arrived([web])]
private let listening = speaking + [.speechEnded(1)]
private let confirming = listening + [.heard(2, "red", final: true), .speechEnded(3)]
private let sending = confirming + [.heard(4, "yes", final: true)]

private struct Lost: Error {}

struct TalkTests {
    @Test func `the audio session opens with the first line and not again`() {
        #expect(after([.begin]).steps == [.ask])
        #expect(after(speaking).steps == [.open, .say(1, "One agent waits. Web shop asks: café 𝄞? One, merge now. "
            + "Two, use red. Three, use blue.")])
        #expect(after(listening + [.heard(2, "red", final: true)]).steps == [.stopListening, .say(3, "Two, use red. Send it?")])
    }

    @Test(arguments: [speaking, listening, confirming, sending, [.begin, .unreachable], sending + [.answered(.sent)]])
    func `every end closes the audio session`(events: [Event]) {
        #expect(after(events + [.cutOff(.screenClosed)]).steps.last == .close)
        #expect(after(events + [.cutOff(.screenClosed), .cutOff(.appGone)]).steps == [])
    }

    @Test func `an end before the first line leaves the radio alone`() {
        #expect(after([.begin, .cutOff(.screenClosed)]).steps == [])
    }

    @Test func `the microphone stops when the conversation stops listening`() {
        #expect(after(listening + [.button(.skip)]).steps == [.stopListening, .ask])
        #expect(after(confirming + [.tap(.yes)]).steps.first == .stopListening)
        #expect(after(listening + [.heard(2, "stop", final: true)]).steps == [.stopListening, .close])
        #expect(after(listening + [.heard(2, "use", final: false)]).steps == [])
    }

    @Test func `the ring stands on the choice being read`() {
        var talk = after(speaking).talk
        let text = "One agent waits. Web shop asks: café 𝄞? One, merge now. Two, use red. Three, use blue."
        func offset(_ words: String) -> Int { (text as NSString).range(of: words).location }
        for (words, choice) in [("Web", nil), ("One, merge", 1), ("now", 1), ("Two", 2), ("red", 2), ("blue", 3)] as [(String, Int?)] {
            talk.reads(1, at: offset(words))
            #expect(talk.reading == choice, "at \(words)")
        }
        _ = talk.handle(.speechEnded(1))
        #expect(talk.reading == nil)
        _ = talk.handle(.heard(2, "red", final: true))
        talk.reads(1, at: offset("blue"))
        #expect(talk.reading == nil, "a late word of the line before")
        talk.reads(3, at: 0)
        #expect(talk.reading == 2)
        talk.reads(3, at: ("Two, use red. " as NSString).length)
        #expect(talk.reading == nil, "Send it? names no choice")

        talk = after(speaking + [.button(.skip)]).talk
        talk.reads(1, at: offset("blue"))
        #expect(talk.reading == nil, "a late word of a line that was skipped")
    }

    @Test func `a confirmed answer goes out once`() throws {
        var (talk, steps) = after(sending)
        #expect(steps.count == 2)
        #expect(steps.first == .stopListening)
        guard case .send(let answer) = steps.last else { throw Lost() }
        #expect(String(decoding: try JSONEncoder().encode(answer.question), as: UTF8.self) == "\"\(String(repeating: "1", count: 32))\"")
        steps = [.heard(4, "yes", final: true), .tap(.yes), .button(.answerNow)].flatMap { talk.handle($0) }
        #expect(steps == [])
        #expect(talk.handle(.answered(.sent)) == [.say(5, "Sent.")])
        #expect(talk.asked == [], "an answered question takes no tap")
        #expect(talk.handle(.tap(.yes)) == [])
    }

    @Test func `only an answer that is understood counts as someone there`() {
        #expect(after(listening).talk.understood == 0)
        #expect(after(listening + [.heard(2, "red", final: false)]).talk.understood == 0)
        #expect(after(listening + [.heard(2, "red", final: true)]).talk.understood == 1)
        #expect(after(listening + [.heard(2, "use", final: true)]).talk.understood == 1, "it fits two choices")
        #expect(after(sending).talk.understood == 2)
        let missed = listening + [.heard(2, "mumble", final: true), .speechEnded(3)]
        #expect(after(missed).talk.understood == 0)
        #expect(after(missed + [.heard(4, "skip", final: true)]).talk.understood == 1)
        #expect(after(missed + [.heard(4, "mumble", final: true), .speechEnded(5), .heard(6, "mumble", final: true)]).talk.understood == 0)
    }

    @Test func `the words heard go with their listen`() {
        var talk = after(listening).talk
        _ = talk.handle(.heard(1, "late", final: false))
        #expect(talk.heard == "")
        _ = talk.handle(.heard(2, "use", final: false))
        #expect(talk.heard == "use")
        _ = talk.handle(.button(.skip))
        #expect(talk.heard == "")
    }

    @Test func `a broken microphone ends the conversation with its words`() {
        var talk = after(listening).talk
        #expect(talk.broke("No microphone.", listen: 2) == [.stopListening, .close])
        #expect(talk.failure == "No microphone.")
        #expect(talk.closesAfter == nil)

        talk = after(listening + [.button(.skip)]).talk
        #expect(talk.broke("No microphone.", listen: 2) == [], "that listen was stopped")
        #expect(talk.failure == nil)

        talk = after(speaking).talk
        #expect(talk.broke("No session.") == [.stopSpeaking, .close])
        #expect(talk.failure == "No session.")

        talk = after(speaking + [.cutOff(.screenClosed)]).talk
        #expect(talk.broke("No session.") == [], "the conversation had ended")
        #expect(talk.failure == nil)
    }

    @Test func `the screen stays when it has something to say`() {
        #expect(after(listening).talk.closesAfter == nil)
        #expect(after(listening + [.cutOff(.call)]).talk.closesAfter == .zero)
        #expect(after([.begin, .arrived([]), .speechEnded(1)]).talk.closesAfter == .seconds(2))
        #expect(after([.begin, .arrived([])]).talk.closesAfter == nil, "its line is still being said")
        #expect(after([.begin, .unreachable, .speechEnded(1)]).talk.closesAfter == nil)
        #expect(after([.begin, .notSetUp, .speechEnded(1)]).talk.closesAfter == nil)
    }

    @Test func `after words that fit two choices only those two take a tap`() {
        #expect(after(listening).talk.asked == [1, 2, 3])
        let narrowed = after(listening + [.heard(2, "use", final: true)]).talk
        #expect(narrowed.asked == [2, 3])
        #expect(after(confirming).talk.asked == [1, 2, 3], "a tap may replace the pick")
    }

    @Test func `a question the voice skips takes no answer while it still stands`() {
        let twice = listening + [.heard(2, "mumble", final: true), .speechEnded(3), .heard(4, "mumble", final: true), .speechEnded(5)]
        #expect(after(twice).talk.skipped == false)
        let (talk, steps) = after(twice + [.heard(6, "mumble", final: true)])
        #expect(steps == [.stopListening, .say(7, "Skipped.")])
        #expect(talk.screen.wait == web)
        #expect(talk.skipped)
        #expect(talk.asked == [])
    }
}
