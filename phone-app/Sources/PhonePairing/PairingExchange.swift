// ABOUTME: Encodes the phone's pairing requests and interprets the gateway's answers.
import Foundation

public struct PollSecret: Equatable, Sendable {
    public let text: String

    init?(bytes: Data) {
        guard bytes.count == 16 else { return nil }
        self.init(text: base64urlText(bytes))
    }

    private init(text: String) {
        self.text = text
    }

    public static func generate() -> PollSecret {
        var random = SystemRandomNumberGenerator()
        let bytes = (0..<16).map { _ in UInt8.random(in: .min ... .max, using: &random) }
        return PollSecret(text: base64urlText(Data(bytes)))
    }
}

func base64urlText(_ bytes: Data) -> String {
    bytes.base64EncodedString().replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
}

public enum PairingLabelError: Error, Equatable {
    case invalidLength(Int)
}

public struct PairingLabel: Equatable, Sendable {
    public let text: String

    public init(_ text: String) throws(PairingLabelError) {
        let printable = text.unicodeScalars.filter { scalar in
            switch scalar.properties.generalCategory {
            case .control, .format, .surrogate, .privateUse, .unassigned: false
            default: true
            }
        }
        let label = String(String.UnicodeScalarView(printable)).trimmingCharacters(in: .whitespacesAndNewlines)
        let length = label.unicodeScalars.count
        guard (1...80).contains(length) else { throw .invalidLength(length) }
        self.text = label
    }
}

public struct PendingPairingID: Equatable, Sendable {
    public let text: String

    init?(_ text: String) {
        guard text.utf8.count == 22, text.utf8.allSatisfy(PairingLink.base64urlAlphabet.contains) else { return nil }
        self.text = text
    }
}

public struct PairOffer: Equatable, Sendable {
    public let pending: PendingPairingID
    public let number: String
}

public enum PairingGatewayRefusal: String, Equatable, Sendable {
    case notReady = "phone access is not ready"
    case suspended = "phone access is suspended"
    case unknownDevice = "unknown device"
    case taggedDevice = "a tagged device"
    case expiredDevice = "an expired device"
    case anotherAccount = "another account"
    case sharedAddress = "a shared address"
    case thisMac = "this Mac"
    case notFound = "not found"
    case malformedContentLength = "malformed content length"
    case bodyTooLarge = "body too large"

    fileprivate init?(status: Int, reason: String) {
        guard let refusal = Self(rawValue: reason), refusal.status == status else { return nil }
        self = refusal
    }

    private var status: Int {
        switch self {
        case .notReady, .suspended: 503
        case .unknownDevice, .taggedDevice, .expiredDevice, .anotherAccount, .sharedAddress, .thisMac: 403
        case .notFound: 404
        case .malformedContentLength: 400
        case .bodyTooLarge: 413
        }
    }
}

public enum PairRefusal: Equatable, Sendable {
    case stopping
    case noWindow
    case wrongCode
    case codeUsed
    /// This source address made the window's limit of failed attempts (5, per source), which ends its turn there.
    case tooManyAttempts
    case expectedJSON
    case malformedBody
    case invalidLabel
    case certificateTooLarge
    case certificateNotASCII
    case expectedOneCertificate
    case certificateDoesNotLoad
    case certificateCanVouchForOthers
    case gateway(PairingGatewayRefusal)

    fileprivate init?(status: Int, error: String) {
        switch (status, error) {
        case (503, "phone access is stopping"): self = .stopping
        case (403, "no pairing window"): self = .noWindow
        case (403, "wrong code"): self = .wrongCode
        case (403, "code already used"): self = .codeUsed
        case (403, "too many failed attempts from this address"): self = .tooManyAttempts
        case (415, "expected application/json"): self = .expectedJSON
        case (400, "malformed body"): self = .malformedBody
        case (400, "label must be 1 to 80 printable characters"): self = .invalidLabel
        case (400, "certificate too large"): self = .certificateTooLarge
        case (400, "certificate not ASCII"): self = .certificateNotASCII
        case (400, "expected exactly one certificate"): self = .expectedOneCertificate
        case (400, "certificate does not load"): self = .certificateDoesNotLoad
        case (400, "certificate can vouch for others"): self = .certificateCanVouchForOthers
        default:
            guard let common = PairingGatewayRefusal(status: status, reason: error) else { return nil }
            self = .gateway(common)
        }
    }
}

public enum PollRefusal: Equatable, Sendable {
    case notThisRequest
    case missingPollSecret
    case gateway(PairingGatewayRefusal)

    fileprivate init?(status: Int, error: String) {
        switch (status, error) {
        case (403, "not this request"): self = .notThisRequest
        case (403, "missing X-Pair-Poll"): self = .missingPollSecret
        default:
            guard let common = PairingGatewayRefusal(status: status, reason: error) else { return nil }
            self = .gateway(common)
        }
    }
}

public enum PairingRequestState: String, Equatable, Sendable {
    case pending, allowed, paired, denied, expired, failed
}

public enum PairingAnswerProblem: Error, Equatable {
    case unexpectedContentType(String?)
    case invalidJSONObject(status: Int, bodyLength: Int)
    case unexpectedFields([String])
    case invalidPending(String)
    case invalidNumber(String)
    case unknownState(String)
    case unknownRefusal(status: Int, error: String)
}

public enum PairAnswer: Equatable, Sendable {
    case offer(PairOffer)
    case refused(PairRefusal)
    case unexpected(PairingAnswerProblem)
}

public enum PollAnswer: Equatable, Sendable {
    case state(PairingRequestState)
    case refused(PollRefusal)
    case unexpected(PairingAnswerProblem)
}

public enum PanelProbeOutcome: Equatable, Sendable {
    case paired
    case notPaired
    case refused(status: Int, reason: String)
}

public enum PairingExchange {
    private struct Submission: Encodable {
        let code: String
        let secret: String
        let certificate: String
        let label: String
    }

    /// The pairing request, the same bytes at every candidate but the Host line, so a reply lost on the way is
    /// recovered by sending it again to any of the Mac's candidates.
    public struct PairRequest: Equatable, Sendable {
        let port: UInt16
        let body: Data

        public func bytes(to candidate: MacCandidate) -> Data {
            request("POST /pair", host: candidate.host, port: port, header: "Content-Type: application/json\r\n",
                    body: body)
        }
    }

    public static func post(
        _ link: PairingLink, secret: PollSecret, certificate: PhoneCertificate, label: PairingLabel
    ) throws -> PairRequest {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        let body = try encoder.encode(Submission(
            code: base64urlText(link.code.bytes), secret: secret.text, certificate: certificate.pem, label: label.text))
        return PairRequest(port: link.pairingPort, body: body)
    }

    public static func poll(
        _ link: PairingLink, to candidate: MacCandidate, pending: PendingPairingID, secret: PollSecret
    ) -> Data {
        request("GET /pair/\(pending.text)", host: candidate.host, port: link.pairingPort,
                header: "X-Pair-Poll: \(secret.text)\r\n")
    }

    public static func panelProbe(_ endpoint: PanelEndpoint, to candidate: MacCandidate) -> Data {
        request("GET /settings", host: candidate.host, port: endpoint.port)
    }

    public static func panelProbeOutcome(_ reply: HTTPReply) -> PanelProbeOutcome {
        // The gateway writes admission refusals as one-field JSON objects with fixed status and reason.
        guard reply.status >= 400, let fields = try? jsonFields(reply), let reason = try? onlyError(fields) else {
            return .paired
        }
        switch (reply.status, reason) {
        case (403, "not paired"):
            return .notPaired
        case (403, "uninstall stays on the Mac"),
             (415, "expected application/json"), (503, "phone access changed"),
             (503, "too many requests from this phone"):
            break
        default:
            guard PairingGatewayRefusal(status: reply.status, reason: reason) != nil else { return .paired }
        }
        return .refused(status: reply.status, reason: reason)
    }

    private static func request(
        _ methodAndPath: String, host: String, port: UInt16, header: String = "", body: Data = Data()
    ) -> Data {
        let head = "\(methodAndPath) HTTP/1.1\r\nHost: \(host):\(port)\r\n\(header)"
            + "Content-Length: \(body.count)\r\nConnection: close\r\n\r\n"
        return Data(head.utf8) + body
    }

    public static func offer(_ reply: HTTPReply) -> PairAnswer {
        do {
            let fields = try jsonFields(reply)
            if reply.status != 200 {
                let reason = try onlyError(fields)
                guard let refusal = PairRefusal(status: reply.status, error: reason) else {
                    return .unexpected(.unknownRefusal(status: reply.status, error: reason))
                }
                return .refused(refusal)
            }
            guard fields.count == 2, let pendingText = fields["pending"], let number = fields["number"] else {
                return .unexpected(.unexpectedFields(fields.keys.sorted()))
            }
            guard let pending = PendingPairingID(pendingText) else { return .unexpected(.invalidPending(pendingText)) }
            guard number.utf8.count == 6, number.utf8.allSatisfy(isASCIIDigit) else {
                return .unexpected(.invalidNumber(number))
            }
            return .offer(PairOffer(pending: pending, number: number))
        } catch {
            return .unexpected(error)
        }
    }

    public static func pollState(_ reply: HTTPReply) -> PollAnswer {
        do {
            let fields = try jsonFields(reply)
            if reply.status != 200 {
                let reason = try onlyError(fields)
                guard let refusal = PollRefusal(status: reply.status, error: reason) else {
                    return .unexpected(.unknownRefusal(status: reply.status, error: reason))
                }
                return .refused(refusal)
            }
            guard fields.count == 1, let text = fields["state"] else {
                return .unexpected(.unexpectedFields(fields.keys.sorted()))
            }
            guard let state = PairingRequestState(rawValue: text) else { return .unexpected(.unknownState(text)) }
            return .state(state)
        } catch {
            return .unexpected(error)
        }
    }

    private static func jsonFields(_ reply: HTTPReply) throws(PairingAnswerProblem) -> [String: String] {
        guard reply.headers["content-type"]?.lowercased() == "application/json" else {
            throw .unexpectedContentType(reply.headers["content-type"])
        }
        guard let fields = (try? JSONSerialization.jsonObject(with: reply.body)) as? [String: String] else {
            throw .invalidJSONObject(status: reply.status, bodyLength: reply.body.count)
        }
        return fields
    }

    private static func onlyError(_ fields: [String: String]) throws(PairingAnswerProblem) -> String {
        guard fields.count == 1, let error = fields["error"] else {
            throw .unexpectedFields(fields.keys.sorted())
        }
        return error
    }
}
