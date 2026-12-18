// ABOUTME: The Mac reads a camera shot and the Send key's lone Enter from their actual HTTP requests.
// ABOUTME: The camera gets the shot's name with a typed path and with every refusal that keeps the file.
import Foundation
import Testing
@testable import PhonePairing

private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Fixtures")
private let shot = "abcdefghijklmnopqrst.jpg"
private let session = PanelSessionID("w0 t0+p0&x=1%2F:S")!
private let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)

private func macReading(_ raw: Data) throws -> [String: String] {
    let program = """
    import json, sys, types
    import http_wire, phone, phone_photo, phone_ports
    head, body = sys.stdin.buffer.read().split(b"\\r\\n\\r\\n", 1)
    head += b"\\r\\n\\r\\n"
    method, target, length = http_wire.parse_request(head, phone_ports.photo_ceiling)
    admitted = phone.admit_request(phone.Port.PANEL, head, phone.Peer(types.SimpleNamespace()))
    assert length == len(body)
    result = {"method": method, "route": admitted.kind.value, "path": target.split("?")[0]}
    if admitted.kind == phone.RouteKind.PHOTO:
        upload = phone_ports.photo_session(target)
        result.update(session=upload.session, folder=upload.parts[-1], check=phone_photo.check_jpeg(body) or "ok")
    else:
        result.update(json.loads(body))
    print(json.dumps(result))
    """
    return try MacSide.runPython(program, stdin: raw)
}

@Test func theMacAdmitsTheShotAsAPhotoForTheShotFolder() throws {
    let jpeg = try Data(contentsOf: fixtures.appendingPathComponent("photos/baseline.jpg"))
    let request = PanelRequest.shot(session, PanelPhoto(jpeg: jpeg))
    let raw = request.bytes(to: mac, port: 49152)
    #expect(request.path == "/photo?session=w0%20t0%2Bp0%26x%3D1%252F%3AS&kind=shot")
    #expect(request.replyLimit == .seconds(100))
    #expect(raw.suffix(jpeg.count) == jpeg)
    #expect(try macReading(raw) == ["method": "POST", "route": "photo", "path": "/photo",
                                    "session": session.text, "folder": "phone-shots", "check": "ok"])
}

@Test func theMacReadsTheSendKeyAsAPromptWithOnlyEnter() throws {
    let request = PanelRequest.prompt(session, text: PanelPrompt("\n")!)
    #expect(try macReading(request.bytes(to: mac, port: 49152)) == [
        "method": "POST", "route": "action", "path": "/action", "verb": "prompt",
        "session_id": session.text, "text": "\n",
    ])
}

private func read(_ status: Int, _ fields: [String: Any]) throws -> PanelResult<ShotName> {
    let body = try JSONSerialization.data(withJSONObject: fields)
    let head = "HTTP/1.1 \(status) X\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\n"
        + "Connection: close\r\n\r\n"
    let request = PanelRequest.shot(session, PanelPhoto(jpeg: Data([0xFF, 0xD8])))
    return request.read(try HTTPReply.parse(Data(head.utf8) + body))
}

@Test func aTypedShotAlwaysHasItsMacName() throws {
    let name = try #require(ShotName(shot))
    #expect(name.text == shot)
    #expect(try read(200, ["ok": true, "photo": shot]) == .answered(name))
    #expect(try read(200, ["ok": true]) == .unexpected(.unexpectedFields(["ok"])))
    #expect(try read(200, ["photo": shot]) == .unexpected(.unexpectedFields(["photo"])))
    #expect(try read(200, ["photo": shot, "ok": 1]) == .unexpected(.unexpectedFields(["ok", "photo"])))
}

@Test func everyRefusalThatKeepsAShotKeepsItsNameWithItsMeaning() throws {
    let name = try #require(ShotName(shot))
    let file = try Data(contentsOf: fixtures.appendingPathComponent("shots/retained.json"))
    let fields = try #require(try JSONSerialization.jsonObject(with: file) as? [String: String])
    if case .answered = try read(504, fields) {
        Issue.record("A retained refusal must never count as a successful upload")
    }
    #expect(try read(504, fields) == .retained(name, .noAnswer("The Mac's panel did not answer in time.")))
    #expect(try read(503, ["error": "the panel stopped answering", "photo": shot])
        == .retained(name, .noAnswer("The Mac's panel stopped answering before it replied.")))
    #expect(try read(503, ["error": "phone access changed", "photo": shot])
        == .retained(name, .refused(.accessChanged)))
}

@Test func anInvalidNameNeverBecomesAnUnnamedReply() throws {
    let bad = ["", "A" + shot.dropFirst(), "../" + shot, shot + "\n", String(shot.dropFirst()),
               "a" + shot, String(shot.prefix(20)) + "-jpg", String(shot.prefix(20)) + ".JPG"]
    for text in bad { #expect(ShotName(text) == nil) }
    for value in (bad as [Any]) + [NSNull(), 1, true] {
        #expect(try read(200, ["ok": true, "photo": value]) == .unexpected(.unexpectedFields(["ok", "photo"])))
        for (status, reason) in [(503, "the panel stopped answering"), (504, "the panel did not answer")] {
            #expect(try read(status, ["error": reason, "photo": value])
                == .unexpected(.unexpectedFields(["error", "photo"])))
        }
    }
}

@Test func unnamedShotRefusalsReadAsThePhotoRefusals() throws {
    let cases: [(Int, String, PanelResult<ShotName>)] = [
        (400, "no photo", .refused(.invalid("no photo"))),
        (400, "malformed session", .refused(.invalid("malformed session"))),
        (404, "no such session", .refused(.declined("no such session"))),
        (404, "the session has gone", .refused(.declined("the session has gone"))),
        (409, "a photo reaches only a Claude Code session", .refused(.declined("a photo reaches only a Claude Code session"))),
        (409, "this phone is already sending a photo", .refused(.declined("this phone is already sending a photo"))),
        (413, "body too large", .refused(.bodyTooLarge)),
        (415, "expected image/jpeg", .refused(.declined("expected image/jpeg"))),
        (422, "the photo carries metadata (APP1)", .refused(.declined("the photo carries metadata (APP1)"))),
        (500, "the Mac's photo folder is not safe to write", .refused(.failed("the Mac's photo folder is not safe to write"))),
        (500, "the photo could not be written", .refused(.failed("the photo could not be written"))),
        (500, "the photo folder's path cannot be typed", .refused(.failed("the photo folder's path cannot be typed"))),
        (503, "phone access changed", .refused(.accessChanged)),
        (503, "too many requests from this phone", .refused(.tooManyRequests)),
        (503, "the panel is not running", .notSent("The Mac's panel is not running.")),
        (503, "the panel stopped answering", .noAnswer("The Mac's panel stopped answering before it replied.")),
        (504, "the panel did not answer", .noAnswer("The Mac's panel did not answer in time.")),
        (507, "the Mac's photo folder is full", .refused(.declined("the Mac's photo folder is full"))),
        (507, "the Mac's disk is full", .refused(.declined("the Mac's disk is full"))),
    ]
    for (status, reason, result) in cases {
        #expect(try read(status, ["error": reason]) == result)
    }
}
