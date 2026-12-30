// ABOUTME: Matches one final utterance against the exact prompt the phone just spoke.
// ABOUTME: A shared run of words gives every matching choice in the Mac's order.
import Foundation

public enum Prompt: Equatable, Sendable {
    case choice(Asked), permission, confirmation
}

public enum Match: Equatable, Sendable {
    case picks([Int]), ambiguous([Int]), allow, deny, yes, no, none
    case `repeat`, skip, stop
}

public func match(_ heard: String, to prompt: Prompt) -> Match {
    match(heard, to: prompt, among: nil)
}

func match(_ heard: String, to prompt: Prompt, among choices: [Int]?) -> Match {
    let tokens = words(heard)
    let phrase = tokens.joined(separator: " ")
    switch phrase {
    case "repeat": return .repeat
    case "skip": return .skip
    case "stop": return .stop
    default: break
    }
    switch prompt {
    case .permission:
        var core = tokens
        if let first = core.first, ["yes", "ok", "okay", "please"].contains(first) { core.removeFirst() }
        if core.suffix(2).elementsEqual(["with", "it"]) {
            core.removeLast(2)
        } else if let last = core.last, ["it", "that", "please"].contains(last) {
            core.removeLast()
        }
        switch core.joined(separator: " ") {
        case "go ahead", "allow": return .allow
        case "decline", "deny", "refuse", "reject": return .deny
        default: return .none
        }
    case .confirmation:
        switch phrase {
        case "yes", "yeah", "yep", "yes send it": return .yes
        case "no", "nope", "dont": return .no
        default: return .none
        }
    case .choice(let asked):
        return asked.matchChoices(heard, phrase: phrase, among: choices)
    }
}

func confirmation(_ heard: String, after line: Line) -> Match {
    let answer = words(heard)
    guard !words(line.text).suffix(answer.count).elementsEqual(answer) else { return .none }
    return match(heard, to: .confirmation)
}

private func words(_ text: String) -> [String] {
    text.lowercased().filter { $0 != "'" && $0 != "’" }
        .split { !$0.isLetter && !$0.isNumber }.map(String.init)
}

private let cardinals = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]
private let ordinals = [
    "zeroth", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth",
]

private func significant(_ text: String) -> [String] {
    words(text).filter { !["a", "an", "the"].contains($0) }
}

func numberWord(_ n: Int) -> String {
    if cardinals.indices.contains(n) { return cardinals[n] }
    let formatter = NumberFormatter()
    formatter.locale = Locale(identifier: "en_US")
    formatter.numberStyle = .spellOut
    return formatter.string(from: NSNumber(value: n)) ?? String(n)
}

private func ordinal(_ word: String) -> String {
    if let index = cardinals.firstIndex(of: word) { return ordinals[index] }
    if word.hasSuffix("y") { return String(word.dropLast()) + "ieth" }
    return word + "th"
}

private enum LabelPass { case exact, whole, run }

private func labelWords(_ text: String, _ pass: LabelPass) -> [String] {
    // At the end of "Plan A" the letter names the plan. Inside "Write a test" it is an article.
    let tokens = words(text)
    return tokens.enumerated().compactMap { index, word in
        if let n = cardinals.firstIndex(of: word) { return String(n) }
        if pass == .exact { return word }
        if index + 1 < tokens.count && ["a", "an", "the"].contains(word) {
            // An empty token holds the article's place only when comparing whole labels.
            return pass == .whole ? "" : nil
        }
        return word.count > 2 && word.hasSuffix("s") && !word.hasSuffix("ss") ? String(word.dropLast()) : word
    }
}

private extension Asked {
    func number(_ text: String, among choices: [Int]) -> Int? {
        var tokens = significant(text)
        if tokens.first == "number" || tokens.first == "option" { tokens.removeFirst() }
        if tokens == ["last"] || tokens == ["last", "one"] { return choices.last }
        if tokens.count == 1, let word = tokens.first, let n = Int(word) { return n }
        // Recognize number words even when they name no available option, just like digits.
        for index in 0..<max(options.count, cardinals.count - 1) {
            let n = index + 1
            let cardinal = words(numberWord(n))
            if tokens == cardinal { return n }
            guard let last = cardinal.last else { continue }
            let order = Array(cardinal.dropLast()) + [ordinal(last)]
            let suffix = (11...13).contains(n % 100) ? "th" : [1: "st", 2: "nd", 3: "rd"][n % 10] ?? "th"
            let digits = [String(n) + suffix]
            if tokens == order || tokens == order + ["one"] || tokens == digits || tokens == digits + ["one"] {
                // Zero names no choice. A recognized ordinal outside the list must not match a label.
                return n <= choices.count ? choices[index] : 0
            }
        }
        return nil
    }

    func matchChoices(_ heard: String, phrase: String, among repeated: [Int]?) -> Match {
        let choices = repeated ?? options.indices.map { $0 + 1 }
        let homophones = ["to": 2, "too": 2, "for": 4, "won": 1]
        let numbered = homophones[phrase] ?? number(heard, among: choices)
        let labels = choices.filter { n in
            !["repeat", "skip", "stop"].contains(words(options[n - 1]).joined(separator: " "))
        }
        // Keep articles on the first pass: "A" and "Plan A" can both be labels.
        let exact = labelWords(heard, .exact)
        guard !exact.isEmpty else { return .none }
        let whole = labels.filter { labelWords(options[$0 - 1], .exact) == exact }
        // After "Which one?" only a bare number or ordinal takes precedence over an exact label.
        if repeated != nil, let n = numbered {
            let first = significant(heard).first
            let bare = first != "option" && first != "number" && homophones[phrase] == nil
            if bare || whole.isEmpty { return choices.contains(n) ? .picks([n]) : .none }
        }
        if !whole.isEmpty { return whole.count == 1 ? .picks(whole) : .ambiguous(whole) }
        let marked = labelWords(heard, .whole)
        let run = marked.filter { !$0.isEmpty }
        guard !run.isEmpty else { return .none }
        // Articles can change in place. Only the speaker may add them to an article-free label.
        let normalized = labels.filter { n in
            let label = labelWords(options[n - 1], .whole)
            return label == marked || label == run
        }
        if !normalized.isEmpty { return normalized.count == 1 ? .picks(normalized) : .ambiguous(normalized) }

        // A spoken number can also occur inside a different choice. Keep both in reading order.
        let fits = choices.filter { n in
            if n == numbered { return true }
            guard labels.contains(n) else { return false }
            let label = labelWords(options[n - 1], .run)
            return label.indices.contains { label[$0...].starts(with: run) }
        }
        if fits.count > 1 { return .ambiguous(fits) }
        if !fits.isEmpty { return .picks(fits) }
        if several, let picks = numbers(heard, among: choices) { return .picks(picks) }

        // The app reads a choice as "Two, use red", and its owner may say it back so. Every other reading comes first.
        var said = words(heard)
        if said.count > 2, ["option", "number"].contains(said[0]) { said.removeFirst() }
        guard said.count > 1, let n = homophones[said[0]] ?? Int(labelWords(said[0], .exact)[0]), labels.contains(n),
              labelWords(said.dropFirst().joined(separator: " "), .whole) == labelWords(options[n - 1], .whole)
        else { return .none }
        return .picks([n])
    }

    /// "One, two and four". Nil unless every part names another choice.
    func numbers(_ heard: String, among choices: [Int]) -> [Int]? {
        let parts = heard.lowercased()
            .replacingOccurrences(of: #"\s*,\s*(?:and\b)?|\band\b"#, with: ",", options: .regularExpression)
            .components(separatedBy: ",")
        guard parts.count > 1 else { return nil }
        var picks: [Int] = []
        for part in parts {
            guard let n = number(part, among: choices), choices.contains(n), !picks.contains(n) else { return nil }
            picks.append(n)
        }
        return picks
    }
}
