// ABOUTME: The one place that turns a notice's buttons into a notification category.
import Foundation
import PhoneNotice
import UserNotifications

enum NoticeButtons {
    private static let categories = NoticeCategories()

    /// Puts the buttons of `notice` on `content`, which iOS shows once this returns. A notice with no buttons gets no
    /// category: a tap on it opens the session's card.
    static func add(_ notice: Notice, to content: UNMutableNotificationContent) async {
        guard !notice.buttons.isEmpty else { return }
        let name = NoticeCategoryName.make(for: notice.id, at: .now)
        await categories.add(notice, named: name)
        content.categoryIdentifier = name
    }
}

/// The categories iOS holds for the app, which it looks up when a notification is opened. iOS only replaces the whole set,
/// so each addition keeps those registered, and additions run one at a time: two notices at once would otherwise each
/// write a set without the other's buttons. Nothing but this extension may register any: the app runs in a process of its
/// own, and its write could drop one made meanwhile.
private actor NoticeCategories {
    private var last: Task<Void, Never>?

    func add(_ notice: Notice, named name: String) async {
        let before = last
        let addition = Task {
            await before?.value
            let center = UNUserNotificationCenter.current()
            let kept = await center.notificationCategories().filter { !NoticeCategoryName.isPast($0.identifier, at: .now) }
            center.setNotificationCategories(kept.union([Self.category(notice, named: name)]))
        }
        last = addition
        await addition.value
    }

    /// Each button asks for the phone to be unlocked first, and its action identifier is its NoticePick's, which the app
    /// reads back.
    private static func category(_ notice: Notice, named name: String) -> UNNotificationCategory {
        let actions = notice.buttons.map { button in
            UNNotificationAction(identifier: button.pick.actionIdentifier, title: button.label,
                                 options: [.authenticationRequired])
        }
        return UNNotificationCategory(identifier: name, actions: actions, intentIdentifiers: [], options: [])
    }
}
