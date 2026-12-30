// ABOUTME: Orders microphone access, the on-device English model and the voice registration.
// ABOUTME: An unlock checks the prerequisites without prompting or starting a download.
import AVFAudio
import Foundation
import Observation
import PhonePairing
import Speech

@MainActor
@Observable
final class VoiceSwitch {
    enum State: Equatable {
        case off
        case working(to: Bool)
        case downloading(Double)
        case on
        case refused(String, on: Bool, opensSettings: Bool)
    }

    private static let savedKey = "answer-by-voice"
    private static let removalKey = "answer-by-voice-removal-pending"
    private static let pendingWords = "Voice is off here. The Mac hasn't confirmed removal and may still list this device. "
        + "We'll try again each time you unlock the app."
    private static var removalPending: Bool {
        get { UserDefaults.standard.bool(forKey: removalKey) }
        set {
            if newValue { UserDefaults.standard.set(true, forKey: removalKey) }
            else { UserDefaults.standard.removeObject(forKey: removalKey) }
        }
    }

    /// A locked launch has no panel. A key alone does not mean setup finished.
    static var enabled: Bool { UserDefaults.standard.bool(forKey: savedKey) }
    private(set) var state: State
    @ObservationIgnored private let panel: PanelSession
    @ObservationIgnored private var last: Task<Void, Never>?
    /// Why the switch refused, without the words on a removal that waits. A removal that lands later leaves it standing.
    @ObservationIgnored private var why = (words: "", settings: false)

    init(panel: PanelSession) {
        self.panel = panel
        state = Self.enabled ? .on : .off
        if !Self.enabled && Self.removalPending {
            state = .refused(Self.pendingWords, on: false, opensSettings: false)
        }
    }

    var isOn: Bool {
        switch state {
        case .off, .downloading: false
        case .on: true
        case .refused(_, let on, _): on
        case .working: Self.enabled
        }
    }

    var isWorking: Bool {
        switch state {
        case .working, .downloading: true
        default: false
        }
    }

    func turn(_ on: Bool) {
        guard #available(iOS 26.4, *), !isWorking, on != isOn else { return }
        state = .working(to: on)
        next { voice in
            if on { await voice.register(settingUp: true) } else { await voice.remove() }
        }
    }

    func registerAgain() {
        guard #available(iOS 26.4, *) else { return }
        next { voice in
            if voice.isOn { await voice.register(settingUp: false) }
            else if Self.removalPending { await voice.remove(retrying: true) }
        }
    }

    func paired() {
        next { voice in
            if Self.removalPending && !voice.isOn { voice.state = .off }
            Self.removalPending = false
            do {
                try VoiceKeys.remove()
            } catch {
                voice.refuse("The previous pairing's voice key could not be removed.", on: false)
            }
        }
    }

    /// The Mac must see an earlier registration finish before a subsequent removal.
    private func next(_ work: @escaping @MainActor (VoiceSwitch) async -> Void) {
        let before = last
        last = Task {
            await before?.value
            await work(self)
        }
    }

    @available(iOS 26.4, *)
    private func speechProblem(settingUp: Bool) async -> (words: String, settings: Bool)? {
        #if targetEnvironment(simulator)
        if ProcessInfo.processInfo.arguments.contains("-typedVoice") { return nil }
        #endif
        guard SpeechTranscriber.isAvailable else {
            return ("This device doesn't support on-device speech transcription.", false)
        }
        // SpeechTranscriber runs locally without the speech recognition permission.
        let allowed = if settingUp { await AVAudioApplication.requestRecordPermission() }
                      else { AVAudioApplication.shared.recordPermission == .granted }
        guard allowed else {
            return ("Allow microphone access for Agents Sidebar in Settings.", true)
        }
        let module = SpokenSound.transcriber()
        if settingUp {
            do {
                if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) {
                    let progress = request.progress
                    state = .downloading(0)
                    let reporting = Task {
                        while !Task.isCancelled {
                            state = .downloading(min(1, max(0, progress.fractionCompleted)))
                            do { try await Task.sleep(for: .milliseconds(200)) } catch { return }
                        }
                    }
                    defer { reporting.cancel() }
                    try await request.downloadAndInstall()
                }
            } catch {
                return ("The English speech model could not be downloaded.", false)
            }
        }
        guard await AssetInventory.status(forModules: [module]) == .installed else {
            return ("The English speech model is missing. Turn on Answer by voice to download it.", false)
        }
        return nil
    }

    @available(iOS 26.4, *)
    private func register(settingUp: Bool) async {
        state = .working(to: true)
        if let problem = await speechProblem(settingUp: settingUp) {
            if settingUp { refuse(problem.words, on: false, settings: problem.settings) }
            else { await remove(reason: problem.words, settings: problem.settings) }
            return
        }
        state = .working(to: true)
        let certificate: PhoneCertificate
        do {
            certificate = settingUp ? try VoiceKeys.replace() : try VoiceKeys.prepare()
        } catch {
            let reason = "The voice key could not be prepared."
            if settingUp { finishOff(reason: reason) }
            else { await remove(reason: reason) }
            return
        }
        // A first registration can land even if the app exits before its reply.
        let alreadyPending = Self.removalPending
        if settingUp { Self.removalPending = true }
        do {
            let result = try await panel.send(.registerVoice(certificate))
            guard case .answered = result else {
                let reason = words(result, action: "Voice registration")
                guard settingUp else {
                    refuse(reason, on: true)
                    return
                }
                switch result {
                case .refused, .notSent:
                    Self.removalPending = alreadyPending
                    finishOff(reason: reason)
                default:
                    await remove(reason: reason)
                }
                return
            }
            settle(.on)
            Self.removalPending = false
        } catch {
            let reason = "Voice registration failed. \(error.localizedDescription)"
            if settingUp { await remove(reason: reason) }
            else { refuse(reason, on: true) }
        }
    }

    private func remove(reason: String? = nil, settings: Bool = false, retrying: Bool = false) async {
        if !retrying { state = .working(to: false) }
        Self.removalPending = true
        // A retry needs only the panel identity. The voice key can go even if the Mac is away.
        if let result = try? await panel.send(.removeVoice), case .answered = result {
            Self.removalPending = false
        }
        finishOff(reason: reason, settings: settings, retrying: retrying)
    }

    private func finishOff(reason: String?, settings: Bool = false, retrying: Bool = false) {
        var keyStays = false
        do {
            try VoiceKeys.remove()
        } catch {
            keyStays = true
        }
        // A turn-on queued behind this retry already owns the switch.
        if retrying && state == .working(to: true) { return }
        let why = retrying ? self.why : (words: reason ?? "", settings: settings)
        if why.words.isEmpty && !keyStays && !Self.removalPending { settle(.off) }
        else { refuse(why.words, on: false, settings: why.settings, keyStays: keyStays) }
    }

    private func words(_ result: PanelResult<PanelDone>, action: String) -> String {
        if case .refused(.declined(let reason)) = result { return reason }
        return PanelOutcome.of(result, action: action).text
    }

    private func sentences(_ parts: [String]) -> String {
        var text = ""
        for part in parts {
            let words = part.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !words.isEmpty else { continue }
            if let last = text.last { text += ".!?".contains(last) ? " " : ". " }
            text += words
        }
        return text
    }

    private func refuse(_ words: String, on: Bool, settings: Bool = false, keyStays: Bool = false) {
        why = (words, settings)
        let key = keyStays ? "This device could not remove its voice key." : ""
        let pending = !on && Self.removalPending ? Self.pendingWords : ""
        let message = sentences([words, key, pending])
        settle(.refused(message, on: on, opensSettings: settings))
    }

    private func settle(_ state: State) {
        self.state = state
        UserDefaults.standard.set(isOn, forKey: Self.savedKey)
    }
}
