// ABOUTME: The name of the notification category that holds one notice's buttons. It carries the time it was made, so the
// ABOUTME: extension can drop a category once it is too old to matter.
import Foundation

public enum NoticeCategoryName {
    private static let prefix = "notice"
    /// A notification older than this keeps its words and loses its buttons.
    private static let week: TimeInterval = 7 * 24 * 60 * 60

    public static func make(for notice: NoticeID, at now: Date) -> String {
        "\(prefix)-\(Int(now.timeIntervalSince1970))-\(notice.text)"
    }

    /// Whether `name` is one of these and a week old. A category that something else registered never is.
    public static func isPast(_ name: String, at now: Date) -> Bool {
        let parts = name.split(separator: "-")
        guard parts.count == 3, parts[0] == prefix, let made = TimeInterval(parts[1]) else { return false }
        return now.timeIntervalSince1970 - made >= week
    }
}
