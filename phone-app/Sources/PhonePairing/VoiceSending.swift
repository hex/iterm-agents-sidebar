// ABOUTME: Gives a voice request one deadline, from the first dial through the Mac's reply.
// ABOUTME: Once a connection was ready only the Mac can say whether the keys landed.
import Foundation

public enum VoiceResult: Equatable, Sendable {
    case waiting(Data), forbidden
    case sent, notSent(String), unknown
}

@MainActor
public enum VoiceSending {
    private final class Progress {
        var ready = false
        var expired = false
    }

    public static func send(_ request: VoiceRequest, within limit: Duration = PanelReplyLimit.onTheLoop,
                            exchange: @escaping @MainActor (_ ready: () -> Void) async throws -> HTTPReply)
        async -> VoiceResult {
        guard !Task.isCancelled else { return .notSent("The request was cancelled.") }
        let progress = Progress()
        let sending = Task {
            try Task.checkCancellation()
            return try await exchange { progress.ready = true }
        }
        let deadline = Task {
            guard (try? await Task.sleep(for: limit)) != nil else { return }
            progress.expired = true
            sending.cancel()
        }
        defer { deadline.cancel() }
        do {
            let reply = try await withTaskCancellationHandler {
                try await sending.value
            } onCancel: { sending.cancel() }
            guard !progress.expired, !Task.isCancelled else { return .unknown }
            return read(reply, for: request)
        } catch {
            if progress.ready { return .unknown }
            if progress.expired { return .notSent("No address of the Mac answered in time.") }
            if error is CancellationError || Task.isCancelled { return .notSent("The request was cancelled.") }
            return .notSent(PanelLookFailure(error).notice)
        }
    }

    private static func read(_ reply: HTTPReply, for request: VoiceRequest) -> VoiceResult {
        if case .waiting = request {
            if reply.status == 403 { return .forbidden }
            return reply.status == 200 ? .waiting(reply.body) : .unknown
        }
        guard let type = reply.headers["content-type"],
              String(type.prefix { $0 != ";" }).trimmingCharacters(in: .whitespaces).lowercased() == "application/json",
              let fields = try? JSONSerialization.jsonObject(with: reply.body) as? [String: Any] else { return .unknown }
        if reply.status == 200 {
            return fields.count == 1 && fields["ok"].flatMap(strictBool) == true ? .sent : .unknown
        }
        guard let said = fields["error"] as? String else { return .unknown }
        // The Mac cannot say which: an answer from elsewhere, or a session that ended or went on.
        let gone = ["no_question", "answered", "replaced"].contains(fields["code"] as? String)
        let reason = gone ? "The question was answered or changed." : said
        if let count = fields["typed"] {
            return strictInt(count) == 0 ? .notSent(reason) : .unknown
        }
        return reply.status == 400 || reply.status == 403 ? .notSent(reason) : .unknown
    }
}
