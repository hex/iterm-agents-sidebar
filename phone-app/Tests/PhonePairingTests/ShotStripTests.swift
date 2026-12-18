// ABOUTME: Each camera strip line and its actions, including when a frame disagrees with a shot.
// ABOUTME: The Send hold, answer version and upload gate use the phone's clock and no live connection.
import Testing
@testable import PhonePairing

private let name = ShotName("abcdefghijklmnopqrst.jpg")!
private let working = PanelShot(photo: name, state: .working, at: 96)
private let answered = PanelShot(photo: name, state: .answered, at: 98)

private func row(_ state: PanelState? = .idle, _ shots: [PanelShot] = [], reporting: Bool = true,
                 pane: Bool = true, front: String? = nil, vim: String? = nil, id: String = "s") -> PanelRow {
    PanelRow(sessionID: id, depth: 0, label: "Claude", state: state, task: nil, model: nil, context: nil,
             branch: nil, provider: nil, tmuxPane: pane ? PanelPane("%1") : nil, inFront: front, vim: vim,
             shots: shots, shotReplies: reporting)
}

private func strip(_ target: PanelRow?, _ upload: ShotStrip.Upload = .typed(name),
                   last: PanelShot? = nil, send: ShotStrip.Send = .ready, now: Double = 100,
                   fetched: Double? = nil) -> ShotStrip {
    ShotStrip(sessionID: "s", upload: upload, row: target, last: last, send: send, now: now, fetchedAt: fetched)
}

private func check(_ strip: ShotStrip, _ line: ShotStrip.Line, _ actions: [ShotStrip.Action], live: Bool = false) {
    #expect(strip.line == line)
    #expect(strip.actions == actions)
    #expect(strip.sendLive == live)
}

@Test func theEighthShotKeepsAllEightInOrder() {
    let result = ShotStrip.adding(8, to: [1, 2, 3, 4, 5, 6, 7])
    #expect(result.kept == [1, 2, 3, 4, 5, 6, 7, 8])
    #expect(result.dropped == [])
}

@Test func theNinthShotDropsOnlyTheOldest() {
    let result = ShotStrip.adding(9, to: [1, 2, 3, 4, 5, 6, 7, 8])
    #expect(result.kept == [2, 3, 4, 5, 6, 7, 8, 9])
    #expect(result.dropped == [1])
}

@Test func theUploadWinsUntilTheMacNamesTheShot() {
    check(strip(nil, .sending(40)), .message("Sending 40%"), [])
    check(strip(nil, .refused("Photo not sent: no such session")), .message("Photo not sent: no such session"), [.retake])
    let retained = ShotStrip.Upload.retained(name)
    check(strip(row(), retained), .message("It may be in the prompt; look at the terminal"), [.terminal, .send])
    check(strip(nil, retained), .message("It may be in the prompt; look at the terminal"), [.send])
    check(strip(row(.idle, [working]), retained), .message("Claude is looking", detail: "Sent 4 s ago"), [])
    check(strip(nil), .message("The session has gone"), [])
    check(strip(row(id: "another")), .message("The session has gone"), [])
    #expect(!ShotStrip.canPutInPrompt(row(), uploading: true))
    #expect(!ShotStrip.canPutInPrompt(row(reporting: false), uploading: false))
    #expect(!ShotStrip.canPutInPrompt(row(.blocked), uploading: false))
    #expect(ShotStrip.canPutInPrompt(row(.working), uploading: false))
}

@Test func thePromptLinesOfferSendOnlyLiveWhenIdle() {
    let unknown = "In the prompt. The Mac cannot tell whether Claude is working; send it from the terminal or at the Mac"
    let cases: [(PanelState?, String)] = [
        (.idle, "In the prompt. Press Enter to send it"),
        (.working, "In the prompt. Send it once Claude finishes"),
        (.blocked, "In the prompt. Claude is waiting on you; answer that first"),
        (.unknown, unknown), (nil, unknown),
    ]
    for (state, words) in cases {
        check(strip(row(state)), .message(words), [.send, .terminal], live: state == .idle)
        check(strip(row(state, pane: false)), .message(words), [.send], live: state == .idle)
    }
    check(strip(row(.exited, reporting: false)), .message("The session ended; the photo was not sent"), [])
    check(strip(row(front: "vim")), .message("In the prompt. vim is in front of Claude"), [.send, .terminal])
    check(strip(row(reporting: false, front: "vim")),
          .message("In the prompt. The session stopped reporting; send it at the Mac or from the terminal"), [.send, .terminal])
    #expect(!strip(row(vim: "NORMAL")).sendLive)
    #expect(!strip(row(), send: .inFlight).sendLive)
}

@Test func workingFollowsTheModUntilTheEntryDisappears() {
    for state: PanelState? in [.working, .idle, .unknown, nil] {
        check(strip(row(state, [working])), .message("Claude is looking", detail: "Sent 4 s ago"), [])
    }
    check(strip(row(.blocked, [working])), .message("Claude is waiting on you"), [.terminal])
    check(strip(row(.exited, [working])), .message("The session ended before it answered"), [])
    check(strip(row(.blocked, [working], reporting: false)),
          .message("The session stopped reporting; the answer is in the terminal"), [.terminal])
    check(strip(row(.blocked, [working], pane: false)), .message("Claude is waiting on you"), [])
    check(strip(nil, last: working), .message("The session has gone"), [])
    let other = PanelShot(photo: ShotName("bbbbbbbbbbbbbbbbbbbb.jpg")!, state: .answered, at: 99)
    let missing = strip(row(.idle, [other]), last: working)
    check(missing, .message("The Mac lost track of this shot; the answer is in the terminal"), [.terminal])
    #expect(missing.last == working)
}

@Test func endStatesSurviveEvictionUntilAnotherEntryReplacesThem() {
    let stopped = PanelShot(photo: name, state: .stopped("the turn was interrupted"), at: 99)
    check(strip(row(.idle, [stopped]), last: working), .message("Stopped: the turn was interrupted"), [.terminal])
    check(strip(nil, last: stopped), .message("Stopped: the turn was interrupted"), [])
    check(strip(nil, last: answered), .answer, [.openPhoto])
    let first = strip(row(.idle, [answered]))
    check(first, .answer, [.openPhoto])
    #expect(first.fetchAt == 98)
    #expect(strip(row(.idle, [answered]), fetched: 98).fetchAt == nil)
    #expect(strip(row(), last: answered, fetched: 98).fetchAt == nil)
    let again = PanelShot(photo: name, state: .answered, at: 99)
    #expect(strip(row(.idle, [again]), last: answered, fetched: 98).fetchAt == 99)
    #expect(strip(row(.idle, [working]), last: answered).last == working)
}

@Test func queuedShotKeepsItsTerminalActionUntilItsTurnStarts() {
    let queued = PanelShot(photo: name, state: .queued, at: 91)
    let line = ShotStrip.Line.message("Queued behind Claude's turn; it goes when the turn ends. If it does not, look at the terminal")
    let first = strip(row(.working, [queued]))
    check(first, line, [.terminal])
    let evicted = strip(row(), last: first.last)
    check(evicted, line, [.terminal])
    #expect(strip(row(.working, [working]), last: evicted.last).last == working)
}

@Test func theSendHoldEndsAtTenSecondsOrTheFirstFrameNamingTheShot() {
    let sent = ShotStrip.Send.accepted(at: 90)
    let early = strip(row(), send: sent, now: 99.999)
    #expect(early.holding && !early.sendLive)
    let expired = strip(row(), send: sent)
    #expect(!expired.holding && expired.sendLive)
    #expect(!strip(row(reporting: false), send: sent).sendLive)
    for state: PanelShot.State in [.working, .answered, .stopped("interrupted"), .queued] {
        let shot = PanelShot(photo: name, state: state, at: 91)
        let named = strip(row(.idle, [shot]), send: sent, now: 92)
        #expect(!named.holding && !named.sendLive)
    }
}
