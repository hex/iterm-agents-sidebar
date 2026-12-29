// ABOUTME: The Mac's settings while the phone's settings sheet is open, shared by its first page and every page it opens:
// ABOUTME: what the Mac answered last, each change, shown at once and saved, and the changes made elsewhere meanwhile.
import PhonePairing
import SwiftUI

@MainActor
@Observable
final class PanelSettingsStore {
    enum Read {
        case reading, read, failed
    }

    /// What the settings show: the Mac's last answer, every setting the phone may save read with its type, under the
    /// changes still on their way to it.
    private(set) var values: [String: PanelSetting]
    /// The settings in that answer the phone cannot read.
    private(set) var unread: [String]
    private(set) var read: Read
    /// How many saves the Mac did not answer: after each one the settings are due a reading.
    private(set) var unanswered = 0
    /// The Mac's last answer.
    private var held: [String: PanelSetting]
    /// Moves as each save is sent and as it ends.
    private var changes = 0
    /// The saves the Mac has not answered yet.
    private var underway: Set<Int> = []
    private let isCaptured: Bool
    private let actions: PanelActions

    /// `captured` is a capture's own answer, which needs no reading.
    init(actions: PanelActions, captured: PanelSettings?) {
        self.actions = actions
        isCaptured = captured != nil
        let answered = captured?.values ?? [:]
        held = answered
        values = answered
        unread = captured?.unread ?? []
        read = captured == nil ? .reading : .read
    }

    func isOn(_ toggle: PanelToggle) -> Bool {
        PanelSettingNeed.switchOn(toggle).isMet(in: values)
    }

    /// The owner's words for the taskmaster; nil when the Mac's answer holds no such setting.
    var extraPrompt: String? {
        if case let .taskmasterPrompt(words)? = values[PanelSetting.taskmasterPromptKey] { return words }
        return nil
    }

    func load() {
        read = .reading
        var answered = false
        actions.send(.settings, subject: "Settings", action: "Reading the settings", quietWhenAccepted: true,
                     answered: { sheet in
            answered = true
            self.show(sheet)
        }, ended: {
            // Another reading that was answered meanwhile stands.
            if !answered, self.read == .reading { self.read = .failed }
        })
    }

    /// Reads the settings again behind what is shown, after a change made elsewhere or a save the Mac did not answer,
    /// until the Mac answers or the sheet closes. A save sent or ended meanwhile outdates the reading.
    func follow() async {
        guard !isCaptured else { return }
        while true {
            let before = changes
            guard let answer = await actions.settings() else { return }
            if changes != before { continue }
            if case let .answered(sheet) = answer { return show(sheet) }
            do { try await Task.sleep(for: .seconds(5)) } catch { return }
        }
    }

    /// Shows the changes at once and saves them. The Mac's answer is the settings as it keeps them; a save it did not
    /// answer goes back to its last answer and asks for a reading, so no switch goes on showing a value the Mac does
    /// not hold. `ended` hears whether the Mac answered.
    func save(_ settings: PanelSetting..., label: String, ended: @escaping (Bool) -> Void = { _ in }) {
        guard let change = PanelSettingsChange(settings) else { return }
        for setting in settings { values[setting.key] = setting }
        changes += 1
        let save = changes
        underway.insert(save)
        var answer: PanelSettings?
        actions.send(.save(change), subject: "Settings", action: label, quietWhenAccepted: true,
                     answered: { answer = $0 }, ended: {
            self.changes += 1
            self.underway.remove(save)
            if let answer { self.show(answer) } else { self.fail() }
            ended(answer != nil)
        })
    }

    /// Takes the Mac's answer; what is shown waits for the last save on its way, whose change it may lack.
    private func show(_ sheet: PanelSettings) {
        held = sheet.values
        unread = sheet.unread
        read = .read
        if underway.isEmpty { values = held }
    }

    private func fail() {
        if underway.isEmpty { values = held }
        unanswered += 1
    }
}
