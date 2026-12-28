// ABOUTME: Answer from notifications, the setting this device keeps for itself: turning it on makes the keys and registers
// ABOUTME: this phone with the Mac, turning it off takes both back, and each unlock registers again while it is on.
import Foundation
import Observation
import PhonePairing
import UIKit
import UserNotifications

@MainActor
@Observable
final class NoticeSwitch {
    enum State: Equatable {
        case off
        /// A change or a registration is under way, towards on or off.
        case working(to: Bool)
        case on
        /// The last one did not go through, and why; `on` is where the switch stands all the same.
        case refused(String, on: Bool)
    }

    private struct Refusal: LocalizedError {
        let errorDescription: String?

        /// Why the Mac did not do `action`: its own words when it would not, as its page shows them.
        init(_ result: PanelResult<PanelDone>, action: String) {
            errorDescription = if case let .refused(.declined(words)) = result { words }
                else { PanelOutcome.of(result, action: action).text }
        }

        init(_ words: String) { errorDescription = words }
    }

    private static let savedKey = "answer-from-notifications"

    private(set) var state: State
    @ObservationIgnored private let panel: PanelSession
    @ObservationIgnored private var last: Task<Void, Never>?

    init(panel: PanelSession) {
        self.panel = panel
        state = UserDefaults.standard.bool(forKey: Self.savedKey) ? .on : .off
    }

    /// Whether the switch is drawn on. The Mac took a registration of this phone while it is, but for a change under way.
    var isOn: Bool {
        switch state {
        case .off: false
        case .on: true
        case let .working(on), let .refused(_, on): on
        }
    }

    var isWorking: Bool {
        if case .working = state { true } else { false }
    }

    var refusal: String? {
        if case let .refused(words, _) = state { words } else { nil }
    }

    /// The owner's tap.
    func turn(_ on: Bool) {
        guard !isWorking, on != isOn else { return }
        state = .working(to: on)
        next { notices in
            if on { await notices.register(replacingKeys: true, otherwise: false) } else { await notices.remove() }
        }
    }

    /// Registers this phone again, while the switch is on: iOS can change the device token, and a new pairing has a new
    /// id. Only the switch says when the Mac refuses.
    func registerAgain() {
        next { notices in
            guard notices.isOn else { return }
            await notices.register(replacingKeys: false, otherwise: true)
        }
    }

    /// A new pairing is saved. The Mac refuses an answer certificate that another pairing uses, so the keys go, and the
    /// registration that follows makes new ones.
    func paired() {
        next { notices in
            do {
                try NoticeKeys.remove()
            } catch {
                notices.settle(.refused(error.localizedDescription, on: notices.isOn))
            }
        }
    }

    /// Runs one at a time, in order: a registration that reached the Mac after a removal would leave it sending here
    /// while the switch reads off.
    private func next(_ work: @escaping @MainActor (NoticeSwitch) async -> Void) {
        let before = last
        last = Task {
            await before?.value
            await work(self)
        }
    }

    private func register(replacingKeys: Bool, otherwise on: Bool) async {
        state = .working(to: true)
        do {
            guard try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) else {
                throw Refusal("Notifications are off for Agents Sidebar. Allow them in Settings, Notifications, "
                    + "Agents Sidebar.")
            }
            let token = try await DeviceToken.current()
            let keys = replacingKeys ? try NoticeKeys.replace() : try NoticeKeys.prepare()
            guard let topic = Bundle.main.bundleIdentifier else { fatalError("The app has no bundle id") }
            let result = try await panel.send(.registerNotices(NoticeRegistration(
                deviceToken: token, environment: DeviceToken.environment, topic: topic,
                certificate: keys.certificate, sealTo: keys.sealTo)))
            guard case .answered = result else { throw Refusal(result, action: "Registration") }
            settle(.on)
        } catch {
            settle(.refused(error.localizedDescription, on: on))
        }
    }

    /// The Mac first: while it has not answered, it may go on sending here, so the switch stays on and the keys stay.
    private func remove() async {
        do {
            let result = try await panel.send(.removeNotices)
            guard case .answered = result else { throw Refusal(result, action: "Removal") }
        } catch {
            settle(.refused(error.localizedDescription, on: true))
            return
        }
        UNUserNotificationCenter.current().removeAllDeliveredNotifications()
        UIApplication.shared.unregisterForRemoteNotifications()
        do {
            try NoticeKeys.remove()
            settle(.off)
        } catch {
            settle(.refused(error.localizedDescription, on: false))
        }
    }

    private func settle(_ state: State) {
        self.state = state
        UserDefaults.standard.set(isOn, forKey: Self.savedKey)
    }
}
