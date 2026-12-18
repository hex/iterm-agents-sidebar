// ABOUTME: The text and marks the Mac returned for an answered camera shot, in the order the camera shows them.
// ABOUTME: The cut flag tells the camera when the Mac kept only the start of the answer.

public struct ShotReply: Equatable, Sendable {
    public let text: String
    public let cut: Bool
    public let marks: [ShotMark]
}
