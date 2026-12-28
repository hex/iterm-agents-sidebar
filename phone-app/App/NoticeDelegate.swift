// ABOUTME: What iOS tells the app about notifications: the device token, one that arrives in the open app, a button's answer
// ABOUTME: and a tap; and taking down those whose question no longer stands.
import Observation
import PhoneNotice
import UIKit
import UserNotifications

/// The session whose notification the owner tapped, until the panel opens its card after the unlock.
@MainActor
@Observable
final class NoticeTap {
    var session: String?
}

final class NoticeDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    let tap = NoticeTap()

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        // Set before the launch ends: iOS hands over the button or tap that started the app right after.
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken token: Data) {
        DeviceToken.received(.success(token))
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: any Error) {
        DeviceToken.received(.failure(error))
    }

    /// In the open app the card already asks, so a push goes to the list alone; how an answer ended shows its banner.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        completionHandler(notification.request.trigger is UNPushNotificationTrigger ? [.list] : [.banner, .list])
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping () -> Void
    ) {
        let content = response.notification.request.content
        let (title, action) = (content.title, response.actionIdentifier)
        let notice = NoticeReference(userInfo: content.userInfo)
        let session = NoticeReference.session(in: content.userInfo)
        // Safe: called once, on the main actor, and last, since iOS may suspend the app from then on.
        nonisolated(unsafe) let ended = completionHandler
        Task { @MainActor in
            switch action {
            case UNNotificationDefaultActionIdentifier: tap.session = session
            case UNNotificationDismissActionIdentifier: break
            default: await NoticeAnswering.answer(notice, action: action, title: title)
            }
            ended()
        }
    }
}

enum DeliveredNotices {
    /// Takes down every notice whose question no row asks any more. How an answer ended stays, whatever its session asks.
    static func remove(notAskedIn rows: [NoticeRow]) {
        UNUserNotificationCenter.current().getDeliveredNotifications { delivered in
            let notices = delivered.compactMap { notification in
                NoticeReference(userInfo: notification.request.content.userInfo).map { (notification.request.identifier, $0) }
            }
            let past = noLongerStanding(Dictionary(notices) { first, _ in first }, in: rows)
            guard !past.isEmpty else { return }
            UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: Array(past))
        }
    }
}
