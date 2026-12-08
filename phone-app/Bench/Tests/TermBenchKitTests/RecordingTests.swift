// ABOUTME: The committed recordings load whole and their paced replay hands over exactly the recorded bytes.
// ABOUTME: Ways it can fail: a stream that does not inflate, chunks that do not add up, a replay that drops or repeats bytes.
import Foundation
import Testing
@testable import TermBenchKit

let recordings = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .appendingPathComponent("../../Recordings").standardized

@Test func claudeRecordingHasEveryMark() throws {
    let recording = try Recording.load("claude", from: recordings)
    #expect(recording.cols == 60 && recording.rows == 32)
    #expect(recording.marks.map(\.name) == ["prompt", "menu", "multiline", "cleared", "streaming"])
    #expect(recording.marks.map(\.offset) == recording.marks.map(\.offset).sorted())
    #expect(recording.marks.last!.offset <= recording.bytes.count)
}

@Test func pacedReplayHandsOverExactlyTheBytesBetweenTwoMarks() throws {
    let recording = try Recording.load("claude", from: recordings)
    let start = recording.mark("cleared").offset, end = recording.mark("streaming").offset
    let replayed = recording.pacedChunks(from: start, to: end)
    #expect(replayed.flatMap { Array($0.bytes) } == Array(recording.bytes[start..<end]))
    #expect(replayed.map(\.atMilliseconds) == replayed.map(\.atMilliseconds).sorted())
}
