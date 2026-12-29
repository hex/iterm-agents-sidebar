// ABOUTME: The phone list's touch hold and the time each card last moved within the scroll content.

/// Keep the draw under the first finger. The caller still owns the latest live value.
public struct PanelListHold<Value> {
    private var held: Value?
    public private(set) var release: ContinuousClock.Instant?

    public init() {}

    public mutating func begin(displaying value: Value, at now: ContinuousClock.Instant) {
        expire(at: now)
        if held == nil { held = value }
        release = nil
    }

    public mutating func end(at now: ContinuousClock.Instant) {
        release = now + .seconds(1)
    }

    public mutating func expire(at now: ContinuousClock.Instant) {
        guard let release, now >= release else { return }
        held = nil
        self.release = nil
    }

    private func heldValue(at now: ContinuousClock.Instant) -> Value? {
        if let release, now >= release { return nil }
        return held
    }

    /// An answered question stays solid while its card is under a finger or its ring is still running.
    public func keepsPick(until ringEnd: ContinuousClock.Instant, at now: ContinuousClock.Instant) -> Bool {
        now < ringEnd || heldValue(at: now) != nil
    }

    public func display(_ live: Value, at now: ContinuousClock.Instant) -> Value {
        heldValue(at: now) ?? live
    }
}

/// Tops belong to the list's content, so scrolling leaves the movement clock alone.
public struct PanelListPositions {
    private var cards: [String: (top: Double, moved: ContinuousClock.Instant)] = [:]

    public init() {}

    public mutating func record(_ session: String, top: Double, at now: ContinuousClock.Instant) {
        if let last = cards[session], abs(last.top - top) < 1 {
            cards[session] = (top, last.moved)
        } else {
            cards[session] = (top, now)
        }
    }

    public mutating func keepOnly(_ sessions: Set<String>) {
        cards = cards.filter { sessions.contains($0.key) }
    }

    public func settled(_ session: String, at now: ContinuousClock.Instant) -> Bool {
        guard let last = cards[session] else { return false }
        return now >= last.moved + .milliseconds(700)
    }
}
