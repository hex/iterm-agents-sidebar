// ABOUTME: A bound on how long a test waits for a task: one that never ends, even deaf to cancellation, fails the
// ABOUTME: test within 2 s instead of hanging the suite.

import Foundation

/// A task a test waited 2 s for never ended.
struct TaskNeverEnded: Error {}

/// Whichever of two ends came first, once.
private final class FirstEnd: @unchecked Sendable {
    private let lock = NSLock()
    private var taken = false
    func take() -> Bool { lock.withLock { defer { taken = true }; return !taken } }
}

/// `task`'s result, or TaskNeverEnded once 2 s have passed. It waits beside the task rather than in a task group,
/// which would wait for a child deaf to cancellation.
func bounded<T: Sendable>(_ task: Task<T, any Error>) async throws -> T {
    try await withCheckedThrowingContinuation { continuation in
        let end = FirstEnd()
        Task {
            let result = await task.result
            if end.take() { continuation.resume(with: result) }
        }
        Task {
            try? await Task.sleep(for: .seconds(2))
            if end.take() { continuation.resume(throwing: TaskNeverEnded()) }
        }
    }
}
