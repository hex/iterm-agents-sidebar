// ABOUTME: The encode's timestamps: each frame and tick at its own seconds from the interval's start, on a 90 kHz clock.
// ABOUTME: Refuses one at or after the interval's last second, where SecondCounts counts frames apart. Pure, for HelperCheck.
import CoreMedia

/// Stamps what the encoder is given with the time it was taken, so the stream and its mp4 hold each picture as long as
/// the capture did. Two stamps in one 1/90,000 s step take consecutive steps, so neither moves any later one.
struct StreamClock {
    static let timescale: CMTimeScale = 90_000
    let seconds: Int
    private var last: CMTimeValue = -1

    init(seconds: Int) { self.seconds = seconds }

    /// The time for something taken `elapsed` seconds after the interval began, or nil at or after its end.
    mutating func stamp(_ elapsed: Double) -> CMTime? {
        precondition(elapsed >= 0, "stamped \(elapsed) s, before the interval began")
        guard elapsed < Double(seconds) else { return nil }
        let value = max(CMTimeValue((elapsed * Double(Self.timescale)).rounded()), last + 1)
        last = value
        return CMTime(value: value, timescale: Self.timescale)
    }

    var end: CMTime { CMTime(value: CMTimeValue(seconds) * CMTimeValue(Self.timescale), timescale: Self.timescale) }
}
