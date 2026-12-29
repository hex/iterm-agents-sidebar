// ABOUTME: What fills a session's context window, read from the Mac's answer: the categories counted in it with the items
// ABOUTME: inside them, those loaded only on use, and the part kept free for compaction.
import Foundation

/// What a context read gave: `context_usage.parse`'s used and window token counts, its categories and their items.
public struct PanelContextBreakdown: Equatable, Sendable {
    public struct Item: Equatable, Sendable {
        public let name: String
        /// How many tools a server brings; nil for anything else.
        public let tools: Int?
        /// Nil for one too small to estimate, which is under `below`.
        public let tokens: Int?
        public let below: Int?

        public init(name: String, tools: Int? = nil, tokens: Int?, below: Int? = nil) {
            self.name = name
            self.tools = tools
            self.tokens = tokens
            self.below = below
        }
    }

    /// The items of a category, the largest first, or why the Mac could not read their table.
    public enum Items: Equatable, Sendable {
        case listed([Item])
        case unreadable(String)
    }

    public struct Category: Equatable, Sendable {
        public let name: String
        public let tokens: Int
        /// Nil for a category /context lists nothing under.
        public let items: Items?
        /// The part of the bar it is drawn in.
        public var group: Group {
            switch name {
            case "Messages": .conversation
            case "Memory files": .memory
            case "Custom agents", "Skills": .agents
            default: .system
            }
        }

        public init(name: String, tokens: Int, items: Items? = nil) {
            self.name = name
            self.tokens = tokens
            self.items = items
        }
    }

    /// The parts of page.html's context bar, in its order.
    public enum Group: String, CaseIterable, Sendable {
        case conversation = "Conversation", system = "System & tools", memory = "Memory", agents = "Agents & skills"
    }

    /// The bar's parts, each with what its categories hold.
    public var groups: [(group: Group, tokens: Int)] {
        Group.allCases.map { group in (group, loaded.filter { $0.group == group }.reduce(0) { $0 + $1.tokens }) }
            .filter { $0.tokens > 0 }
    }

    public let used: Int
    public let window: Int
    /// What the used count is made of.
    public let loaded: [Category]
    /// What is loaded only when a tool is used, and so is not in the used count.
    public let onUse: [Category]
    public let keptFree: Int

    /// The Mac's breakdown; nil when it carries no whole used and window counts, or a category or an item without a name
    /// and a count.
    public init?(_ json: Data) {
        guard let fields = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any],
              let used = whole(fields["used"]), let window = whole(fields["window"]),
              let listed = fields["categories"] as? [[String: Any]] else { return nil }
        let tables = fields["items"] as? [String: Any] ?? [:]
        var loaded: [Category] = [], onUse: [Category] = [], keptFree = 0
        for category in listed {
            guard let name = category["name"] as? String, let tokens = whole(category["tokens"]) else { return nil }
            if name == "Free space" { continue }
            if name == "Compact buffer" {
                keptFree = tokens
                continue
            }
            var items: Items?
            if let table = Self.table[name].flatMap({ tables[$0] }) {
                guard let read = Self.items(table, of: name) else { return nil }
                items = read == .listed([]) ? nil : read
            }
            if name.hasSuffix(Self.deferred) {
                onUse.append(Category(name: String(name.dropLast(Self.deferred.count)), tokens: tokens, items: items))
            } else {
                loaded.append(Category(name: name, tokens: tokens, items: items))
            }
        }
        self.used = used
        self.window = window
        self.loaded = loaded
        self.onUse = onUse
        self.keptFree = keptFree
    }

    private static let deferred = " (deferred)"
    /// Which of /context's later tables lists a category's items, as page.html's CTX_ITEMS.
    private static let table = ["Custom agents": "Custom Agents", "Memory files": "Memory Files", "Skills": "Skills",
                                "MCP tools (deferred)": "MCP Tools"]

    /// A memory file by its path, MCP tools by the server that brings them, anything else by its own name.
    private static func items(_ table: Any, of category: String) -> Items? {
        if let refused = (table as? [String: Any])?["refused"] as? String { return .unreadable(refused) }
        guard let rows = table as? [[String: Any]] else { return nil }
        var items: [Item] = []
        for row in rows {
            guard let name = row["name"] as? String, let detail = row["detail"] as? String else { return nil }
            let tokens = whole(row["tokens"]), below = whole(row["below"])
            guard tokens != nil || below != nil else { return nil }
            switch category {
            case "Memory files": items.append(Item(name: PanelWords.atHome(detail), tokens: tokens, below: below))
            case "MCP tools (deferred)":
                if let i = items.firstIndex(where: { $0.name == detail }) {
                    items[i] = Item(name: detail, tools: (items[i].tools ?? 0) + 1, tokens: (items[i].tokens ?? 0) + (tokens ?? 0))
                } else {
                    items.append(Item(name: detail, tools: 1, tokens: tokens ?? 0))
                }
            default: items.append(Item(name: name, tokens: tokens, below: below))
            }
        }
        return .listed(items.enumerated().sorted {
            ($1.element.tokens ?? 0, $0.offset) < ($0.element.tokens ?? 0, $1.offset)
        }.map(\.element))
    }

}

extension [PanelContextBreakdown.Item] {
    /// The items a list shows, and one line for the rest: "12 more, 3.1k, 4 under 20 each".
    public func shown(_ count: (Int) -> String) -> (items: [PanelContextBreakdown.Item], rest: String?) {
        let most = 8
        guard self.count > most else { return (self, nil) }
        let rest = dropFirst(most)
        let counted = rest.compactMap(\.tokens), under = rest.filter { $0.tokens == nil }.compactMap(\.below)
        var words = ["\(rest.count) more"]
        if !counted.isEmpty { words.append(count(counted.reduce(0, +))) }
        if let below = under.first { words.append("\(under.count) under \(below) each") }
        return (Array(prefix(most)), words.joined(separator: ", "))
    }
}

/// A JSON number that is a whole count, never a boolean.
func whole(_ value: Any?) -> Int? {
    guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }
    return number as? Int
}
