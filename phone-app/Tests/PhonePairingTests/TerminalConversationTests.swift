// ABOUTME: Checks the phone's side of a terminal's WebSocket: the upgrade it asks for and how it reads the answer, the
// ABOUTME: frames it masks, what it does with each frame and close from the Mac, and the end each leaves for the view.
import Foundation
import Testing
@testable import PhonePairing

private let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
private let id = TerminalID("qL2v0k7Rz-9Xc_4bN1pA3w")!
/// RFC 6455 §1.3's example key, "the sample nonce", and the accept it gives.
private let key = Array("the sample nonce".utf8)
private let accept = "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
/// RFC 6455 §5.7's example mask.
private let mask: [UInt8] = [0x37, 0xfa, 0x21, 0x3d]

private func conversation() -> TerminalConversation {
    TerminalConversation(id: id, key: key, mask: { mask })
}

private func data(_ text: String) -> Data { Data(text.utf8) }

private func switching(_ accept: String = accept) -> Data {
    switching(fields: ["Upgrade: websocket", "Connection: Upgrade", "Sec-WebSocket-Accept: \(accept)"])
}

/// A 101 with the header fields `fields`, then the gateway's Cache-Control.
private func switching(fields: [String]) -> Data {
    data((["HTTP/1.1 101 Switching Protocols"] + fields + ["Cache-Control: no-store"]).joined(separator: "\r\n")
         + "\r\n\r\n")
}

/// A refusal as the gateway's _reply writes one.
private func refusal(_ status: Int, _ phrase: String, _ error: String) -> Data {
    let body = #"{"error":"\#(error)"}"#
    return data("HTTP/1.1 \(status) \(phrase)\r\nContent-Type: application/json\r\nContent-Length: \(body.utf8.count)\r\n"
                + "Cache-Control: no-store\r\nConnection: close\r\n\r\n" + body)
}

private func ends(_ steps: [TerminalStep]) -> [TerminalEnd] {
    steps.compactMap { if case let .end(end) = $0 { end } else { nil } }
}

@Test func theUpgradeAsksForTheTerminalsSocketWithItsKey() {
    let sent = String(decoding: conversation().upgradeRequest(to: mac, port: 49152), as: UTF8.self)
    #expect(sent == "GET /term/qL2v0k7Rz-9Xc_4bN1pA3w/ws HTTP/1.1\r\nHost: 192.0.2.40:49152\r\nUpgrade: websocket\r\n"
            + "Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
}

@Test func aSwitchWithTheKeysAcceptOpensTheTerminal() {
    var talk = conversation()
    #expect(talk.received(switching()) == [])
    #expect(talk.state == .open)
}

// The answer can come in pieces, and the Mac's first output can ride in the same read as its head.
@Test func theHeadMayComeInPiecesWithOutputBehindIt() {
    var talk = conversation()
    let whole = switching() + Data([0x82, 0x02, 0x68, 0x69])
    #expect(talk.received(whole.prefix(20)) == [])
    #expect(talk.state == .upgrading)
    #expect(talk.received(whole.dropFirst(20)) == [.show([0x68, 0x69])])
    #expect(talk.state == .open)
}

@Test func aSwitchWithAnotherAcceptIsAnAnswerTheAppCannotRead() {
    var talk = conversation()
    let steps = talk.received(switching("AAAAAAAAAAAAAAAAAAAAAAAAAAA="))
    #expect(ends(steps).map(\.words) == [
        "The Mac's answer to the terminal could not be read: its Sec-WebSocket-Accept does not match the key sent."])
}

// RFC 6455 §4.1: a 101 opens a WebSocket only when it says so in Upgrade and in Connection, and turns on no extension
// the upgrade did not ask for; the app asks for none.
@Test func aSwitchThatIsNotToThisWebSocketIsAnAnswerTheAppCannotRead() {
    let keyed = "Sec-WebSocket-Accept: \(accept)"
    let unread = [
        [keyed, "Connection: Upgrade"],
        ["Upgrade: h2c", "Connection: Upgrade", keyed],
        ["Upgrade: websocket", keyed],
        ["Upgrade: websocket", "Connection: close", keyed],
        ["Upgrade: websocket", "Connection: Upgrade", keyed, "Sec-WebSocket-Extensions: permessage-deflate"],
    ].flatMap { fields in
        var talk = conversation()
        let steps = talk.received(switching(fields: fields))
        #expect(talk.state == .ended)
        return ends(steps)
    }
    #expect(unread == [
        .unreadableUpgrade("it switched protocols with no Upgrade"),
        .unreadableUpgrade("it switched to \"h2c\", not to a WebSocket"),
        .unreadableUpgrade("it switched protocols with no Connection"),
        .unreadableUpgrade("its Connection says \"close\", not Upgrade"),
        .unreadableUpgrade("it turned on an extension the app did not ask for, \"permessage-deflate\""),
    ])
}

// Field names and these two values read in any case, and Connection is a list (RFC 9110 §7.6.1).
@Test func aSwitchSpelledInAnotherCaseOrWithMoreInConnectionOpensTheTerminal() {
    var talk = conversation()
    let steps = talk.received(switching(fields: ["upgrade: WebSocket", "connection: keep-alive, upgrade",
                                                 "sec-websocket-accept: \(accept)"]))
    #expect(steps == [])
    #expect(talk.state == .open)
}

@Test func eachRefusalOfTheSocketReadsAsTheSpecSaysIt() {
    let refused = [
        refusal(404, "Not Found", "no such terminal"),
        refusal(409, "Conflict", "this terminal is already open"),
        refusal(503, "Service Unavailable", "the terminal could not start"),
        refusal(503, "Service Unavailable", "phone access changed"),
    ].map { reply in
        var talk = conversation()
        return ends(talk.received(reply) + talk.connectionEnded()).map(\.words)
    }
    #expect(refused == [
        ["The terminal ended on the Mac before it opened: one not opened within 30 s ends."],
        ["This terminal is already open on another connection."],
        ["The Mac could not start tmux for this terminal."],
        ["The Mac refused to open a terminal: phone access changed on the Mac."],
    ])
}

// The refusal's body is read whole, by its length, even when the head comes first.
@Test func aRefusalIsReadOnceItsBodyHasCome() {
    var talk = conversation()
    let reply = refusal(404, "Not Found", "no such terminal")
    #expect(talk.received(reply.dropLast(5)) == [])
    #expect(ends(talk.received(reply.suffix(5))) == [.refused(.noSuchTerminal)])
}

@Test func aConnectionThatClosesBeforeAnyAnswerSaysSo() {
    var talk = conversation()
    #expect(ends(talk.connectionEnded()).map(\.words) == [
        "No answer from the Mac about the terminal: the Mac closed the connection before it answered the socket. "
            + "A terminal it made and this phone never opened ends within 30 s."])
}

@Test func aConnectionThatClosesPartWayThroughTheAnswerSaysHowFarItGot() {
    var talk = conversation()
    _ = talk.received(refusal(404, "Not Found", "no such terminal").prefix(30))
    #expect(ends(talk.connectionEnded()) == [.unreadableUpgrade("the connection closed 30 bytes into its answer")])
}

// The phone holds no more of an answer than a refusal could need.
@Test func anAnswerLongerThanARefusalRunsIsUnreadable() {
    var endless = conversation()
    let head = endless.received(Data(repeating: 0x61, count: 16385))
    var long = conversation()
    let body = long.received(data("HTTP/1.1 404 Not Found\r\nContent-Length: 65537\r\nConnection: close\r\n\r\n"))
    #expect(ends(head + body) == [
        .unreadableUpgrade("its head runs past 16384 bytes"),
        .unreadableUpgrade("its body of 65537 bytes is longer than a refusal runs"),
    ])
}


// After the 101: what the Mac's frames do.

private func opened() -> TerminalConversation {
    var talk = conversation()
    _ = talk.received(switching())
    return talk
}

/// RFC 6455 §5.7's masked "Hello", as the phone's pong: FIN and opcode 10, the mask bit and length 5, the mask, the bytes.
private let maskedHelloPong = Data([0x8a, 0x85, 0x37, 0xfa, 0x21, 0x3d, 0x7f, 0x9f, 0x4d, 0x51, 0x58])
/// The phone's close of 1002, masked: 0x03ea XOR 0x37fa.
private let protocolErrorClose = Data([0x88, 0x82, 0x37, 0xfa, 0x21, 0x3d, 0x34, 0x10])

@Test func binaryFramesOfEachLengthFormAreThePanesOutput() {
    var talk = opened()
    let medium = [UInt8](repeating: 0x6d, count: 256)
    let largest = [UInt8](repeating: 0x6c, count: 65536)
    let steps = talk.received(Data([0x82, 0x01, 0x61, 0x82, 0x7e, 0x01, 0x00] + medium)
                              + Data([0x82, 0x7f, 0, 0, 0, 0, 0, 1, 0, 0] + largest))
    #expect(steps == [.show([0x61]), .show(medium), .show(largest)])
}

@Test func aFrameSplitAcrossReadsIsShownWhenWhole() {
    var talk = opened()
    #expect(talk.received(Data([0x82, 0x03, 0x61])) == [])
    #expect(talk.received(Data([0x62, 0x63])) == [.show([0x61, 0x62, 0x63])])
}

@Test func aPingIsAnsweredWithAMaskedPongOfTheSameBytesAndAPongIsHeard() {
    var talk = opened()
    #expect(talk.received(Data([0x89, 0x05] + Array("Hello".utf8))) == [.send(maskedHelloPong)])
    #expect(talk.received(Data([0x8a, 0x00])) == [])
    #expect(talk.state == .open)
}

// The phone answers a close with a close of the same code, then the view reads it.
@Test func theMacsCloseIsEchoedAndEndsTheTerminal() {
    var talk = opened()
    let steps = talk.received(Data([0x88, 0x08, 0x03, 0xe8] + Array("exited".utf8)))
    #expect(steps == [.send(Data([0x88, 0x82, 0x37, 0xfa, 0x21, 0x3d, 0x34, 0x12])), .end(.exited)])
    #expect(talk.state == .ended)
    #expect(talk.received(Data([0x82, 0x01, 0x61])) == [])
    #expect(talk.connectionEnded() == [])
}

@Test func eachCloseFromTheMacReadsAsTheSpecSaysIt() {
    let closes: [(UInt16, String)] = [
        (1000, "exited"), (1000, "another pane picked"), (1001, "no answer"), (1008, "message refused"),
        (1008, "not a resize"), (1008, "size out of range"), (1008, "phone access changed"), (1011, "boom"), (1011, ""),
    ]
    let words = closes.map { code, reason in
        var talk = opened()
        let payload = [UInt8(code >> 8), UInt8(code & 0xff)] + Array(reason.utf8)
        return ends(talk.received(Data([0x88, UInt8(payload.count)] + payload))).map(\.words)
    }
    #expect(words == [
        ["The terminal ended: its pane closed, or its tmux server is gone."],
        ["The terminal closed because another pane was picked. Your keys would have gone to that pane."],
        ["The Mac heard nothing from this phone for a whole 15 s and closed the terminal."],
        ["The Mac refused a message from this phone and closed the terminal."],
        ["The Mac took a text message from this phone for something other than a resize and closed the terminal."],
        ["The Mac refused this phone's size and closed the terminal."],
        ["Phone access changed on the Mac (this phone forgotten, or access suspended or turned off), and the terminal "
            + "closed."],
        ["The Mac closed the terminal (code 1011, boom)."],
        ["The Mac closed the terminal (code 1011)."],
    ])
}

@Test func aConnectionThatEndsUnderAnOpenTerminalSaysItEndedWithoutAClose() {
    var talk = opened()
    #expect(ends(talk.connectionEnded()).map(\.words) == [
        "The connection to the Mac ended without a close: phone access may be off, or the network dropped."])
}

// The socket carries binary output, pings, pongs and closes from the Mac, each whole and unmasked; anything else
// closes it with 1002, judged from the frame's head alone.
@Test func whatTheSocketNeverCarriesClosesItWith1002() {
    let frames: [[UInt8]] = [
        [0x81, 0x01, 0x61],
        [0x02, 0x01, 0x61],
        [0x80, 0x01, 0x61],
        [0x09, 0x00],
        [0x82, 0x81, 0x01, 0x02, 0x03, 0x04, 0x61],
        [0x83, 0x00],
        [0xc2, 0x00],
        [0x82, 0x7f, 0, 0, 0, 0, 0, 1, 0, 1],
        [0x89, 0x7e, 0x00, 0x7e],
    ]
    let readings = frames.map { frame in
        var talk = opened()
        return talk.received(Data(frame))
    }
    #expect(readings == [
        "a text message", "a fragment", "a fragment", "a fragment", "a masked frame", "a frame of opcode 3",
        "a frame with reserved bits set", "a frame of 65537 bytes, over 64 KiB", "a control frame over 125 bytes",
    ].map { [.send(protocolErrorClose), .end(.unreadableMessage($0))] })
    #expect(TerminalEnd.unreadableMessage("a text message").words
            == "The Mac sent a message this app cannot read (a text message), and the terminal closed.")
}


// What the phone sends: its size, what the owner types, and its close.

/// A masked frame from the phone, read back with the RFC's mask: its first two bytes, then its payload.
private func unmasked(_ step: TerminalStep) -> (head: [UInt8], payload: [UInt8])? {
    guard case let .send(frame) = step else { return nil }
    let bytes = [UInt8](frame)
    let start = bytes.count - Int(bytes[1] & 0x7f)
    #expect(Array(bytes[(start - 4)..<start]) == mask)
    return (Array(bytes.prefix(2)), bytes[start...].enumerated().map { $1 ^ mask[$0 % 4] })
}

private func resize(_ steps: [TerminalStep]) -> [String] {
    steps.compactMap(unmasked).map { frame in
        #expect(frame.head[0] == 0x81)
        return String(decoding: frame.payload, as: UTF8.self)
    }
}

@Test func theSizeAskedBeforeTheSocketOpensIsSentAsItOpens() {
    var talk = conversation()
    #expect(talk.fit(columns: 44, rows: 30) == [])
    #expect(resize(talk.received(switching())) == [#"{"resize":[44,30]}"#])
}

@Test func aNewSizeIsSentOnceAndTheSameSizeNotAgain() {
    var talk = opened()
    let first = resize(talk.fit(columns: 44, rows: 30))
    let again = talk.fit(columns: 44, rows: 30)
    let turned = resize(talk.fit(columns: 92, rows: 18))
    #expect(first == [#"{"resize":[44,30]}"#])
    #expect(again == [])
    #expect(turned == [#"{"resize":[92,18]}"#])
}

// The Mac closes on a size outside 20 to 500 columns by 5 to 200 rows, so the phone never asks for one.
@Test func theSizeAskedStaysInsideWhatTheMacTakes() {
    var talk = opened()
    let small = resize(talk.fit(columns: 10, rows: 3))
    let large = resize(talk.fit(columns: 600, rows: 300))
    let none = talk.fit(columns: 0, rows: 30) + talk.fit(columns: 44, rows: -1)
    #expect(small == [#"{"resize":[20,5]}"#])
    #expect(large == [#"{"resize":[500,200]}"#])
    #expect(none == [])
}

@Test func whatTheOwnerTypesGoesInMaskedBinaryFrames() {
    var talk = opened()
    #expect(talk.type([0x1b, 0x5b, 0x5a]) == [.send(Data([0x82, 0x83, 0x37, 0xfa, 0x21, 0x3d, 0x2c, 0xa1, 0x7b]))])
}

// One message carries at most 64 KiB, so longer text goes in pieces, in order.
@Test func typingOver64KiBGoesInPiecesOfAtMost64KiB() {
    var talk = opened()
    let text = [UInt8](repeating: 0x61, count: 65536) + [0x62]
    let frames = talk.type(text).map { step -> [UInt8] in
        guard case let .send(frame) = step else { return [] }
        return [UInt8](frame)
    }
    #expect(frames.map(\.count) == [14 + 65536, 6 + 1])
    let heads: [[UInt8]] = [
        [0x82, 0xff, 0, 0, 0, 0, 0, 1, 0, 0],
        [0x82, 0x81, 0x37, 0xfa, 0x21, 0x3d, 0x55],
    ]
    #expect(frames.map { Array($0.prefix(10)) } == heads)
}

@Test func typingIntoATerminalThatIsNotOpenSendsNothing() {
    var upgrading = conversation()
    var ended = opened()
    _ = ended.connectionEnded()
    #expect(upgrading.type([0x61]) == [])
    #expect(ended.type([0x61]) == [])
}

// Leaving sends a close at once, so the Mac's window returns to full width now rather than 35 s later.
@Test func leavingAnOpenTerminalClosesItWith1000() {
    var talk = opened()
    #expect(talk.leave() == [.send(Data([0x88, 0x82, 0x37, 0xfa, 0x21, 0x3d, 0x34, 0x12]))])
    #expect(talk.state == .ended)
    #expect(talk.received(Data([0x82, 0x01, 0x61])) + talk.connectionEnded() == [])
    var upgrading = conversation()
    #expect(upgrading.leave() == [])
    #expect(upgrading.state == .ended)
    #expect(TerminalEnd.leftForeground.words == "The terminal closed when the app left the foreground.")
}
