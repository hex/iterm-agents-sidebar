// ABOUTME: Tracks touch inactivity after the phone owner unlocks the app.

public struct ForegroundInactivity: Sendable {
    public enum ScenePhase: Sendable {
        case active
        case inactive
        case background
    }

    private static let timeout = Duration.seconds(300)
    public private(set) var deadline: ContinuousClock.Instant?

    public init() {}

    /// Updates the lock clock and returns whether the system idle timer should be disabled.
    public mutating func applyScenePhase(_ phase: ScenePhase) -> Bool {
        switch phase {
        case .active, .inactive:
            return true
        case .background:
            lock()
            return false
        }
    }

    public mutating func unlocked(at now: ContinuousClock.Instant) {
        deadline = now + Self.timeout
    }

    public mutating func lock() {
        deadline = nil
    }

    public mutating func touched(at now: ContinuousClock.Instant) {
        guard let deadline, now < deadline else { return }
        self.deadline = now + Self.timeout
    }

    public func hasExpired(at now: ContinuousClock.Instant) -> Bool {
        guard let deadline else { return false }
        return now >= deadline
    }
}
