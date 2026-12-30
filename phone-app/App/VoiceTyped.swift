// ABOUTME: Simulator builds only: a sound that speaks nothing and takes each answer from a text field, for the end-to-end run.
#if targetEnvironment(simulator)
import Observation
import SwiftUI

/// The field is the microphone: what is typed is heard as it stands, and Return ends the listen. An empty Return is silence.
@available(iOS 26.4, *)
@MainActor
@Observable
final class TypedSound: VoiceSound {
    /// Every line of the conversation, which a test reads in place of hearing them.
    private(set) var said: [String] = []
    private(set) var listens = false
    @ObservationIgnored private var active = false
    /// The line being said, by its count. A stop or the next line ends it.
    @ObservationIgnored private var line = 0
    @ObservationIgnored private var answer: CheckedContinuation<String?, Never>?
    @ObservationIgnored private var hearing: ((String) -> Void)?
    @ObservationIgnored var interrupted: (() -> Void)?
    var level: Float { 0 }

    func open() throws { active = true }

    func close() {
        active = false
        stopSpeaking()
        stopListening()
    }

    func say(_ words: String, reading: @escaping (Int) -> Void) async -> Bool {
        guard active, !Task.isCancelled else { return false }
        stopListening()
        line += 1
        let current = line
        said.append(words)
        var starts: [Int] = []
        words.enumerateSubstrings(in: words.startIndex..., options: .byWords) { _, range, _, _ in
            starts.append(words.utf16.distance(from: words.startIndex, to: range.lowerBound))
        }
        for start in starts {
            guard line == current else { return false }
            reading(start)
            do { try await Task.sleep(for: .milliseconds(30)) } catch { return false }
        }
        return line == current
    }

    func stopSpeaking() { line += 1 }

    func listen(hearing: @escaping (String) -> Void) async throws -> String? {
        guard active, !Task.isCancelled else { return nil }
        stopSpeaking()
        stopListening()
        self.hearing = hearing
        listens = true
        return await withCheckedContinuation { answer = $0 }
    }

    func stopListening() { finish(nil) }

    func hears(_ words: String) { hearing?(words) }

    func finish(_ words: String?) {
        listens = false
        hearing = nil
        answer?.resume(returning: words)
        answer = nil
    }
}

@available(iOS 26.4, *)
struct TypedAnswer: View {
    let sound: TypedSound
    @State private var words = ""

    var body: some View {
        VStack(spacing: 4) {
            Text(verbatim: sound.said.last ?? "").font(.caption2).lineLimit(2)
                .accessibilityLabel(sound.said.joined(separator: "\n"))
                .accessibilityIdentifier("voice.said")
            TextField("Typed answer", text: $words)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .textFieldStyle(.roundedBorder)
                .disabled(!sound.listens)
                .onChange(of: words) { if sound.listens { sound.hears(words) } }
                .onSubmit {
                    sound.finish(words.isEmpty ? nil : words)
                    words = ""
                }
                .accessibilityIdentifier("voice.typed")
        }
    }
}
#endif
