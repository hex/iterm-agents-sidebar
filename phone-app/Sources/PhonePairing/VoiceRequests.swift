// ABOUTME: The paired phone changes its voice registration. Only the voice identity reads and answers waits.
import Foundation

extension PanelRequest where Answer == PanelDone {
    public static func registerVoice(_ certificate: PhoneCertificate) -> Self {
        voice(on: true, fields: ["certificate": .text(certificate.pem)])
    }

    public static var removeVoice: Self { voice(on: false, fields: [:]) }

    private static func voice(on: Bool, fields: [String: JSONBody]) -> Self {
        var body = fields
        body["on"] = .flag(on)
        return PanelRequest("POST", "/voice", body: Data(jsonText(body).utf8)) { fields throws(PanelAnswerProblem) in
            guard fields.count == 1, fields["on"].flatMap(strictBool) == on else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return PanelDone()
        }
    }
}

public enum VoiceRequest: Sendable {
    case waiting
    case answer(Data)

    public func bytes(to candidate: MacCandidate, port: UInt16) -> Data {
        let request: PanelRequest<PanelDone>
        switch self {
        case .waiting: request = PanelRequest("GET", "/waiting", answer: done)
        case .answer(let body): request = PanelRequest("POST", "/waiting", body: body, answer: done)
        }
        return request.bytes(to: candidate, port: port)
    }
}
