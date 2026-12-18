// ABOUTME: A camera shot's Mac-made name, shared by the upload, strip and answer.
// ABOUTME: PanelResult keeps a retained name with the refusal because the path may already be in the prompt.

/// The gateway's photo name, exactly twenty lowercase ASCII letters followed by .jpg.
public struct ShotName: Hashable, Sendable {
    public let text: String

    public init?(_ text: String) {
        guard text.utf8.count == 24, text.hasSuffix(".jpg"),
              text.utf8.prefix(20).allSatisfy({ (97...122).contains($0) }) else { return nil }
        self.text = text
    }
}
