// ABOUTME: Camera fields on a panel row, including old frames and entries the app cannot read.
// ABOUTME: A bad shot leaves the row and its other shots available to the phone.
import Foundation
import Testing
@testable import PhonePairing

private func cameraRow(_ fields: [String: Any]) throws -> PanelRow {
    let row = fields.merging(["session_id": "s", "depth": 0, "label": "Claude"]) { _, value in value }
    let bytes = try JSONSerialization.data(withJSONObject: ["groups": [["name": "AGENTS", "rows": [row]]]])
    guard case let .snapshot(frame) = try PanelEvent.decode("data: \(String(decoding: bytes, as: UTF8.self))\n\n") else {
        throw PanelEventRefusal.missingField("groups")
    }
    let group = try #require(frame.groups.first)
    #expect(group.unreadable.isEmpty)
    return try #require(group.rows.first)
}

@Test func cameraEntriesAreReadIndividuallyInFrameOrder() throws {
    let names = ["abcdefghijklmnopqrst.jpg", "bbbbbbbbbbbbbbbbbbbb.jpg", "cccccccccccccccccccc.jpg", "dddddddddddddddddddd.jpg"]
    let working: [String: Any] = ["photo": names[0], "state": "working", "at": 0, "reason": NSNull()]
    var entries: [Any] = [working, NSNull(), 1, [:] as [String: String]]
    for (field, value) in [("photo", "bad"), ("state", "unknown"), ("at", -1), ("at", true),
                           ("at", 4102444801), ("at", "1"), ("reason", 42)] as [(String, Any)] {
        entries.append(working.merging([field: value]) { _, new in new })
    }
    entries.append(["photo": names[1], "state": "answered", "at": 1.5, "reason": NSNull()] as [String: Any])
    entries.append(["photo": names[2], "state": "queued", "at": 4102444800, "reason": NSNull()] as [String: Any])
    entries.append(["photo": names[3], "state": "stopped", "at": 3, "reason": "the model refused"] as [String: Any])
    let row = try cameraRow(["shots": entries, "shot_replies": true])
    #expect(row.shots == [
        PanelShot(photo: ShotName(names[0])!, state: .working, at: 0),
        PanelShot(photo: ShotName(names[1])!, state: .answered, at: 1.5),
        PanelShot(photo: ShotName(names[2])!, state: .queued, at: 4102444800),
        PanelShot(photo: ShotName(names[3])!, state: .stopped("the model refused"), at: 3),
    ])
    #expect(row.shotReplies && row.offersCamera)
}

@Test func cameraNeedsReportingAndAPhotoTarget() throws {
    for fields: [String: Any] in [[:], ["shots": "bad", "shot_replies": 1], ["shot_replies": false]] {
        let row = try cameraRow(fields)
        #expect(row.shots.isEmpty && !row.shotReplies && !row.offersCamera && row.takesPhoto)
    }
    for (field, value) in [("provider", "openai"), ("host", "remote"), ("state", "blocked"),
                           ("state", "exited"), ("in_front", "vim"), ("vim", "NORMAL")] {
        let row = try cameraRow([field: value, "shot_replies": true])
        #expect(row.shotReplies && !row.takesPhoto && !row.offersCamera)
    }
    #expect(try cameraRow(["state": "working", "shot_replies": true]).offersCamera)
}

@Test func thePhotoLineLastsOnlyWhileTheRowReportsIt() throws {
    let waiting = try cameraRow(["photo_send": ["state": "waiting"]])
    #expect(waiting.photoSend?.line == "Phone photo sends when the turn ends")
    let stopped = try cameraRow(["photo_send": ["state": "not sent", "reason": "phone access changed"]])
    #expect(stopped.photoSend?.line == "Phone photo not sent: phone access changed")
    #expect(try cameraRow([:]).photoSend == nil)
    #expect(try cameraRow(["photo_send": ["state": "not sent"]]).photoSend == nil)
    #expect(try cameraRow(["photo_send": "bad"]).photoSend == nil)
}
