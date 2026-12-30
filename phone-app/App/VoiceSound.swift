// ABOUTME: Sound for one voice conversation. The caller opens it for speech and closes it to return the radio.
@available(iOS 26.4, *)
@MainActor
protocol VoiceSound: AnyObject {
    func open() throws
    func close()
    /// Each word's UTF-16 offset, then true only if the whole line was spoken.
    func say(_ line: String, reading: @escaping (Int) -> Void) async -> Bool
    func stopSpeaking()
    /// Nil for a stop or eight seconds of silence. Words stand for 1.2 seconds before the listen ends,
    /// or the words so far are returned after 30 seconds in all.
    func listen(hearing: @escaping (String) -> Void) async throws -> String?
    func stopListening()
    var level: Float { get }
    var interrupted: (() -> Void)? { get set }
}
