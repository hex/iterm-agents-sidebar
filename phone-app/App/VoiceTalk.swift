// ABOUTME: Runs one spoken conversation with the Mac: the sound and the two requests carry out what PhoneVoice asks for, and
// ABOUTME: each comes back to it as one event. Whoever drops a conversation gives the radio back.
import Foundation
import Observation
import PhoneVoice

@available(iOS 26.4, *)
@MainActor
@Observable
final class VoiceTalk {
    /// The two requests to the Mac.
    struct Mac {
        let waiting: @MainActor () async -> VoiceMac.Waits
        let send: @MainActor (Answer) async -> Delivery

        static let saved = Mac(waiting: VoiceMac.waiting, send: VoiceMac.send)
    }

    /// Where the conversation stands, which a screen draws.
    private(set) var state = Talk()
    @ObservationIgnored let sound: any VoiceSound
    @ObservationIgnored private let mac: Mac
    @ObservationIgnored private var asking: Task<Void, Never>?
    @ObservationIgnored private var speaking: Task<Void, Never>?
    @ObservationIgnored private var listening: Task<Void, Never>?

    /// One conversation: the next one takes a VoiceTalk and a sound of its own, so nothing late reaches it.
    init(sound: any VoiceSound, mac: Mac = .saved) {
        self.sound = sound
        self.mac = mac
        // The sound does not say whether a call or Siri took the audio, and the conversation ends the same.
        sound.interrupted = { [weak self] in self?.handle(.cutOff(.call)) }
    }

    isolated deinit { sound.close() }

    /// A conversation with the paired Mac, over this device's microphone and speaker.
    static func onThisDevice() -> VoiceTalk {
        #if targetEnvironment(simulator)
        if let posed = VoiceCapture.fromLaunch() { return posed }
        if ProcessInfo.processInfo.arguments.contains("-typedVoice") { return VoiceTalk(sound: TypedSound()) }
        #endif
        return VoiceTalk(sound: SpokenSound())
    }

    func begin() { handle(.begin) }

    func press(_ button: Button) { handle(.button(button)) }

    func tap(_ tap: Tap) { handle(.tap(tap)) }

    /// Ends the conversation, whatever it was doing. An answer already on its way still arrives.
    func end(_ cut: CutOff) { handle(.cutOff(cut)) }

    private func handle(_ event: Event) { carryOut(state.handle(event)) }

    private func carryOut(_ steps: [Talk.Step]) {
        for step in steps {
            switch step {
            case .ask: ask()
            case .send(let answer):
                Task { [weak self, mac] in
                    let delivery = await mac.send(answer)
                    self?.handle(.answered(delivery))
                }
            case .open:
                do {
                    try sound.open()
                } catch {
                    return carryOut(state.broke("The microphone did not open. \(error.localizedDescription)"))
                }
            case .close:
                stop(&speaking)
                stop(&listening)
                stop(&asking)
                sound.close()
            case .say(let n, let line): say(n, line)
            case .stopSpeaking:
                stop(&speaking)
                sound.stopSpeaking()
            case .listen(let n): listen(n)
            case .stopListening:
                stop(&listening)
                sound.stopListening()
            }
        }
    }

    /// A task that did not start yet must not start its sound after the stop.
    private func stop(_ task: inout Task<Void, Never>?) {
        task?.cancel()
        task = nil
    }

    private func ask() {
        asking = Task { [weak self, mac] in
            let event: Event = switch await mac.waiting() {
            case .arrived(let waits): .arrived(waits)
            case .unreachable: .unreachable
            case .notSetUp: .notSetUp
            }
            self?.handle(event)
        }
    }

    private func say(_ n: Int, _ line: String) {
        speaking = Task { [weak self, sound] in
            _ = await sound.say(line) { self?.state.reads(n, at: $0) }
            self?.handle(.speechEnded(n))
        }
    }

    private func listen(_ n: Int) {
        listening = Task { [weak self, sound] in
            do {
                let words = try await sound.listen { self?.handle(.heard(n, $0, final: false)) }
                self?.handle(words.map { .heard(n, $0, final: true) } ?? .silence(n))
            } catch {
                guard let self else { return }
                carryOut(state.broke("Listening failed. \(error.localizedDescription)", listen: n))
            }
        }
    }
}
