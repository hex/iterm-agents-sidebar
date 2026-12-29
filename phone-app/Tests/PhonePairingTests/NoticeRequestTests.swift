// ABOUTME: Compares the requests a notification sends with their fixtures, which are written from the spec's formats, and
// ABOUTME: checks how the gateway's answers to a registration read. The panel's page sends none of these.
import CryptoKit
import Foundation
import PhoneNotice
import Testing
@testable import PhonePairing

/// The fixtures' certificate: P-256, made with openssl as the app's own is, its key thrown away.
private let certificateDER = """
    MIIBaDCCAQ2gAwIBAgIUYpS4LObkNWkr0Km7dG4UZppumcswCgYIKoZIzj0EAwIw
    HzEdMBsGA1UEAwwUYWdlbnRzLXNpZGViYXIgcGhvbmUwIBcNMjYxMjIzMjMwNzI3
    WhgPMjEyNjExMjkyMzA3MjdaMB8xHTAbBgNVBAMMFGFnZW50cy1zaWRlYmFyIHBo
    b25lMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEdscO3nSQ/WkutP7NeQhmNXFt
    Ztxw6/2fdad5m8rPxyANdvaTXIs7X8s+aOPJ/cEiucKIu3GfBPk/zl4k7W2eKaMl
    MCMwDAYDVR0TAQH/BAIwADATBgNVHSUEDDAKBggrBgEFBQcDAjAKBggqhkjOPQQD
    AgNJADBGAiEA/2tz4d95bt2lA5gSDty8F9H2hzoQi8BqVwGX/SEXJUMCIQC+ruon
    2ix4ed7GJ027OZcXjTvhAxTOMA5yuQMLwDYK3Q==
    """

/// The fixtures' sealing key in X9.63 form, its private half thrown away.
private let sealTo = "BGpOHJxqv3ogjl4zddNg1ZBTxkzzQjFEIa2LMQ3JkmP2DPCqtBoGT0R7SNBAlUtgiDisqiuQee1ti8BAE6ojDNI="

private func registration() throws -> NoticeRegistration {
    let der = try #require(Data(base64Encoded: certificateDER, options: .ignoreUnknownCharacters))
    let point = try #require(Data(base64Encoded: sealTo))
    return NoticeRegistration(deviceToken: Data(0..<32), environment: .sandbox, topic: "org.example.agentssidebar",
                              certificate: try .restore(der: Array(der)),
                              sealTo: try P256.KeyAgreement.PublicKey(x963Representation: point))
}

@Test func theRequestsOfANotificationAreTheirFixtures() throws {
    let notice = NoticeID("0123456789abcdef0123456789abcdef")!
    let requests: [String: PanelRequest<PanelDone>] = [
        "notices-register": .registerNotices(try registration()),
        "notices-remove": .removeNotices,
        "notice-answer-yes": .answerNotice(notice, .yes),
        "notice-answer-option": .answerNotice(notice, .option(NoticeOption(3)!)),
    ]
    let folder = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/notice-requests")
    let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
    for (name, request) in requests {
        let written = String(decoding: try Data(contentsOf: folder.appendingPathComponent("\(name).http")), as: UTF8.self)
        #expect(String(decoding: request.bytes(to: mac, port: 49152), as: UTF8.self) == written, "\(name)")
    }
    #expect(try FileManager.default.contentsOfDirectory(atPath: folder.path).sorted()
        == requests.keys.map { "\($0).http" }.sorted())
}

private func reply(_ status: Int, _ json: String) throws -> HTTPReply {
    let head = "HTTP/1.1 \(status) X\r\nContent-Type: application/json\r\nContent-Length: \(json.utf8.count)\r\n"
        + "Connection: close\r\n\r\n"
    return try HTTPReply.parse(Data((head + json).utf8))
}

@Test func aRegistrationIsDoneOnlyWhenTheMacSaysItStandsAsAsked() throws {
    let register = PanelRequest.registerNotices(try registration())
    #expect(register.read(try reply(200, #"{"on": true}"#)) == .answered(PanelDone()))
    #expect(PanelRequest.removeNotices.read(try reply(200, #"{"on": false}"#)) == .answered(PanelDone()))
    #expect(register.read(try reply(200, #"{"on": false}"#)) == .unexpected(.unexpectedFields(["on"])))
    #expect(PanelRequest.removeNotices.read(try reply(200, #"{"on": true}"#)) == .unexpected(.unexpectedFields(["on"])))
    #expect(register.read(try reply(200, #"{"on": 1}"#)) == .unexpected(.unexpectedFields(["on"])))
    #expect(register.read(try reply(200, #"{"on": true, "ok": true}"#)) == .unexpected(.unexpectedFields(["ok", "on"])))
    let words = "This Mac has no push key for this phone's build."
    #expect(register.read(try reply(409, #"{"error": "\#(words)", "code": "no_key"}"#)) == .refused(.declined(words)))
}
