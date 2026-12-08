// ABOUTME: Exercises the pairing requests and replies as bytes, without opening connections.
import Foundation
import Testing
@testable import PhonePairing

private let pending = "AAECAwQFBgcICQoLDA0ODw"

private func pairingLink() throws -> PairingLink {
    try PairingLink.parse(goodLink).get()
}

private let tailnet = MacCandidate.tailnet(DottedIPv4(dotted: "100.64.0.1")!)
private let local = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
private let hostname = MacCandidate.hostname(LocalHostname("example.local")!)

private func reply(_ status: String, _ body: String, contentType: String = "application/json") -> Data {
    Data("HTTP/1.1 \(status)\r\nContent-Type: \(contentType)\r\nContent-Length: \(body.utf8.count)\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n\(body)".utf8)
}

@Test func postCarriesTheScannedCodeAndTheUTF8BodyLength() throws {
    let certificate = PhoneCertificate(pem: "-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n", der: [])
    let secret = try #require(PollSecret(bytes: Data(0..<16)))
    let label = try PairingLabel(" \u{200B}\tCafé\u{E000} \u{3000}")
    let request = try PairingExchange.post(try pairingLink(), secret: secret, certificate: certificate, label: label)
    let head = "POST /pair HTTP/1.1\r\nHost: 100.64.0.1:47802\r\nContent-Type: application/json\r\nContent-Length: 161\r\nConnection: close\r\n\r\n"
    let body = #"{"certificate":"-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n","code":"8PHy8_T19vf4-fr7_P3-_w","label":"Café","secret":"AAECAwQFBgcICQoLDA0ODw"}"#
    #expect(request.bytes(to: tailnet) == Data((head + body).utf8))
    // The same request sent to the other address names that one as its host.
    #expect(request.bytes(to: local) == Data((head.replacingOccurrences(of: "100.64.0.1", with: "192.0.2.40") + body).utf8))
    #expect(request.bytes(to: hostname) == Data((head.replacingOccurrences(of: "100.64.0.1", with: "example.local") + body).utf8))
}

@Test func secretIsUnpaddedBase64urlOfSixteenBytes() throws {
    #expect(PollSecret(bytes: Data(0xf0...0xff))?.text == "8PHy8_T19vf4-fr7_P3-_w")
    #expect(PollSecret(bytes: Data(repeating: 0, count: 15)) == nil)
    let generated = PollSecret.generate().text
    #expect(generated.utf8.count == 22)
    #expect(PairingLink.base64url(generated[...])?.count == 16)
}

@Test func labelCountsUnicodeScalarsAfterFilteringAndTrimming() throws {
    let eightyScalars = String(repeating: "e\u{301}", count: 40)
    #expect(try PairingLabel("\u{202F}\u{200D}\(eightyScalars)\u{00A0}").text.utf8.elementsEqual(eightyScalars.utf8))
    #expect(throws: PairingLabelError.invalidLength(81)) { try PairingLabel(eightyScalars + "a") }
    #expect(throws: PairingLabelError.invalidLength(0)) { try PairingLabel(" \u{0000}\u{0378}\u{FEFF}") }
}

@Test func pollUsesPendingPathAndSecretHeader() throws {
    let id = try #require(PendingPairingID(pending))
    let secret = try #require(PollSecret(bytes: Data(0xf0...0xff)))
    let request = PairingExchange.poll(try pairingLink(), to: local, pending: id, secret: secret)
    #expect(request == Data("GET /pair/AAECAwQFBgcICQoLDA0ODw HTTP/1.1\r\nHost: 192.0.2.40:47802\r\nX-Pair-Poll: 8PHy8_T19vf4-fr7_P3-_w\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".utf8))
    #expect(PairingExchange.panelProbe(try pairingLink().panelEndpoint, to: tailnet) == Data(
        "GET /settings HTTP/1.1\r\nHost: 100.64.0.1:47801\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".utf8))
    #expect(PairingExchange.panelProbe(try pairingLink().panelEndpoint, to: local) == Data(
        "GET /settings HTTP/1.1\r\nHost: 192.0.2.40:47801\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".utf8))
}

@Test func replyYieldsStatusHeadersAndExactBodyBytes() throws {
    let answer = try HTTPReply.parse(reply("403 Forbidden", #"{"error":"Café"}"#))
    #expect(answer.status == 403)
    #expect(answer.headers == ["content-type": "application/json", "content-length": "17",
                                "cache-control": "no-store", "connection": "close"])
    #expect(answer.body == Data(#"{"error":"Café"}"#.utf8))
}

@Test(arguments: [
    ("HTTP/1.1 200 OK\n\n", HTTPReplyError.missingHeadEnd),
    ("HTTP/1.0 200 OK\r\nConnection: close\r\nContent-Length: 0\r\n\r\n", .invalidStatusLine("HTTP/1.0 200 OK")),
    ("HTTP/1.1 100 Continue\r\nConnection: close\r\nContent-Length: 0\r\n\r\n", .invalidStatusLine("HTTP/1.1 100 Continue")),
    ("HTTP/1.1 600 Outside Range\r\nConnection: close\r\nContent-Length: 0\r\n\r\n", .invalidStatusLine("HTTP/1.1 600 Outside Range")),
    ("HTTP/1.1 200 OK\r\n Content-Length: 0\r\nConnection: close\r\n\r\n", .invalidHeader(" Content-Length: 0")),
    ("HTTP/1.1 200 OK\r\nContent-Length: 0\r\ncontent-length: 0\r\nConnection: close\r\n\r\n",
     .duplicateHeader("content-length")),
    ("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
     .unsupportedTransferEncoding("chunked")),
    ("HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n", .invalidConnection(nil)),
    ("HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: keep-alive\r\n\r\n", .invalidConnection("keep-alive")),
    ("HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n", .invalidContentLength(nil)),
    ("HTTP/1.1 200 OK\r\nContent-Length: +1\r\nConnection: close\r\n\r\na", .invalidContentLength("+1")),
    ("HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\na", .bodyLength(expected: 2, actual: 1)),
    ("HTTP/1.1 200 OK\r\nContent-Length: 1\r\nConnection: close\r\n\r\nab", .bodyLength(expected: 1, actual: 2)),
])
func malformedReplyHasItsOwnError(wire: String, error: HTTPReplyError) {
    #expect(throws: error) { try HTTPReply.parse(Data(wire.utf8)) }
}

@Test func nonASCIIHeaderByteIsReportedAtItsWireOffset() {
    let wire = Data("HTTP/1.1 200 OK\r\n".utf8) + Data([0xff])
        + Data(": value\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".utf8)
    #expect(throws: HTTPReplyError.invalidHeadByte(offset: 17, byte: 0xff)) { try HTTPReply.parse(wire) }
}

@Test func offerKeepsLeadingZerosAndRejectsAnInvalidIDOrNumber() throws {
    let id = try #require(PendingPairingID(pending))
    let received = try HTTPReply.parse(reply("200 OK", #"{"pending":"AAECAwQFBgcICQoLDA0ODw","number":"000007"}"#))
    #expect(PairingExchange.offer(received) == .offer(PairOffer(pending: id, number: "000007")))
    let badID = try HTTPReply.parse(reply("200 OK", #"{"pending":"AAECAwQFBgcICQoLDA0OD+","number":"000007"}"#))
    #expect(PairingExchange.offer(badID) == .unexpected(.invalidPending("AAECAwQFBgcICQoLDA0OD+")))
    let badNumber = try HTTPReply.parse(reply("200 OK", #"{"pending":"AAECAwQFBgcICQoLDA0ODw","number":"00000７"}"#))
    #expect(PairingExchange.offer(badNumber) == .unexpected(.invalidNumber("00000７")))
}

@Test(arguments: [
    ("403 Forbidden", "no pairing window", PairRefusal.noWindow),
    ("403 Forbidden", "wrong code", .wrongCode),
    ("403 Forbidden", "code already used", .codeUsed),
    ("403 Forbidden", "too many failed attempts from this address", .tooManyAttempts),
    ("503 Service Unavailable", "phone access is stopping", .stopping),
    ("415 Unsupported Media Type", "expected application/json", .expectedJSON),
    ("400 Bad Request", "malformed body", .malformedBody),
    ("400 Bad Request", "label must be 1 to 80 printable characters", .invalidLabel),
    ("400 Bad Request", "certificate too large", .certificateTooLarge),
    ("400 Bad Request", "certificate not ASCII", .certificateNotASCII),
    ("400 Bad Request", "expected exactly one certificate", .expectedOneCertificate),
    ("400 Bad Request", "certificate does not load", .certificateDoesNotLoad),
    ("400 Bad Request", "certificate can vouch for others", .certificateCanVouchForOthers),
])
func pairRefusalsMatchTheirWireErrors(status: String, reason: String, refusal: PairRefusal) throws {
    let received = try HTTPReply.parse(reply(status, #"{"error":"\#(reason)"}"#))
    #expect(PairingExchange.offer(received) == .refused(refusal))
}

@Test(arguments: [
    ("503 Service Unavailable", "phone access is not ready", PairingGatewayRefusal.notReady),
    ("503 Service Unavailable", "phone access is suspended", .suspended),
    ("403 Forbidden", "unknown device", .unknownDevice),
    ("403 Forbidden", "a tagged device", .taggedDevice),
    ("403 Forbidden", "an expired device", .expiredDevice),
    ("403 Forbidden", "another account", .anotherAccount),
    ("403 Forbidden", "a shared address", .sharedAddress),
    ("403 Forbidden", "this Mac", .thisMac),
    ("404 Not Found", "not found", .notFound),
    ("400 Bad Request", "malformed content length", .malformedContentLength),
    ("413 Request Entity Too Large", "body too large", .bodyTooLarge),
])
func gatewayRefusalsAreTypedForBothRequests(status: String, reason: String, refusal: PairingGatewayRefusal) throws {
    let received = try HTTPReply.parse(reply(status, #"{"error":"\#(reason)"}"#))
    #expect(PairingExchange.offer(received) == .refused(.gateway(refusal)))
    #expect(PairingExchange.pollState(received) == .refused(.gateway(refusal)))
}

@Test func panelProbeRecognizesTheExactNotPairedRefusal() throws {
    let denied = try HTTPReply.parse(reply("403 Forbidden", #"{"error":"not paired"}"#))
    #expect(PairingExchange.panelProbeOutcome(denied) == .notPaired)
}

@Test(arguments: [
    (503, "Service Unavailable", "phone access is not ready"),
    (503, "Service Unavailable", "phone access is suspended"),
    (503, "Service Unavailable", "phone access changed"),
    (503, "Service Unavailable", "too many requests from this phone"),
    (403, "Forbidden", "unknown device"),
    (403, "Forbidden", "a tagged device"),
    (403, "Forbidden", "an expired device"),
    (403, "Forbidden", "another account"),
    (403, "Forbidden", "a shared address"),
    (403, "Forbidden", "this Mac"),
    (403, "Forbidden", "uninstall stays on the Mac"),
    (404, "Not Found", "not found"),
    (415, "Unsupported Media Type", "expected application/json"),
    (400, "Bad Request", "malformed content length"),
    (413, "Request Entity Too Large", "body too large"),
])
func panelProbeReportsEachAdmissionRefusal(status: Int, phrase: String, reason: String) throws {
    let denied = try HTTPReply.parse(reply("\(status) \(phrase)", #"{"error":"\#(reason)"}"#))
    #expect(PairingExchange.panelProbeOutcome(denied) == .refused(status: status, reason: reason))
}

@Test(arguments: [
    ("200 OK", #"{"settings":{}}"#, "application/json"),
    ("403 Forbidden", #"{"error":"settings unavailable"}"#, "application/json"),
    ("400 Bad Request", #"{"error":"malformed target"}"#, "application/json"),
    ("503 Service Unavailable", #"{"error":"the panel is not running"}"#, "application/json"),
    ("503 Service Unavailable", #"{"error":"the panel stopped answering"}"#, "application/json"),
    ("504 Gateway Timeout", #"{"error":"the panel did not answer"}"#, "application/json"),
    ("503 Service Unavailable", #"{"error":"not paired"}"#, "application/json"),
    ("403 Forbidden", #"{"error":"not paired","detail":"settings"}"#, "application/json"),
    ("403 Forbidden", #"{"error":"not paired"}"#, "text/plain"),
])
func panelProbeAcceptsRepliesFromAdmittedRequests(status: String, body: String, contentType: String) throws {
    let answer = try HTTPReply.parse(reply(status, body, contentType: contentType))
    #expect(PairingExchange.panelProbeOutcome(answer) == .paired)
}

@Test(arguments: [
    ("pending", PairingRequestState.pending), ("allowed", .allowed), ("paired", .paired),
    ("denied", .denied), ("expired", .expired), ("failed", .failed),
])
func pollStatesMatchTheirWireStrings(text: String, state: PairingRequestState) throws {
    let received = try HTTPReply.parse(reply("200 OK", #"{"state":"\#(text)"}"#))
    #expect(PairingExchange.pollState(received) == .state(state))
}

@Test func pollRefusalsAndUnknownAnswersStayDistinct() throws {
    let refusal = try HTTPReply.parse(reply("403 Forbidden", #"{"error":"not this request"}"#))
    #expect(PairingExchange.pollState(refusal) == .refused(.notThisRequest))
    let missing = try HTTPReply.parse(reply("403 Forbidden", #"{"error":"missing X-Pair-Poll"}"#))
    #expect(PairingExchange.pollState(missing) == .refused(.missingPollSecret))
    let unknownState = try HTTPReply.parse(reply("200 OK", #"{"state":"saved"}"#))
    #expect(PairingExchange.pollState(unknownState) == .unexpected(.unknownState("saved")))
    let unknownError = try HTTPReply.parse(reply("403 Forbidden", #"{"error":"not today"}"#))
    #expect(PairingExchange.offer(unknownError) == .unexpected(.unknownRefusal(status: 403, error: "not today")))
    let wrongStatus = try HTTPReply.parse(reply("500 Internal Server Error", #"{"error":"wrong code"}"#))
    #expect(PairingExchange.offer(wrongStatus) == .unexpected(.unknownRefusal(status: 500, error: "wrong code")))
    let gatewayWrongStatus = try HTTPReply.parse(reply("403 Forbidden", #"{"error":"not found"}"#))
    #expect(PairingExchange.offer(gatewayWrongStatus) == .unexpected(.unknownRefusal(status: 403, error: "not found")))
    #expect(PairingExchange.pollState(gatewayWrongStatus) == .unexpected(.unknownRefusal(status: 403, error: "not found")))
    let extra = try HTTPReply.parse(reply("200 OK", #"{"state":"paired","extra":"value"}"#))
    #expect(PairingExchange.pollState(extra) == .unexpected(.unexpectedFields(["extra", "state"])))
}
