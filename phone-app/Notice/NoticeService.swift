// ABOUTME: The notification extension: opens the seal of a push on the phone, a locked one too, and shows the session's
// ABOUTME: question in place of the plain sentence, which stays when the seal does not open or the time runs out.
import OSLog
import PhoneNotice
import UserNotifications

final class NoticeService: UNNotificationServiceExtension {
    private var arrival: NoticeArrival?

    override func didReceive(_ request: UNNotificationRequest,
                             withContentHandler contentHandler: @escaping (UNNotificationContent) -> Void) {
        #if DEBUG && targetEnvironment(simulator)
        ReachProbe.write(as: "extension")
        #endif
        let arrival = NoticeArrival(request.content, show: contentHandler)
        self.arrival = arrival
        Task { await arrival.open() }
    }

    override func serviceExtensionTimeWillExpire() {
        arrival?.showAsPushed()
    }
}

/// One push on its way to the screen. The lock guards `show`, since iOS says that time ran out on another thread; the
/// content as pushed never changes.
private final class NoticeArrival: @unchecked Sendable {
    private struct NoSealingKey: Error {}

    private static let log = Logger(subsystem: "agents-sidebar.phone", category: "notices")

    private let pushed: UNNotificationContent
    private let lock = NSLock()
    /// iOS's content handler, until it was called.
    private var show: ((UNNotificationContent) -> Void)?

    init(_ pushed: UNNotificationContent, show: @escaping (UNNotificationContent) -> Void) {
        self.pushed = pushed
        self.show = show
    }

    func open() async {
        do {
            guard let sealed = pushed.userInfo["sealed"] as? String else { throw NoticeProblem.missing("sealed") }
            guard let key = try SealingKey.read() else { throw NoSealingKey() }
            let notice = try NoticeSeal.open(sealed, with: key)
            // Safe: a notification's content is an NSMutableCopying whose mutable copy is of this class.
            let content = pushed.mutableCopy() as! UNMutableNotificationContent
            content.title = notice.title
            content.body = notice.text
            content.userInfo.merge(NoticeReference(notice).userInfo) { _, opened in opened }
            await NoticeButtons.add(notice, to: content)
            deliver(content)
        } catch {
            // No case of these errors carries a word of the notice: at most a field's name or a Keychain status.
            Self.log.error("A notice stays closed: \(String(describing: error), privacy: .public)")
            showAsPushed()
        }
    }

    func showAsPushed() {
        deliver(pushed)
    }

    /// The first call shows `content`; any later one does nothing.
    private func deliver(_ content: UNNotificationContent) {
        let show = lock.withLock {
            defer { self.show = nil }
            return self.show
        }
        show?(content)
    }
}
