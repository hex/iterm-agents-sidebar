// ABOUTME: The Mac admits the app's GET /shot for the exact session and shot the camera followed.
// ABOUTME: Its reply supplies verbatim text and the cut flag, or the panel's reason for refusing the read.
import Foundation
import Testing
@testable import PhonePairing

private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Fixtures/shots")
private let session = PanelSessionID("w0 t0+p0&x=1%2F:S")!
private let photo = ShotName("abcdefghijklmnopqrst.jpg")!
private let request = PanelRequest.shotReply(session, photo)

@Test func theMacReadsTheShotQueryOnItsOwnRoute() throws {
    let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
    let program = """
    import json, sys, types
    import http_wire, phone, phone_ports
    head, body = sys.stdin.buffer.read().split(b"\\r\\n\\r\\n", 1)
    head += b"\\r\\n\\r\\n"
    method, target, length = http_wire.parse_request(head, phone_ports.photo_ceiling)
    admitted = phone.admit_request(phone.Port.PANEL, head, phone.Peer(types.SimpleNamespace()))
    assert length == len(body) == 0
    session, photo = phone_ports.shot_query(target)
    print(json.dumps(dict(method=method, route=admitted.kind.value, session=session, photo=photo)))
    """
    #expect(request.path == "/shot?session=w0%20t0%2Bp0%26x%3D1%252F%3AS&photo=abcdefghijklmnopqrst.jpg")
    #expect(request.contentType == nil)
    #expect(request.replyLimit == .seconds(12))
    #expect(try MacSide.runPython(program, stdin: request.bytes(to: mac, port: 49152)) == [
        "method": "GET", "route": "shot", "session": session.text, "photo": photo.text,
    ])
}

private func reply(_ status: Int, _ body: Data) throws -> HTTPReply {
    let head = "HTTP/1.1 \(status) X\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\n"
        + "Connection: close\r\n\r\n"
    return try HTTPReply.parse(Data(head.utf8) + body)
}

private func read(_ status: Int, _ body: Data) throws -> PanelResult<ShotReply> {
    request.read(try reply(status, body))
}

@Test func onlyTheUploadFollowsTheNameInARetainedReply() throws {
    let response = try reply(504, Data(contentsOf: fixtures.appendingPathComponent("retained.json")))
    let upload: PanelRequest<ShotName> = .shot(session, PanelPhoto(jpeg: Data([0xFF, 0xD8])))
    #expect(upload.read(response) == .retained(photo, .noAnswer("The Mac's panel did not answer in time.")))
    #expect(request.read(response) == .noAnswer("The Mac's panel did not answer in time."))
}

@Test func theShotReplyKeepsTheMacsTextAndCutFlag() throws {
    #expect(try read(200, Data(contentsOf: fixtures.appendingPathComponent("reply.json")))
        == .answered(ShotReply(text: "Look here:\n**left**", cut: false,
                               marks: [.label(CGPoint(x: 0.25, y: 0.5), text: "Left")])))
    #expect(try read(200, Data(contentsOf: fixtures.appendingPathComponent("reply-cut.json")))
        == .answered(ShotReply(text: "First part", cut: true, marks: [])))
    #expect(try read(200, Data(#"{"text":"","cut":false,"marks":[null,1,"unknown"]}"#.utf8))
        == .answered(ShotReply(text: "", cut: false, marks: [])))
}

@Test func aShotReplyNeedsAStringABooleanAndAnArray() throws {
    for body in [#"{"text":1,"cut":false,"marks":[]}"#, #"{"text":"","cut":1,"marks":[]}"#,
                 #"{"text":"","cut":true,"marks":{}}"#] {
        #expect(try read(200, Data(body.utf8)) == .unexpected(.unexpectedFields(["cut", "marks", "text"])))
    }
    #expect(try read(200, Data(#"{"text":"","cut":false}"#.utf8)) == .unexpected(.unexpectedFields(["cut", "text"])))
}

@Test func eachShotReadRefusalKeepsItsMeaning() throws {
    #expect(try read(404, Data(contentsOf: fixtures.appendingPathComponent("no-such-shot.json")))
        == .refused(.declined("no such shot")))
    #expect(try read(404, Data(contentsOf: fixtures.appendingPathComponent("no-answer-yet.json")))
        == .refused(.declined("the shot has no answer yet")))
    let cases: [(Int, String, PanelResult<ShotReply>)] = [
        (400, "malformed query", .refused(.invalid("malformed query"))),
        (404, "no such session", .refused(.declined("no such session"))),
        (422, "the answer is too long to read", .refused(.declined("the answer is too long to read"))),
        (503, "phone access is suspended", .refused(.suspended)),
        (503, "too many requests from this phone", .refused(.tooManyRequests)),
        (503, "phone access changed", .refused(.accessChanged)),
        (503, "the panel is not running", .notSent("The Mac's panel is not running.")),
        (503, "the panel stopped answering", .noAnswer("The Mac's panel stopped answering before it replied.")),
        (504, "the panel did not answer", .noAnswer("The Mac's panel did not answer in time.")),
    ]
    for (status, reason, result) in cases {
        #expect(try read(status, JSONSerialization.data(withJSONObject: ["error": reason])) == result)
    }
}
