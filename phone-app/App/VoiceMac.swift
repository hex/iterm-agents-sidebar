// ABOUTME: Reaches the saved Mac with only the locked phone's voice identity.
// ABOUTME: Every address races, but only the winning connection gets the request.
import Foundation
import PhonePairing
import PhoneVoice
import Security
import os

@MainActor
enum VoiceMac {
    enum Waits { case arrived([Wait]), unreachable, notSetUp }

    private static let log = Logger(subsystem: "agents-sidebar.phone", category: "voice")

    static func waiting() async -> Waits {
        switch await exchange(.waiting) {
        case .forbidden: return .notSetUp
        case .waiting(let body):
            do {
                return .arrived(try Waiting(json: body).waiting)
            } catch {
                log.error("What waits could not be read: \(String(describing: error), privacy: .public)")
                return .unreachable
            }
        default: return .unreachable
        }
    }

    static func send(_ answer: Answer) async -> Delivery {
        guard let body = try? JSONEncoder().encode(answer) else { return .notSent("The answer could not be prepared.") }
        switch await exchange(.answer(body)) {
        case .sent: return .sent
        case .notSent(let reason): return .notSent(reason)
        case .forbidden: return .notSent("Voice isn't set up.")
        case .unknown, .waiting: return .unknown
        }
    }

    private static func exchange(_ request: VoiceRequest) async -> VoiceResult {
        guard VoiceSwitch.enabled else { return .forbidden }
        let endpoint: PanelEndpoint
        let identity: sec_identity_t
        do {
            guard let mac = try SavedMac.read() else { return .forbidden }
            endpoint = try mac.endpoint
            identity = try VoiceKeys.identity()
        } catch {
            return .forbidden
        }
        let limit = PanelReplyLimit.onTheLoop
        return await VoiceSending.send(request, within: limit) { ready in
            try await MacDial.first(endpoint.addresses.candidates, prompt: LocalNetworkPrompt(answered: true),
                                    make: { try MacConnection.panel(endpoint, at: $0, identity: identity) }) {
                connection, candidate in
                ready()
                try Task.checkCancellation()
                return try await connection.reply(to: request.bytes(to: candidate, port: endpoint.port), within: limit)
            }
        }
    }
}
