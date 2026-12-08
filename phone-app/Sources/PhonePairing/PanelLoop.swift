// ABOUTME: The panel's looks for the Mac, one after another: each look's end decides the pause before the next, and
// ABOUTME: the card shown meanwhile, with Retry while the Mac is not found or no longer accepts this device.

/// What the panel's card says between its looks for the Mac.
public struct MacReachCard: Equatable, Sendable {
    /// Why the Mac no longer accepts this device, while the panel waits for the owner's Retry or Scan again.
    public var notAccepted: PanelScanReason?
    /// Whether the last look ended with no candidate answering with the Mac's key; the panel looks again in 5 s.
    public var macNotFound: Bool

    public init(notAccepted: PanelScanReason? = nil, macNotFound: Bool = false) {
        self.notAccepted = notAccepted
        self.macNotFound = macNotFound
    }

    /// Nothing to say: the panel is looking, or it reached the Mac.
    public static let clear = MacReachCard()

    /// Whether the card is up, with Retry and Scan again: the Mac no longer accepts this device, no candidate answered
    /// with its key at the last look (Settled questions, "The app's search": the app looks again every 5 s, and on
    /// Retry), or the Mac has not answered for 30 s.
    public func shown(cannotReachMac: Bool) -> Bool {
        notAccepted != nil || macNotFound || cannotReachMac
    }
}

public enum PanelLoop {
    /// Looks for the Mac with `attempt` until cancelled. After each look `paused` runs and `card` gets what the
    /// card says, which stays until the next look reaches the Mac (the look calls the closure it is given, at each
    /// reply) or ends; then the loop pauses on `pause` and `clock` for the end's next step, a reading that the Mac
    /// no longer accepts this device until the owner's Retry. `card` hears only changes.
    public static func run(
        pause: PanelPause, clock: any Clock<Duration> = ContinuousClock(),
        isolation: isolated (any Actor)? = #isolation,
        attempt: nonisolated(nonsending) (_ reached: () -> Void) async throws -> PanelAttemptEnd, paused: () -> Void,
        card: @escaping (MacReachCard) -> Void
    ) async throws {
        var said = MacReachCard.clear
        func show(_ next: MacReachCard) {
            guard next != said else { return }
            said = next
            card(next)
        }
        // Every way out, a cancellation by a lock or the background included, leaves nothing on the card for the next
        // run to show beside a pairing it proves again, and no Retry kept for its first pause.
        defer {
            show(.clear)
            pause.forgetKeptRetry()
        }
        while true {
            try Task.checkCancellation()
            let end = try await attempt { show(.clear) }
            try Task.checkCancellation()
            paused()
            switch end.nextStep {
            case let .retry(delay):
                if case .macNotFound = end { show(MacReachCard(macNotFound: true)) } else { show(.clear) }
                _ = try await pause.wait(upTo: delay, clock: clock)
            case let .scanAgain(reason):
                show(MacReachCard(notAccepted: reason))
                _ = try await pause.wait(upTo: nil, clock: clock)
                // The owner's Retry: the panel is looking again.
                show(.clear)
            }
        }
    }
}
