// ABOUTME: The Mac's settings while the phone's settings sheet is open, shared by its first page and every page it opens:
// ABOUTME: what the Mac answered last, and each change, shown at once and saved.
import PhonePairing
import SwiftUI

@MainActor
@Observable
final class PanelSettingsStore {
    enum Read {
        case reading, read, failed
    }

    /// What the Mac answered last: every setting the phone may save, read with its type.
    private(set) var values: [String: PanelSetting]
    /// The settings in that answer the phone cannot read.
    private(set) var unread: [String]
    private(set) var read: Read
    private let actions: PanelActions

    /// `captured` is a capture's own answer, which needs no reading.
    init(actions: PanelActions, captured: PanelSettings?) {
        self.actions = actions
        values = captured?.values ?? [:]
        unread = captured?.unread ?? []
        read = captured == nil ? .reading : .read
    }

    func isOn(_ toggle: PanelToggle) -> Bool {
        PanelSettingNeed.switchOn(toggle).isMet(in: values)
    }

    func load() {
        read = .reading
        var answered = false
        actions.send(.settings, subject: "Settings", action: "Reading the settings", quietWhenAccepted: true,
                     answered: { sheet in
            answered = true
            self.values = sheet.values
            self.unread = sheet.unread
            self.read = .read
        }, ended: {
            if !answered { self.read = .failed }
        })
    }

    /// Shows the changes at once and saves them; the Mac's answer is the settings as it keeps them, and a save it did
    /// not answer reads them again, so no switch shows a value the Mac does not hold.
    func save(_ settings: PanelSetting..., label: String) {
        guard let change = PanelSettingsChange(settings) else { return }
        for setting in settings { values[setting.key] = setting }
        var answered = false
        actions.send(.save(change), subject: "Settings", action: label, quietWhenAccepted: true,
                     answered: { sheet in
            answered = true
            self.values = sheet.values
            self.unread = sheet.unread
            self.read = .read
        }, ended: {
            if !answered { self.load() }
        })
    }
}
