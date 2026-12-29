// ABOUTME: The photo request as the Mac's gateway reads it (its route, its length, its session, its JPEG), and every
// ABOUTME: refusal the gateway and the daemon give a photo, read as the refusal it is rather than a reply the app cannot read.
import Foundation
import Testing
@testable import PhonePairing

private let photos = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("Fixtures/photos")

/// The request's bytes as the gateway admits and reads them: its route kind, whether its declared length is its body's,
/// the session its query names, and check_jpeg's reading of its body.
private func macReading(_ raw: Data) throws -> [String: String] {
    let program = """
    import json, sys, types
    import http_wire, phone, phone_photo, phone_ports
    raw = sys.stdin.buffer.read()
    end = raw.index(b"\\r\\n\\r\\n") + 4
    head, body = raw[:end], raw[end:]
    method, target, length = http_wire.parse_request(head, phone_ports.photo_ceiling)
    admitted = phone.admit_request(phone.Port.PANEL, head, phone.Peer(types.SimpleNamespace()))
    print(json.dumps({"kind": admitted.kind.value if hasattr(admitted, "kind") else repr(admitted),
                      "length": "the body's" if length == len(body) else repr(length),
                      "session": repr(phone_ports.photo_session(target).session),
                      "check": phone_photo.check_jpeg(body) or "ok"}))
    """
    return try MacSide.runPython(program, stdin: raw)
}

@Test(arguments: ["w0t0p0:2B6E1C9A-5F4D-4C1B-9E2A-7D3F8A6B1C40", "w0 t0+p0&x=1%2F:S", "a=b;c,d?e#f"])
func theGatewayReadsThePhotoForTheSessionItNames(_ id: String) throws {
    let jpeg = try Data(contentsOf: photos.appendingPathComponent("baseline.jpg"))
    let request = PanelRequest.photo(PanelSessionID(id)!, PanelPhoto(jpeg: jpeg))
    let raw = request.bytes(to: .local(DottedIPv4(dotted: "192.0.2.40")!), port: 49152)
    let head = String(decoding: raw.prefix(raw.count - jpeg.count), as: UTF8.self)
    #expect(head.contains("\r\nContent-Type: image/jpeg\r\nContent-Length: \(jpeg.count)\r\n"))
    #expect(raw.suffix(jpeg.count) == jpeg)
    #expect(try macReading(raw) == ["kind": "photo", "length": "the body's", "session": "'\(id)'", "check": "ok"])
    #expect(request.replyLimit == .seconds(100))
}

/// How each refusal of a photo reads: the gateway's, read from its photo handlers, and the daemon's it relays.
private let photoRefusals: [String: PanelResult<PhotoSendAnswer>] = [
    "400 no photo": .refused(.invalid("no photo")),
    "400 malformed session": .refused(.invalid("malformed session")),
    "404 no such session": .refused(.declined("no such session")),
    "409 this phone is already sending a photo": .refused(.declined("this phone is already sending a photo")),
    "500 the Mac's photo folder is not safe to write": .refused(.failed("the Mac's photo folder is not safe to write")),
    "500 the photo could not be written": .refused(.failed("the photo could not be written")),
    "503 phone access changed": .refused(.accessChanged),
    "503 too many requests from this phone": .refused(.tooManyRequests),
    "503 the panel is not running": .notSent("The Mac's panel is not running."),
    "503 the panel stopped answering": .noAnswer("The Mac's panel stopped answering before it replied."),
    "504 the panel did not answer": .noAnswer("The Mac's panel did not answer in time."),
    "507 the Mac's photo folder is full": .refused(.declined("the Mac's photo folder is full")),
    "507 the Mac's disk is full": .refused(.declined("the Mac's disk is full")),
]

/// A reply of `status` with `{"error": reason}`, as the photo request reads it.
private func read(_ status: Int, _ reason: String) throws -> PanelResult<PhotoSendAnswer> {
    let body = try JSONSerialization.data(withJSONObject: ["error": reason])
    let head = "HTTP/1.1 \(status) X\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\n"
        + "Connection: close\r\n\r\n"
    let photo = PanelRequest.photo(PanelSessionID("s")!, PanelPhoto(jpeg: Data([0xFF, 0xD8])))
    return photo.read(try HTTPReply.parse(Data(head.utf8) + body))
}

@Test func eachRefusalOfThePhotoHandlersReadsAsItsOwn() throws {
    let program = """
    import inspect, json, re
    import phone_ports
    found = set()
    for handler in (phone_ports.PhonePorts._photo_request, phone_ports.PhonePorts._photo,
                    phone_ports.PhonePorts._keep_and_type, phone_ports.PhonePorts._unanswered,
                    phone_ports.PhonePorts._typed_answer):
        found |= set(re.findall(r'_(?:error|words)\\((\\d+), "([^"]+)"(?:, shot)?\\)', inspect.getsource(handler)))
    print(json.dumps({f"{status} {reason}": "" for status, reason in found}))
    """
    let found = try MacSide.runPython(program)
    #expect(Set(found.keys) == Set(photoRefusals.keys))
    for (key, reading) in photoRefusals {
        let (status, reason) = (Int(key.prefix(3))!, String(key.dropFirst(4)))
        #expect(try read(status, reason) == reading, "\(key)")
    }
}

@Test func theRefusalsTheGatewayAndTheDaemonWordAsTheyGoAreDeclined() throws {
    #expect(try read(415, "expected image/jpeg") == .refused(.declined("expected image/jpeg")))
    #expect(try read(413, "body too large") == .refused(.bodyTooLarge))
    #expect(try read(422, "the photo carries metadata (APP1)") == .refused(.declined("the photo carries metadata (APP1)")))
    #expect(try read(404, "the session has gone") == .refused(.declined("the session has gone")))
    #expect(try read(409, "a photo reaches only a Claude Code session")
        == .refused(.declined("a photo reaches only a Claude Code session")))
    #expect(try read(500, "the photo folder's path cannot be typed")
        == .refused(.failed("the photo folder's path cannot be typed")))
}

@Test func aTypedPhotoDoesNotConfirmASend() throws {
    let body = Data(#"{"ok": true}"#.utf8)
    let head = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\n"
        + "Connection: close\r\n\r\n"
    let photo = PanelRequest.photo(PanelSessionID("s")!, PanelPhoto(jpeg: Data([0xFF, 0xD8])))
    #expect(photo.read(try HTTPReply.parse(Data(head.utf8) + body)) == .unexpected(.unexpectedFields(["ok"])))
}

@Test func thePhotoMessageFitsTheFieldAndTheMac() {
    #expect(PhotoWords("") != nil)
    #expect(PhotoWords(String(repeating: "🎵", count: 500)) != nil)
    #expect(PhotoWords(String(repeating: "x", count: 501)) == nil)
    #expect(PhotoWords(String(repeating: "🇨🇦", count: 251)) == nil)
    #expect(PhotoWords("/run") == nil)
    for code in Array(0...31) + Array(127...159) {
        #expect(PhotoWords("a" + String(UnicodeScalar(code)!)) == nil)
    }
}

@Test func thePhotoRequestsAndToastsMatchTheGateway() throws {
    let fixtures = photos.deletingLastPathComponent()
    let jpeg = try Data(contentsOf: photos.appendingPathComponent("baseline.jpg"))
    let reason = "the prompt holds text typed at the Mac"
    let examples: [(String, String, PhotoSendAnswer, String)] = [
        ("send", "a + 🎵", .now, "Photo sent"),
        ("send-alone", "", .turnEnd, "Photo held; it sends when Claude's turn ends"),
        ("send-held", "hold", .notSent(reason), "Photo typed, not sent: \(reason)"),
    ]
    for (name, text, answer, toast) in examples {
        let request = PanelRequest.photo(PanelSessionID("w0t0p0:SESSION")!, PanelPhoto(jpeg: jpeg), words: PhotoWords(text)!)
        let raw = request.bytes(to: .local(DottedIPv4(dotted: "192.0.2.40")!), port: 49152)
        let expected = try Data(contentsOf: fixtures.appendingPathComponent("panel-requests/photo/\(name).http"))
        #expect(raw == expected)
        let bytes = try Data(contentsOf: fixtures.appendingPathComponent("panel-answers/photo/\(name).http"))
        #expect(request.read(try HTTPReply.parse(bytes)) == .answered(answer))
        #expect(answer.toast == toast)
    }
}

@Test func anInconsistentPhotoAnswerCannotConfirmASend() throws {
    let request = PanelRequest.photo(PanelSessionID("s")!, PanelPhoto(jpeg: Data()))
    for fields: [String: Any] in [["sent": "now", "reason": "x"], ["sent": "no"], ["sent": "no", "reason": 1],
                                 ["sent": "later"], ["sent": "turn end", "extra": true]] {
        let body = try JSONSerialization.data(withJSONObject: fields.merging(["ok": true]) { _, new in new })
        let head = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\nConnection: close\r\n\r\n"
        let reply = try HTTPReply.parse(Data(head.utf8) + body)
        guard case .unexpected = request.read(reply) else { Issue.record("Accepted an invalid photo answer"); continue }
    }
}
