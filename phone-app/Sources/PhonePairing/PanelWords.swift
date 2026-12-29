// ABOUTME: The panel's wording of ages and resets, ported from page.html's duration, waited, forHumans, reportAge
// ABOUTME: and untilReset, so a phone card says "38m" or "1h 30m" exactly where the Mac's does.
import Foundation

public enum PanelWords {
    /// A figure as a whole number, cut toward zero as Int() cuts, within ±10^15 so no value traps on the way.
    public static func whole(_ value: Double) -> Int {
        value.isNaN ? 0 : Int(min(max(value, -1e15), 1e15))
    }

    /// A moment as page.html's clock gives it: the hour and minute, two digits each, on the phone's time zone.
    public static func clock(_ at: Double, in zone: TimeZone = .current) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let parts = calendar.dateComponents([.hour, .minute], from: Date(timeIntervalSince1970: at))
        return String(format: "%02d:%02d", parts.hour ?? 0, parts.minute ?? 0)
    }

    /// A count of things: "1 window", "2 windows".
    public static func counted(_ count: Int, _ noun: String) -> String { count == 1 ? "1 \(noun)" : "\(count) \(noun)s" }

    /// A sum as page.html gives it: "$4.21".
    public static func dollars(_ sum: Double) -> String { String(format: "$%.2f", sum) }

    /// A path on the Mac with the home folder it starts in as "~".
    public static func atHome(_ path: String) -> String {
        let parts = path.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count > 3, parts[0].isEmpty, parts[1] == "Users" else { return path }
        return "~/" + parts.dropFirst(3).joined(separator: "/")
    }

    /// A size as page.html gives it: "6.2 GB".
    public static func gigabytes(_ value: Double) -> String { String(format: "%.1f GB", value) }

    /// A count of tokens, short: "1.2M", "120k", "840".
    public static func tokens(_ count: Double) -> String {
        if count >= 1e6 { return String(format: "%.1fM", count / 1e6) }
        return count >= 1e3 ? "\(whole(jsRound(count / 1e3)))k" : "\(whole(count))"
    }

    /// A count in at most three figures, as page.html's shortCount: 999, 1.2k, 84M, 7.5B.
    public static func short(_ count: Int) -> String {
        guard count >= 1000 else { return String(count) }
        for (size, unit) in [(1e3, "k"), (1e6, "M"), (1e9, "B")] {
            let tenths = jsRound(Double(count) / (size / 10))
            let shown = tenths < 100 ? tenths / 10 : jsRound(Double(count) / size)
            if shown < 1000 || unit == "B" {
                return (shown.rounded() == shown ? "\(whole(shown))" : String(format: "%.1f", shown)) + unit
            }
        }
        preconditionFailure("every count has a unit")
    }

    /// A count of minutes in a sentence: "1 minute", "10 minutes".
    public static func minutes(_ count: Int) -> String { count == 1 ? "1 minute" : "\(count) minutes" }

    /// JavaScript's Math.round: halves go up, toward positive infinity.
    private static func jsRound(_ value: Double) -> Double { (value + 0.5).rounded(.down) }

    /// A span of seconds held within ±10^15 (some 30 million years), so no word for it traps.
    private static func span(_ seconds: Double) -> Double { seconds.isNaN ? 0 : min(max(seconds, -1e15), 1e15) }

    /// Whole days, hours or minutes, rounded down; under a minute is "<1m".
    public static func duration(_ seconds: Double) -> String {
        let seconds = span(seconds)
        if seconds >= 86400 { return "\(whole(seconds / 86400))d" }
        if seconds >= 3600 { return "\(whole(seconds / 3600))h" }
        if seconds >= 60 { return "\(whole(seconds / 60))m" }
        return "<1m"
    }

    /// Seconds under a minute, then minutes rounded, hours with their minutes, then days.
    public static func forHumans(_ seconds: Double) -> String {
        let s = max(0, jsRound(span(seconds)))
        if s < 60 { return "\(whole(s))s" }
        let minutes = whole(jsRound(s / 60))
        if minutes < 60 { return "\(minutes)m" }
        let hours = minutes / 60
        if hours < 24 {
            let rest = minutes % 60
            return rest > 0 ? "\(hours)h \(rest)m" : "\(hours)h"
        }
        return "\(whole(jsRound(s / 86400)))d"
    }

    /// How long ago a report was stamped: seconds while under a minute, then page.html's waited().
    public static func reportAge(since: Double, now: Double) -> String {
        let seconds = span(now - since)
        if seconds < 60 { return "\(whole(max(0, jsRound(seconds))))s" }
        let s = jsRound(seconds)
        if s < 3600 { return "\(whole(s / 60))m" }
        if s < 86400 { return "\(whole(s / 3600))h" }
        return "\(whole(s / 86400))d"
    }

    /// How long until a reset: "now" once it has passed, and a day count keeps its hours.
    public static func untilReset(at: Double, now: Double) -> String {
        let left = span(at - now)
        if left <= 0 { return "now" }
        let hours = whole(left.truncatingRemainder(dividingBy: 86400) / 3600)
        return left >= 86400 && hours > 0 ? "\(duration(left)) \(hours)h" : duration(left)
    }

    /// A reset as VoiceOver says it: when it comes, or that it came; page.html's bare "now" reads wrong in a sentence.
    public static func resetsIn(at: Double, now: Double) -> String {
        at > now ? "resets in \(untilReset(at: at, now: now))" : "has reset"
    }
}
