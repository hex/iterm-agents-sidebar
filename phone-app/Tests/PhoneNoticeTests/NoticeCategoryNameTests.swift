// ABOUTME: Checks which of the registered button sets the notification extension drops: its own, a week after they were made.
import Foundation
import Testing
@testable import PhoneNotice

private let madeAt = Date(timeIntervalSince1970: 1_800_000_000)
private let id = "0123456789abcdef0123456789abcdef"

@Test
private func aCategoryIsNamedByItsNoticeAndWhenItWasMade() throws {
    #expect(NoticeCategoryName.make(for: try #require(NoticeID(id)), at: madeAt) == "notice-1800000000-\(id)")
}

@Test(arguments: [
    ("notice-1800000000-\(id)", 1_800_000_000 + 604_799, false),
    ("notice-1800000000-\(id)", 1_800_000_000 + 604_800, true),
    // The phone's clock was set back since.
    ("notice-1800000000-\(id)", 1_799_999_000, false),
    // Not this extension's: another part of the app may register one of its own.
    ("reminder", 1_900_000_000, false),
    ("notice-soon-\(id)", 1_900_000_000, false),
])
private func aCategoryIsPastAWeekAfterItWasMade(_ name: String, _ now: Int, _ past: Bool) {
    #expect(NoticeCategoryName.isPast(name, at: Date(timeIntervalSince1970: TimeInterval(now))) == past)
}
