// ABOUTME: What the panel shows of the Mac: the last frame and the clock its ages read, whether the pairing is
// ABOUTME: proven, the notices, and the card; a reading that the Mac no longer accepts this device leaves none of it.

/// What the panel shows of the Mac between and during its looks.
public struct PanelShown: Equatable, Sendable {
    /// The last frame read, while the run that read it lasts.
    public var frame: PanelFrame?
    /// Whether a look proved the pairing in this run.
    public var proven = false
    /// Why the last look failed or a reply was refused.
    public var notice: String?
    /// Why the addresses the Mac sent last could not be read or saved, so the saved ones stay.
    public var addressesNotice: String?
    /// Whether no heartbeat or frame said the frame is current for 10 s.
    public var freshnessExpired = false
    /// What the cards' ages read: the wall clock while frames are current, held from the moment they stopped being.
    public var ageClock = PanelClock()
    /// What the card says between looks (PanelLoop).
    public private(set) var card = MacReachCard.clear

    public init() {}

    /// Whether the frame shown is not known to be current.
    public var stale: Bool { freshnessExpired || ageClock.refusal != nil }

    /// The card says `card`, at `time`. A reading that the Mac no longer accepts this device leaves nothing of the
    /// pairing this run proved or of an earlier reading: decision 16 keeps it apart from "Mac not found", so neither
    /// the old frame under "Paired" nor a notice from an earlier look stays beside it. "Mac not found" keeps them, the
    /// frame stale.
    public mutating func show(_ card: MacReachCard, at time: Double) {
        if card.notAccepted != nil { forget(at: time) }
        self.card = card
    }

    /// Forgets all the run showed, at `time`: a lock or the background ended it, and nothing is current until the next
    /// frame.
    public mutating func forget(at time: Double) {
        frame = nil
        proven = false
        notice = nil
        addressesNotice = nil
        freshnessExpired = false
        card = .clear
        ageClock.suspended(at: time)
    }
}
