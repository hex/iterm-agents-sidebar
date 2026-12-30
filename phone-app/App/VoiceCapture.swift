// ABOUTME: Simulator builds only: a capture's spoken conversation, run by its own loop up to one moment and held there, with no
// ABOUTME: sound and no Mac.
#if targetEnvironment(simulator)
import Foundation
import PhoneVoice

/// Says and hears its lines at once until its answers are spent, then holds the next line or the next listen.
@available(iOS 26.4, *)
@MainActor
private final class PosedSound: VoiceSound {
    enum Hold {
        /// A line stands at its last word, after `lines` more were said.
        case speech(after: Int = 0)
        /// The listen stands with these words heard.
        case listen(String)
        /// The microphone does not open.
        case broken
    }

    private struct NoMicrophone: LocalizedError {
        let errorDescription: String? = "The capture has none."
    }

    private var answers: [String]
    private let hold: Hold
    /// The lines said since the answers were spent.
    private var spoken = 0
    private var held: CheckedContinuation<Void, Never>?
    var interrupted: (() -> Void)?
    /// As the drawings have the bars.
    var level: Float { 1 }

    init(answers: [String], hold: Hold) {
        self.answers = answers
        self.hold = hold
    }

    func open() throws { if case .broken = hold { throw NoMicrophone() } }

    func close() { release() }

    func say(_ line: String, reading: @escaping (Int) -> Void) async -> Bool {
        guard answers.isEmpty, case .speech(let lines) = hold else { return true }
        spoken += 1
        guard spoken > lines else { return true }
        let space = (line as NSString).range(of: " ", options: .backwards)
        reading(space.location == NSNotFound ? 0 : space.location + 1)
        await withCheckedContinuation { held = $0 }
        return false
    }

    func stopSpeaking() { release() }

    func listen(hearing: @escaping (String) -> Void) async throws -> String? {
        if !answers.isEmpty { return answers.removeFirst() }
        if case .listen(let words) = hold, !words.isEmpty { hearing(words) }
        await withCheckedContinuation { held = $0 }
        return nil
    }

    func stopListening() { release() }

    private func release() {
        held?.resume()
        held = nil
    }
}

/// CAPTURE_VOICE names the moment.
@available(iOS 26.4, *)
@MainActor
enum VoiceCapture {
    /// The conversation a capture launch holds at its moment; nil for any other launch.
    static func fromLaunch() -> VoiceTalk? {
        guard let name = ProcessInfo.processInfo.environment["CAPTURE_VOICE"] else { return nil }
        switch name {
        case "speaking": return talk([web, docs], [], .speech())
        case "listening": return talk([web, docs], [], .listen("Wait for the…"))
        case "confirm": return talk([web, docs], ["Wait for the tests"], .listen(""))
        case "sent": return talk([web, docs], ["Wait for the tests", "Yes"], .speech())
        case "notSent":
            return talk([web, docs], ["Wait for the tests", "Yes"], .speech(), .notSent("It was answered on the Mac."))
        case "unsure": return talk([web, docs], ["Wait for the tests", "Yes"], .speech(), .unknown)
        case "part": return talk([api, docs], [], .listen(""))
        case "skipped": return talk([web, docs], ["Pardon", "Pardon", "Pardon"], .speech())
        case "nobody": return talk([web, docs], ["Wait for the tests", "Yes", "Go ahead", "Yes"], .speech(after: 1))
        case "unreachable": return VoiceTalk(sound: PosedSound(answers: [], hold: .speech()),
                                             mac: .init(waiting: { .unreachable }, send: { _ in .unknown }))
        case "notSetUp": return VoiceTalk(sound: PosedSound(answers: [], hold: .speech()),
                                          mac: .init(waiting: { .notSetUp }, send: { _ in .unknown }))
        case "broken": return talk([web], [], .broken)
        case "long": return talk([long], [], .speech())
        case "several": return talk([set], ["Now", "Yes", "One and three"], .listen(""))
        case "which": return talk([long], ["The tests"], .listen(""))
        case "screen": return talk([pane, web], [], .speech())
        default: fatalError("CAPTURE_VOICE names no moment: \(name)")
        }
    }

    private static let web = choice("1", "web-shop", [("Merge now, or wait for the tests?", ["Merge now", "Wait for the tests"], false)])
    private static let docs = permission("2", "docs", "git push origin main", part: false)
    private static let api = permission(
        "3", "api", "rsync -a --delete build/ deploy@web-01:/srv/site/ && ssh deploy@web-01 'systemctl reload ngin…", part: true)
    private static let set = choice("4", "web-shop", [("When does it go out?", ["Now", "Tonight"], false),
                                                      ("Which regions get it first?", ["East", "South", "West"], true)])
    private static let long = choice("5", "web-shop", [(
        "The cart's price check fails on two of the nine browsers, and the release is due today. The fix touches the tax "
            + "table, which three other teams read. What should happen with the release?",
        ["Merge now", "Wait for the tests", "Merge behind a flag that stays off", "Run the tests again on those two browsers alone",
         "Take the tax table out of the change", "Ask the three teams", "Move the release to tomorrow", "Drop the change"], false)])
    private static let pane: [String: Any] = ["question": NSNull(), "session": "notes", "kind": "screen"]

    private static func choice(_ id: String, _ session: String, _ asked: [(String, [String], Bool)]) -> [String: Any] {
        ["question": String(repeating: id, count: 32), "session": session, "kind": "choice",
         "asked": asked.map { ["text": $0.0, "options": $0.1, "several": $0.2] as [String: Any] }]
    }

    private static func permission(_ id: String, _ session: String, _ text: String, part: Bool) -> [String: Any] {
        ["question": String(repeating: id, count: 32), "session": session, "kind": "permission", "part": part,
         "tool": "Bash", "reason": "", "text": text]
    }

    /// A Mac on which `waits` stand until they are answered, each answer ending as `delivery`.
    private static func talk(_ waits: [[String: Any]], _ answers: [String], _ hold: PosedSound.Hold,
                             _ delivery: Delivery = .sent) -> VoiceTalk {
        let standing: [Wait]
        do {
            standing = try Waiting(json: try JSONSerialization.data(withJSONObject: ["waiting": waits])).waiting
        } catch {
            fatalError("The capture's waits were refused: \(error)")
        }
        var answered: Set<String> = []
        return VoiceTalk(sound: PosedSound(answers: answers, hold: hold), mac: .init(
            waiting: { .arrived(standing.filter { !answered.contains($0.question ?? "") }) },
            send: { answer in
                answered.insert(answer.question)
                return delivery
            }))
    }
}
#endif
