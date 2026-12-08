// ABOUTME: Checks the terminal's POST /term: the bytes the phone sends for a row's pane, and what the view says for the
// ABOUTME: Mac's answer, each refusal the authorization matrix gives it, and a search or exchange that got no answer.
import Foundation
import Testing
@testable import PhonePairing

private let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)

/// A reply as the gateway's _reply writes one.
private func reply(_ status: Int, _ phrase: String, _ body: String) throws -> HTTPReply {
    let head = "HTTP/1.1 \(status) \(phrase)\r\nContent-Type: application/json\r\nContent-Length: \(body.utf8.count)\r\n"
        + "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
    return try HTTPReply.parse(Data((head + body).utf8))
}

private func ended(_ opened: TerminalOpened) -> TerminalEnd? {
    if case let .ended(end) = opened { end } else { nil }
}

@Test func theOpenNamesTheRowsPaneAndNothingElse() {
    let pane = PanelPane("%12")!
    let sent = String(decoding: TerminalOpening.request(pane, to: mac, port: 49152), as: UTF8.self)
    #expect(sent == "POST /term HTTP/1.1\r\nHost: 192.0.2.40:49152\r\nContent-Type: application/json\r\n"
            + "Content-Length: 14\r\nConnection: close\r\n\r\n{\"pane\":\"%12\"}")
}

@Test func theMacsAnswerIsTheTerminalsID() throws {
    let opened = TerminalOpening.read(try reply(200, "OK", #"{"id":"qL2v0k7Rz-9Xc_4bN1pA3w"}"#))
    #expect(opened == .opened(TerminalID("qL2v0k7Rz-9Xc_4bN1pA3w")!))
}

// The gateway routes /term/<id>/ws only for 22 base64url characters, what secrets.token_urlsafe(16) makes.
@Test func anIDOfAnotherLengthIsNoAnswer() throws {
    let end = ended(TerminalOpening.read(try reply(200, "OK", #"{"id":"qL2v0k7Rz-9Xc_4bN1pA3"}"#)))
    #expect(end == .unanswered("the Mac's answer names the terminal \"qL2v0k7Rz-9Xc_4bN1pA3\", which is not a terminal id."))
}

// The id goes into the socket's path: one that could leave it reads as an answer the app cannot read.
@Test func anIDThatCouldLeaveItsPathIsNoAnswer() throws {
    let end = ended(TerminalOpening.read(try reply(200, "OK", #"{"id":"../live"}"#)))
    #expect(end == .unanswered("the Mac's answer names the terminal \"../live\", which is not a terminal id."))
    #expect(end?.words == "No answer from the Mac about the terminal: the Mac's answer names the terminal "
            + "\"../live\", which is not a terminal id. A terminal it made and this phone never opened ends within 30 s.")
}

@Test func eachRefusalOfTheOpenReadsAsTheSpecSaysIt() throws {
    let words = try [
        (400, "Bad Request", "malformed pane"),
        (404, "Not Found", "no such pane"),
        (409, "Conflict", "this phone already has four terminals"),
        (503, "Service Unavailable", "tmux not found"),
        (503, "Service Unavailable", "phone access changed"),
        (403, "Forbidden", "not paired"),
    ].map { status, phrase, error in
        ended(TerminalOpening.read(try reply(status, phrase, #"{"error":"\#(error)"}"#)))?.words
    }
    #expect(words == [
        "The Mac refused to open a terminal: malformed pane.",
        "The Mac no longer lists this pane: its session left tmux or closed, or the Mac has not sent this phone the "
            + "panel since its ports opened.",
        "This phone already holds four terminals on the Mac. One that is not open ends within 30 s of its open, and one "
            + "whose phone stopped answering within 35 s.",
        "The Mac found no tmux in /opt/homebrew/bin, /usr/local/bin, /opt/local/bin or /usr/bin.",
        "The Mac refused to open a terminal: phone access changed on the Mac.",
        "The Mac refused to open a terminal: this device is not paired with the Mac.",
    ])
}

// A refusal at every address comes from no Mac the panel found (decision 16), so it reads as the panel's Mac not found.
@Test func aSearchThatFoundNoMacSaysTheTerminalDidNotOpen() {
    let end = TerminalEnd(openingFailure: MacDialError.everyAddressRefused)
    #expect(end.words == "The terminal did not open: Mac not found: no address answered with this Mac's key. On a "
            + "guest or IoT Wi-Fi, devices may not reach each other. Join the Mac's network or use Tailscale.")
}

@Test func anExchangeWithNoAnswerSaysTheTerminalMayStandForUpTo30Seconds() {
    let end = TerminalEnd(openingFailure: MacConnectionError.timedOut)
    #expect(end.words == "No answer from the Mac about the terminal: The Mac did not reply before the connection "
            + "deadline. A terminal it made and this phone never opened ends within 30 s.")
}
