// ABOUTME: The settings that offer a choice: each one's key, its options in page.html's words, and the setting a pick
// ABOUTME: saves.
import Foundation

/// A choice setting: its key, its options as page.html words them, and how a pick becomes a setting to save.
public enum PanelChoice: CaseIterable, Sendable {
    case cardStyle, cardAnatomy, shellFont, providerMark, order, projectCommands, taskmasterModel

    public var options: [(value: String, label: String)] {
        switch self {
        case .cardStyle: [("cards", "Cards"), ("hairlines", "Hairlines"), ("air", "Air"), ("inset", "Inset rules"),
                          ("outlines", "Outlines"), ("serenity", "Serenity")]
        case .cardAnatomy: [("task", "Task first"), ("name", "Name first")]
        case .shellFont: [("system", "System"), ("mono", "SF Mono"), ("terminal", "Terminal font")]
        case .providerMark: [("tag", "Tag by the name"), ("corner", "Icon in the corner"), ("groups", "Group by provider"),
                             ("off", "Off")]
        case .order: [("terminal", "Follow the terminals"), ("name", "By name"), ("attention", "By attention"),
                      ("hand", "By hand")]
        case .taskmasterModel: [("opus", "Opus"), ("fable", "Fable"), ("sonnet", "Sonnet"), ("haiku", "Haiku")]
        case .projectCommands: [("off", "Off"), ("menu", "In the card's menu"), ("card", "On the card"),
                                ("both", "Menu and card")]
        }
    }

    public var key: String {
        switch self {
        case .cardStyle: "card_style"
        case .cardAnatomy: "card_anatomy"
        case .shellFont: "shell_font"
        case .providerMark: "provider_mark"
        case .order: "order"
        case .projectCommands: "project_commands"
        case .taskmasterModel: "taskmaster_model"
        }
    }

    public func setting(_ value: String) -> PanelSetting? {
        switch self {
        case .cardStyle: PanelCardStyle(rawValue: value).map(PanelSetting.cardStyle)
        case .cardAnatomy: PanelCardAnatomy(rawValue: value).map(PanelSetting.cardAnatomy)
        case .shellFont: PanelShellFont(rawValue: value).map(PanelSetting.shellFont)
        case .providerMark: PanelProviderMarkStyle(rawValue: value).map(PanelSetting.providerMark)
        case .order: PanelOrder(rawValue: value).map(PanelSetting.order)
        case .taskmasterModel: PanelTaskmasterModel(rawValue: value).map(PanelSetting.taskmasterModel)
        case .projectCommands: PanelProjectCommandsPlace(rawValue: value).map(PanelSetting.projectCommands)
        }
    }

    public func value(_ setting: PanelSetting?) -> String? {
        switch setting {
        case let .cardStyle(style)?: style.rawValue
        case let .cardAnatomy(anatomy)?: anatomy.rawValue
        case let .shellFont(font)?: font.rawValue
        case let .providerMark(mark)?: mark.rawValue
        case let .order(order)?: order.rawValue
        case let .projectCommands(place)?: place.rawValue
        case let .taskmasterModel(model)?: model.rawValue
        default: nil
        }
    }
}
