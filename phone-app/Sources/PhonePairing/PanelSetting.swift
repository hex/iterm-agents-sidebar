// ABOUTME: The panel settings a paired device may save, each with the value type the Mac's settings file keeps for it,
// ABOUTME: leaving pairing to the Mac and changes to taskmaster_left to the taskmaster's own route.
import Foundation

/// A setting that is on or off. Every switch of the Mac's settings sheet but `phone_access`.
public enum PanelToggle: String, CaseIterable, Sendable {
    case sound
    case soundBlocked = "sound_blocked"
    case soundDone = "sound_done"
    case focusBlocked = "focus_blocked"
    case returnAfterBlocked = "return_after_blocked"
    case finishedFirst = "finished_first"
    case finishedWash = "finished_wash"
    case markBadge = "mark_badge"
    case notify
    case notifyBlocked = "notify_blocked"
    case notifyDone = "notify_done"
    case autoSwitch = "auto_switch"
    case showModel = "show_model"
    case showBranch = "show_branch"
    case showTask = "show_task"
    case showTaskActivity = "show_task_activity"
    case showTaskAge = "show_task_age"
    case showTaskBar = "show_task_bar"
    case showTaskList = "show_task_list"
    case offerStatusline = "offer_statusline"
    case tabStatus = "tab_status"
    case offerTabStatus = "offer_tab_status"
    case showAgents = "show_agents"
    case showShells = "show_shells"
    case expandShells = "expand_shells"
    case limitsFolded = "limits_folded"
    case activityCache = "activity_cache"
    case followTerminal = "follow_terminal"
    case tabColour = "tab_colour"
    case links
    case commitHeatmap = "commit_heatmap"
    case taskmaster
    case codexMemoryNote = "codex_memory_note"
}

/// A setting that is a whole number, within the range the Mac clamps it to.
public enum PanelWholeNumber: String, CaseIterable, Sendable {
    case contextThreshold = "context_threshold"
    case cpuThreshold = "cpu_threshold"
    case taskmasterSureness = "taskmaster_sureness"
    case taskmasterWait = "taskmaster_wait"

    public var range: ClosedRange<Int> {
        switch self {
        case .contextThreshold: 0...100
        case .cpuThreshold: 25...1600
        case .taskmasterSureness: 60...95
        case .taskmasterWait: 0...120
        }
    }
}

/// A setting that is a number with a fraction, within the range the Mac clamps it to.
public enum PanelNumber: String, CaseIterable, Sendable {
    case volume
    case memoryThreshold = "memory_threshold"
    case diskThreshold = "disk_threshold"
    case lowDiskThreshold = "low_disk_threshold"
    case uiScale = "ui_scale"

    public var range: ClosedRange<Double> {
        switch self {
        case .volume: 0...1
        case .memoryThreshold: 0.5...32
        case .diskThreshold: 1...50
        case .lowDiskThreshold: 10...200
        case .uiScale: 0.8...1.6
        }
    }
}

/// A setting that is a list of names: the cards' hand order, and the settings cards kept folded.
public enum PanelNameList: String, CaseIterable, Sendable {
    case handOrder = "hand_order"
    case sheetFolds = "sheet_folds"
}

public enum PanelOrder: String, CaseIterable, Sendable {
    case terminal, name, attention, hand
}

public enum PanelProviderMarkStyle: String, CaseIterable, Sendable {
    case tag, corner, groups, off
}

public enum PanelShellFont: String, CaseIterable, Sendable {
    case system, mono, terminal
}

public enum PanelCardStyle: String, CaseIterable, Sendable {
    case cards, hairlines, air, inset, outlines, serenity
}

public enum PanelCardAnatomy: String, CaseIterable, Sendable {
    case task, name
}

public enum PanelHistoryTab: String, CaseIterable, Sendable {
    case sessions, activity
}

/// Where a Claude Code card offers its project's slash commands: nowhere, its menu, its face, or both.
public enum PanelProjectCommandsPlace: String, CaseIterable, Sendable {
    case off, menu, card, both
}

/// The model the taskmaster asks about a recommended answer.
public enum PanelTaskmasterModel: String, CaseIterable, Sendable {
    case opus, fable, sonnet, haiku
}

/// One setting and its value, as a save carries it and as the Mac's answer gives it back.
public enum PanelSetting: Equatable, Sendable {
    case toggle(PanelToggle, Bool)
    case wholeNumber(PanelWholeNumber, Int)
    case number(PanelNumber, Double)
    case names(PanelNameList, [String])
    case order(PanelOrder)
    case providerMark(PanelProviderMarkStyle)
    case shellFont(PanelShellFont)
    case cardStyle(PanelCardStyle)
    case cardAnatomy(PanelCardAnatomy)
    case historyTab(PanelHistoryTab)
    case projectCommands(PanelProjectCommandsPlace)
    case taskmasterModel(PanelTaskmasterModel)
    /// The owner's own words for the taskmaster, empty for none.
    case taskmasterPrompt(String)

    /// The settings file's key for it.
    public var key: String {
        switch self {
        case let .toggle(toggle, _): toggle.rawValue
        case let .wholeNumber(number, _): number.rawValue
        case let .number(number, _): number.rawValue
        case let .names(list, _): list.rawValue
        case .order: "order"
        case .providerMark: "provider_mark"
        case .shellFont: "shell_font"
        case .cardStyle: "card_style"
        case .cardAnatomy: "card_anatomy"
        case .historyTab: "history_tab"
        case .projectCommands: "project_commands"
        case .taskmasterModel: "taskmaster_model"
        case .taskmasterPrompt: Self.taskmasterPromptKey
        }
    }

    /// Its value as a save's body carries it.
    var json: JSONBody {
        switch self {
        case let .toggle(_, on): .flag(on)
        case let .wholeNumber(_, value): .whole(value)
        case let .number(_, value): .number(value)
        case let .names(_, names): .list(names.map(JSONBody.text))
        case let .order(order): .text(order.rawValue)
        case let .providerMark(mark): .text(mark.rawValue)
        case let .shellFont(font): .text(font.rawValue)
        case let .cardStyle(style): .text(style.rawValue)
        case let .cardAnatomy(anatomy): .text(anatomy.rawValue)
        case let .historyTab(tab): .text(tab.rawValue)
        case let .projectCommands(place): .text(place.rawValue)
        case let .taskmasterModel(model): .text(model.rawValue)
        case let .taskmasterPrompt(words): .text(words)
        }
    }

    /// The setting `key` names with the value the Mac sent for it, nil for a key no device may save, and
    /// UnreadableSetting for a value of another type, out of range or a choice this app does not know.
    init?(key: String, json value: Any) throws(UnreadableSetting) {
        func refused() -> UnreadableSetting { UnreadableSetting() }
        if let toggle = PanelToggle(rawValue: key) {
            guard let on = strictBool(value) else { throw refused() }
            self = .toggle(toggle, on)
        } else if let number = PanelWholeNumber(rawValue: key) {
            guard let whole = strictInt(value), number.range.contains(whole) else { throw refused() }
            self = .wholeNumber(number, whole)
        } else if let number = PanelNumber(rawValue: key) {
            guard let fraction = strictDouble(value), number.range.contains(fraction) else { throw refused() }
            self = .number(number, fraction)
        } else if let list = PanelNameList(rawValue: key) {
            guard let names = value as? [String] else { throw refused() }
            self = .names(list, names)
        } else {
            guard let text = value as? String else {
                if Self.textKeys.contains(key) { throw refused() }
                return nil
            }
            switch key {
            case "order": guard let order = PanelOrder(rawValue: text) else { throw refused() }; self = .order(order)
            case "provider_mark":
                guard let mark = PanelProviderMarkStyle(rawValue: text) else { throw refused() }
                self = .providerMark(mark)
            case "shell_font":
                guard let font = PanelShellFont(rawValue: text) else { throw refused() }
                self = .shellFont(font)
            case "card_style":
                guard let style = PanelCardStyle(rawValue: text) else { throw refused() }
                self = .cardStyle(style)
            case "card_anatomy":
                guard let anatomy = PanelCardAnatomy(rawValue: text) else { throw refused() }
                self = .cardAnatomy(anatomy)
            case "history_tab":
                guard let tab = PanelHistoryTab(rawValue: text) else { throw refused() }
                self = .historyTab(tab)
            case "taskmaster_model":
                guard let model = PanelTaskmasterModel(rawValue: text) else { throw refused() }
                self = .taskmasterModel(model)
            case "project_commands":
                guard let place = PanelProjectCommandsPlace(rawValue: text) else { throw refused() }
                self = .projectCommands(place)
            case Self.taskmasterPromptKey: self = .taskmasterPrompt(text)
            default: return nil
            }
        }
    }

    public static let taskmasterPromptKey = "taskmaster_prompt"

    /// The settings the Mac keeps as text: a choice by its word, and the owner's own words.
    private static let textKeys: Set<String> = [
        "order", "provider_mark", "shell_font", "card_style", "card_anatomy", "history_tab", "project_commands",
        "taskmaster_model", taskmasterPromptKey,
    ]

    /// The key of every setting a device may save.
    static let keys: Set<String> = Set(PanelToggle.allCases.map(\.rawValue) + PanelWholeNumber.allCases.map(\.rawValue)
        + PanelNumber.allCases.map(\.rawValue) + PanelNameList.allCases.map(\.rawValue)).union(textKeys)

    /// The value the Mac keeps for it: a number outside its range at the nearer end of the range, as the Mac's
    /// settings clamp a save (sidebar.py's _clean). A NaN lands at the top, as it does there.
    var clamped: PanelSetting {
        switch self {
        case let .wholeNumber(number, value):
            .wholeNumber(number, Swift.max(number.range.lowerBound, Swift.min(number.range.upperBound, value)))
        case let .number(number, value):
            .number(number, Swift.max(number.range.lowerBound, Swift.min(number.range.upperBound, value)))
        default: self
        }
    }
}

/// A value of a setting a device may save that this app cannot read.
struct UnreadableSetting: Error {}

/// The settings the Mac answered with, by key: each one a device may save. The Mac's answer also carries
/// `phone_access`, `taskmaster_left` and possibly keys from a later version. Those stay out of the editable values.
public struct PanelSettings: Equatable, Sendable {
    public let values: [String: PanelSetting]
    /// The settings a device may save that this app cannot read, sorted: a later Mac's choice or range, or a setting
    /// the Mac's version does not have.
    public let unread: [String]
}

// JSONSerialization reads a JSON true as an NSNumber that also casts to 1 and 1.0, and a 1 as one that casts to true:
// these tell them apart by the number's own type.
func strictBool(_ value: Any) -> Bool? {
    guard let number = value as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() else { return nil }
    return number.boolValue
}

func strictInt(_ value: Any) -> Int? {
    guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
          !CFNumberIsFloatType(number) else { return nil }
    return number.intValue
}

func strictDouble(_ value: Any) -> Double? {
    guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }
    return number.doubleValue
}
