// ABOUTME: Sends one panel request for a run of the panel's look for the Mac: its reply counts toward reaching the Mac
// ABOUTME: only while that run goes on, a failure reads as PanelResult's, and a cancelled send throws CancellationError.
import Foundation

@MainActor
public enum PanelSending {
    /// `exchange` sends the request and waits for its reply -> how it ended. `replied` runs when the reply lands while
    /// `run` is still current in `runs()`, read then: a lock or the background that ended the run while the request
    /// was out leaves the panel's state as it is. Throws only CancellationError, when the sending task is cancelled
    /// before a reply lands; a send cancelled once its reply has landed returns the answer.
    public static func send<Answer: Sendable>(_ request: PanelRequest<Answer>, for run: PanelRuns.Run,
                                              runs: () -> PanelRuns, exchange: () async throws -> HTTPReply,
                                              replied: () -> Void) async throws(CancellationError) -> PanelResult<Answer> {
        do {
            let reply = try await exchange()
            if runs().isCurrent(run) { replied() }
            return request.read(reply)
        } catch {
            if Task.isCancelled { throw CancellationError() }
            return PanelResult(failure: error)
        }
    }
}
