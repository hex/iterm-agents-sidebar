// ABOUTME: The parts of a panel request the Mac refuses (an empty session id or prompt) or takes as a no-op (an option
// ABOUTME: below 1, no ticks, a save of nothing): a session id, a prompt, an option, ticks and a save, each a failable init.
import Foundation

/// The identity of one offer of closed windows, as layout.IDENTITY accepts it.
public struct PanelWindowOfferID: Hashable, Sendable {
    public let text: String

    public init?(_ text: String) {
        guard text.utf8.count == 64, text.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) })
        else { return nil }
        self.text = text
    }
}

/// A card's session id as the frame names it. The Mac refuses an empty one (400 "unknown verb").
public struct PanelSessionID: Hashable, Sendable {
    public let text: String

    public init?(_ text: String) {
        guard !text.isEmpty else { return nil }
        self.text = text
    }
}

/// The empty message asks the Mac to submit the photo alone.
public struct PhotoWords: Equatable, Sendable {
    public static let limit = 500
    public static let empty = PhotoWords("")!
    public let text: String

    public init?(_ text: String) {
        guard text.count <= Self.limit, text.utf8.count <= 2000,
              text.unicodeScalars.first != "/",
              !text.unicodeScalars.contains(where: { $0.value < 32 || (127...159).contains($0.value) })
        else { return nil }
        self.text = text
    }
}

/// Text meant as an agent's next input. The Mac refuses an empty one (400 "a prompt needs its text").
public struct PanelPrompt: Hashable, Sendable {
    public let text: String

    public init?(_ text: String) {
        guard !text.isEmpty else { return nil }
        self.text = text
    }
}

/// An option of the question a card shows, numbered from 1 as the card numbers them. The Mac types nothing for one below
/// 1 and answers 200.
public struct PanelOption: Hashable, Sendable {
    public let number: Int

    public init?(_ number: Int) {
        guard number >= 1 else { return nil }
        self.number = number
    }
}

/// The ticked options of a multi-select question: at least one, each numbered from 1, in order. The Mac types nothing
/// for no ticks or a tick below 1 and answers 200.
public struct PanelTicks: Hashable, Sendable {
    public let numbers: [Int]

    public init?(_ numbers: Set<Int>) {
        guard !numbers.isEmpty, numbers.allSatisfy({ $0 >= 1 }) else { return nil }
        self.numbers = numbers.sorted()
    }
}

/// The settings a save names: at least one, each key once. A save of nothing changes no setting, though the Mac still
/// writes its sheet back, and answers 200 with the sheet; a key named twice has no JSON body that says both.
public struct PanelSettingsChange: Equatable, Sendable {
    public let settings: [PanelSetting]

    public init?(_ settings: [PanelSetting]) {
        guard !settings.isEmpty, Set(settings.map(\.key)).count == settings.count else { return nil }
        self.settings = settings
    }
}
