// ABOUTME: Compares the four voice requests with their wire fixtures and checks the switch's reply.
import Foundation
import Testing
@testable import PhonePairing

/// The notification fixtures' test certificate, whose private key was discarded.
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

private func certificate() throws -> PhoneCertificate {
    let der = try #require(Data(base64Encoded: certificateDER, options: .ignoreUnknownCharacters))
    return try .restore(der: Array(der))
}

@Test private func voiceRequestsMatchTheirFixtures() throws {
    let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
    let body = Data(#"{"question":"0123456789abcdef0123456789abcdef","answer":[[2],[1,3]]}"#.utf8)
    let requests = [
        "register": PanelRequest.registerVoice(try certificate()).bytes(to: mac, port: 49152),
        "remove": PanelRequest.removeVoice.bytes(to: mac, port: 49152),
        "waiting": VoiceRequest.waiting.bytes(to: mac, port: 49152),
        "answer": VoiceRequest.answer(body).bytes(to: mac, port: 49152),
    ]
    let folder = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/voice-requests")
    for (name, bytes) in requests {
        let written = try Data(contentsOf: folder.appendingPathComponent("\(name).http"))
        #expect(bytes == written, "\(name)")
    }
}

@Test private func voiceRegistrationMustStandAsAsked() throws {
    func reply(_ status: Int, _ body: String) -> HTTPReply {
        HTTPReply(status: status, headers: ["content-type": "application/json"], body: Data(body.utf8))
    }
    let register = PanelRequest.registerVoice(try certificate())
    let remove = PanelRequest.removeVoice
    #expect(register.read(reply(200, #"{"on":true}"#)) == .answered(PanelDone()))
    #expect(remove.read(reply(200, #"{"on":false}"#)) == .answered(PanelDone()))
    #expect(register.read(reply(200, #"{"on":false}"#)) == .unexpected(.unexpectedFields(["on"])))
    #expect(remove.read(reply(200, #"{"on":true}"#)) == .unexpected(.unexpectedFields(["on"])))
    #expect(register.read(reply(200, #"{"on":1}"#)) == .unexpected(.unexpectedFields(["on"])))
    #expect(remove.read(reply(200, #"{"on":false,"ok":true}"#)) == .unexpected(.unexpectedFields(["ok", "on"])))
    let used = reply(409, #"{"error":"certificate already used","code":"certificate_used"}"#)
    #expect(register.read(used) == .refused(.declined("certificate already used")))
}
