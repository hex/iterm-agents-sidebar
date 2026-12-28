// ABOUTME: This phone's address at Apple's push service: asked of iOS, which answers through the app delegate or, with no
// ABOUTME: network, not at all; and which of Apple's two services this build's address belongs to.
import Foundation
import PhonePairing
import UIKit

@MainActor
enum DeviceToken {
    private struct NoAnswer: LocalizedError {
        var errorDescription: String? {
            "iOS gave this device no address for notifications in time. Check its connection."
        }
    }

    private static var waiting: [CheckedContinuation<Data, any Error>] = []

    static func current(within limit: Duration = .seconds(20)) async throws -> Data {
        let late = Task {
            try await Task.sleep(for: limit)
            received(.failure(NoAnswer()))
        }
        defer { late.cancel() }
        return try await withCheckedThrowingContinuation { continuation in
            waiting.append(continuation)
            UIApplication.shared.registerForRemoteNotifications()
        }
    }

    /// iOS's answer, from the app delegate.
    static func received(_ answer: Result<Data, any Error>) {
        let asked = waiting
        waiting = []
        for continuation in asked { continuation.resume(with: answer) }
    }

    static var environment: NoticeRegistration.Environment {
        #if targetEnvironment(simulator)
        return .sandbox
        #else
        return NoticeRegistration.Environment(profile: Bundle.main.url(forResource: "embedded", withExtension: "mobileprovision")
            .flatMap { try? Data(contentsOf: $0) })
        #endif
    }
}
