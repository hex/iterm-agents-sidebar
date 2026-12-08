// ABOUTME: The clock a card's ages and estimates read: the wall clock while frames arrive, and the moment the
// ABOUTME: frame went stale while it stays stale, with the refusal that holds it, so a list nobody updates stops counting.
public struct PanelClock: Equatable, Sendable {
    private var staleSince: Double?
    /// Why the last frame was refused, while the phone still shows the frame before it.
    public private(set) var refusal: String?

    public init() {}

    /// The frame stopped being current at `time`; a later mark while still stale keeps the first moment.
    public mutating func markStale(at time: Double) {
        if staleSince == nil { staleSince = time }
    }

    public mutating func markFresh() { staleSince = nil }

    /// A frame was refused: the one shown is the one before it, stale from `time`.
    public mutating func refused(_ notice: String, at time: Double) {
        refusal = notice
        markStale(at: time)
    }

    /// A heartbeat says whether the Mac's frame is current. A fresh one releases the ages only when no refusal
    /// stands: it vouches for the Mac's frame, not for the older one the phone shows.
    public mutating func heartbeat(fresh: Bool, at time: Double = 0) {
        if !fresh { markStale(at: time) } else if refusal == nil { markFresh() }
    }

    /// A frame was read: it is current, and any refusal is over.
    public mutating func frameRead() {
        refusal = nil
        markFresh()
    }

    /// The connection was put down (the phone locked or left the app): the refusal went with it, and nothing is
    /// current until the next frame.
    public mutating func suspended(at time: Double) {
        refusal = nil
        markStale(at: time)
    }

    /// The time ages are read against, given the wall clock.
    public func reading(_ wall: Double) -> Double { staleSince ?? wall }
}
