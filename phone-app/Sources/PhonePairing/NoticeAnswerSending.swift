// ABOUTME: Sends the answer of a notification's button within one limit and reads how it ended: "not sent" only when it
// ABOUTME: ended before a connection to the Mac was ready, since from then on the answer may have reached it.
import Foundation

@MainActor
public enum NoticeAnswerSending {
    /// How long the whole answer may take: iOS gives a background run about 30 s.
    public static let limit: Duration = .seconds(25)

    @MainActor
    private final class Progress {
        var ready = false
    }

    /// `exchange` looks for the Mac, calls the closure it is given once a connection is ready, before the request goes
    /// on it, and waits for the reply -> how the answer ended. The limit and a cancellation of the calling task both
    /// cancel the exchange, and a reply that lands all the same is still read.
    public static func send(_ request: PanelRequest<PanelDone>, within limit: Duration = limit,
                            exchange: @escaping @MainActor (_ ready: () -> Void) async throws -> HTTPReply)
        async -> PanelResult<PanelDone> {
        let progress = Progress()
        let sending = Task { try await exchange { progress.ready = true } }
        let cut = Task {
            // Cancelled once the exchange has ended.
            guard (try? await Task.sleep(for: limit)) != nil else { return }
            sending.cancel()
        }
        defer { cut.cancel() }
        do {
            return request.read(try await withTaskCancellationHandler { try await sending.value } onCancel: { sending.cancel() })
        } catch {
            return ended(by: error, ready: progress.ready)
        }
    }

    private static func ended(by error: any Error, ready: Bool) -> PanelResult<PanelDone> {
        switch (error, ready) {
        case (is CancellationError, false): .notSent("No address of the Mac answered in time.")
        case (is CancellationError, true): .noAnswer(MacConnectionError.timedOut.localizedDescription)
        case (_, false): .notSent(PanelLookFailure(error).notice)
        // Whatever ended it, the answer may be in the pane by then.
        case let (reply as HTTPReplyError, true): .noAnswer(reply.panelNotice)
        case (_, true): .noAnswer(error.localizedDescription)
        }
    }
}
