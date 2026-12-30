// ABOUTME: Speaks English and transcribes one answer at a time on this device.
// ABOUTME: Each listen owns its microphone, analyzer and callbacks. Closing gives the audio session back.
import AVFAudio
import Foundation
import Speech
import os

@available(iOS 26.4, *)
@MainActor
final class SpokenSound: VoiceSound {
    private static let log = Logger(subsystem: "agents-sidebar.phone", category: "voice")
    private var speaker: Speaker?
    private var listening: Listening?
    private var observers: [NSObjectProtocol] = []
    private var active = false
    var interrupted: (() -> Void)?
    var level: Float { listening?.level ?? 0 }

    static func transcriber() -> SpeechTranscriber {
        SpeechTranscriber(locale: Locale(identifier: "en_US"), preset: .progressiveTranscription)
    }

    func open() throws {
        guard !active else { return }
        guard AVAudioApplication.shared.recordPermission == .granted else { throw SoundProblem.notAllowed }
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker])
        try session.setActive(true)
        active = true
        let center = NotificationCenter.default
        for name in [AVAudioSession.interruptionNotification, AVAudioSession.mediaServicesWereResetNotification,
                     AVAudioSession.routeChangeNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] note in
                guard SpokenSound.interrupts(note) else { return }
                // The observer runs on the main queue. No notification crosses the actor boundary.
                MainActor.assumeIsolated { self?.interrupt() }
            })
        }
    }

    nonisolated private static func interrupts(_ note: Notification) -> Bool {
        if note.name == AVAudioSession.interruptionNotification {
            guard let raw = note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt else { return false }
            return AVAudioSession.InterruptionType(rawValue: raw) == .began
        }
        if note.name == AVAudioSession.routeChangeNotification {
            guard let raw = note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt,
                  AVAudioSession.RouteChangeReason(rawValue: raw) == .oldDeviceUnavailable,
                  let previous = note.userInfo?[AVAudioSessionRouteChangePreviousRouteKey] as? AVAudioSessionRouteDescription
            else { return false }
            let inputs = Set(AVAudioSession.sharedInstance().currentRoute.inputs.map(\.uid))
            return previous.inputs.contains(where: { !inputs.contains($0.uid) })
        }
        return note.name == AVAudioSession.mediaServicesWereResetNotification
    }

    private func interrupt() {
        guard active else { return }
        close()
        interrupted?()
    }

    func close() {
        guard active else { return }
        active = false
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
        observers.removeAll()
        stopSpeaking()
        stopListening()
        do {
            try AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        } catch {
            Self.log.error("\((error as NSError).code, privacy: .public)")
        }
    }

    func say(_ line: String, reading: @escaping (Int) -> Void) async -> Bool {
        if line.isEmpty { return true }
        guard active, !Task.isCancelled else { return false }
        stopListening()
        stopSpeaking()
        let current = Speaker(reading: reading)
        speaker = current
        defer { if speaker === current { speaker = nil } }
        return await withTaskCancellationHandler {
            await current.say(line)
        } onCancel: {
            Task { @MainActor in current.stop() }
        }
    }

    func stopSpeaking() {
        speaker?.stop()
        speaker = nil
    }

    func listen(hearing: @escaping (String) -> Void) async throws -> String? {
        guard active, !Task.isCancelled else { return nil }
        stopSpeaking()
        stopListening()
        let current = Listening(hearing: hearing)
        listening = current
        defer { if listening === current { listening = nil } }
        return try await withTaskCancellationHandler {
            try await current.listen()
        } onCancel: {
            Task { @MainActor in current.stop() }
        }
    }

    func stopListening() {
        listening?.stop()
        listening = nil
    }
}

@available(iOS 26.4, *)
@MainActor
private final class Speaker: NSObject, AVSpeechSynthesizerDelegate {
    private let synthesizer = AVSpeechSynthesizer()
    private let reading: (Int) -> Void
    private var ended: CheckedContinuation<Bool, Never>?

    init(reading: @escaping (Int) -> Void) {
        self.reading = reading
        super.init()
        synthesizer.delegate = self
    }

    func say(_ words: String) async -> Bool {
        guard !Task.isCancelled else { return false }
        let whole: Bool = await withCheckedContinuation { continuation in
            ended = continuation
            let utterance = AVSpeechUtterance(string: words)
            utterance.voice = AVSpeechSynthesisVoice(language: "en-US")
            synthesizer.speak(utterance)
        }
        return whole && !Task.isCancelled
    }

    func stop() {
        synthesizer.stopSpeaking(at: .immediate)
        end(false)
    }

    private func end(_ whole: Bool) {
        ended?.resume(returning: whole)
        ended = nil
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, willSpeakRangeOfSpeechString range: NSRange,
                                       utterance: AVSpeechUtterance) {
        Task { @MainActor in
            if ended != nil { reading(range.location) }
        }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in end(true) }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        Task { @MainActor in end(false) }
    }
}

@available(iOS 26.4, *)
@MainActor
private final class Listening {
    private let microphone = Microphone()
    private let hearing: (String) -> Void
    private var kept = ""
    private var standing = ""
    private var changed: ContinuousClock.Instant?
    private var stopped = false
    private var analyzer: SpeechAnalyzer?
    private var cancelling: Task<Void, Never>?
    private var reading: Task<Void, Never>?
    private var failure: (any Error)?
    var level: Float { microphone.level }

    init(hearing: @escaping (String) -> Void) {
        self.hearing = hearing
    }

    func stop() {
        guard !stopped else { return }
        stopped = true
        microphone.stop()
        reading?.cancel()
        if let analyzer { cancelling = Task { await analyzer.cancelAndFinishNow() } }
    }

    func listen() async throws -> String? {
        let transcriber = SpokenSound.transcriber()
        let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber])
        guard !stopped, !Task.isCancelled else { return nil }
        guard let format else { throw SoundProblem.noFormat }
        let analyzer = SpeechAnalyzer(modules: [transcriber],
                                      options: .init(priority: .userInitiated, modelRetention: .processLifetime))
        self.analyzer = analyzer
        let reading = Task { @MainActor in
            do {
                for try await result in transcriber.results {
                    guard !stopped, !Task.isCancelled else { return }
                    take(String(result.text.characters), final: result.isFinal)
                }
            } catch {
                failure = error
            }
        }
        self.reading = reading
        defer {
            self.reading = nil
            self.analyzer = nil
        }
        do {
            let input = try microphone.start(as: format)
            let started = ContinuousClock.now
            let silence = started + .seconds(8)
            let limit = started + .seconds(30)
            try await analyzer.start(inputSequence: input)
            while !stopped && failure == nil {
                let deadline = min(limit, changed.map { $0 + .milliseconds(1200) } ?? silence)
                let now = ContinuousClock.now
                if now >= deadline { break }
                try await Task.sleep(until: min(deadline, now + .milliseconds(50)), clock: .continuous)
            }
            microphone.stop()
            if let failure { throw failure }
            guard !stopped else { throw CancellationError() }
            try await analyzer.finalizeAndFinishThroughEndOfInput()
            await reading.value
            if let failure { throw failure }
            guard !stopped, !Task.isCancelled else {
                await cancelling?.value
                return nil
            }
            let words = (kept + standing).trimmingCharacters(in: .whitespacesAndNewlines)
            return words.isEmpty ? nil : words
        } catch {
            let cancelled = stopped || Task.isCancelled
            stop()
            await cancelling?.value
            await reading.value
            if cancelled { return nil }
            throw error
        }
    }

    private func take(_ text: String, final: Bool) {
        let before = kept + standing
        if final { (kept, standing) = (kept + text, "") } else { standing = text }
        let words = kept + standing
        guard words != before else { return }
        changed = words.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : .now
        hearing(words)
    }
}

@available(iOS 26.4, *)
private enum SoundProblem: LocalizedError {
    case noFormat, noMicrophone, notAllowed

    var errorDescription: String? {
        switch self {
        case .noFormat: "The speech model takes no sound on this device."
        case .noMicrophone: "No microphone answers."
        case .notAllowed: "Allow microphone access for Agents Sidebar in Settings."
        }
    }
}

@available(iOS 26.4, *)
@MainActor
private final class Microphone {
    private let engine = AVAudioEngine()
    private let peak = OSAllocatedUnfairLock(initialState: Float(0))
    private var feed: AsyncStream<AnalyzerInput>.Continuation?
    var level: Float { feed == nil ? 0 : peak.withLock { $0 } }

    func start(as format: AVAudioFormat) throws -> AsyncStream<AnalyzerInput> {
        let input = engine.inputNode
        let natural = input.outputFormat(forBus: 0)
        guard natural.sampleRate > 0, natural.channelCount > 0,
              let converter = AVAudioConverter(from: natural, to: format) else { throw SoundProblem.noMicrophone }
        let (stream, feed) = AsyncStream.makeStream(of: AnalyzerInput.self)
        self.feed = feed
        Self.tap(input, natural, converter, format, peak, feed)
        engine.prepare()
        try engine.start()
        return stream
    }

    func stop() {
        guard let feed else { return }
        self.feed = nil
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        feed.finish()
    }

    nonisolated private static func tap(_ input: AVAudioInputNode, _ natural: AVAudioFormat, _ converter: AVAudioConverter,
                                        _ format: AVAudioFormat, _ peak: OSAllocatedUnfairLock<Float>,
                                        _ feed: AsyncStream<AnalyzerInput>.Continuation) {
        let ratio = format.sampleRate / natural.sampleRate
        // Only this serial tap uses the converter.
        input.installTap(onBus: 0, bufferSize: 4096, format: natural) { buffer, _ in
            if let samples = buffer.floatChannelData?[0] {
                let loudest = (0..<Int(buffer.frameLength)).reduce(Float(0)) { max($0, abs(samples[$1])) }
                peak.withLock { $0 = min(1, loudest) }
            }
            let room = AVAudioFrameCount((Double(buffer.frameLength) * ratio).rounded(.up)) + 16
            guard let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: room) else { return }
            // Safe: convert calls the provider synchronously and the input belongs to this tap until it returns.
            nonisolated(unsafe) var given = false
            nonisolated(unsafe) let source = buffer
            var error: NSError?
            converter.convert(to: out, error: &error) { _, status in
                status.pointee = given ? .noDataNow : .haveData
                defer { given = true }
                return given ? nil : source
            }
            if error == nil, out.frameLength > 0 { feed.yield(AnalyzerInput(buffer: out)) }
        }
    }
}
