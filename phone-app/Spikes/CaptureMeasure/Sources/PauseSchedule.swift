// ABOUTME: Decision 13's pause for the capture mode: when the stream stops and when the same stream starts again.
// ABOUTME: Pure, so HelperCheck checks the schedule's rules without ScreenCaptureKit.

/// The design's helper pauses a capture by stopping its SCStream and resumes it by starting the same stream again
/// (decision 13): `capture` calls stopCapture `pauseAt` seconds into the interval and startCapture at `resumeAt`, on
/// the clock the frames' `t` is on, without reading the window again.
struct PauseSchedule {
    let pauseAt: Double
    let resumeAt: Double

    /// No schedule without either time; a usage error for one without the other, a resume not after the pause, or a
    /// resume at or after the interval's end, where no frame is counted.
    static func parse(pauseAt: Double?, resumeAt: Double?, seconds: Int) throws -> PauseSchedule? {
        switch (pauseAt, resumeAt) {
        case (nil, nil):
            return nil
        case let (pauseAt?, resumeAt?):
            guard resumeAt > pauseAt else { throw UsageError("--resume-at \(resumeAt) must come after --pause-at \(pauseAt)") }
            guard resumeAt < Double(seconds) else {
                throw UsageError("--resume-at \(resumeAt) must fall inside the \(seconds) s interval")
            }
            return PauseSchedule(pauseAt: pauseAt, resumeAt: resumeAt)
        default:
            throw UsageError("--pause-at and --resume-at go together")
        }
    }
}
