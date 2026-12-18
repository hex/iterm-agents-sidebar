// ABOUTME: Which cards offer Send photo, read from the Mac's own snapshot: every row the Mac's photo_refusal_in would type
// ABOUTME: into, and none it refuses.
import Foundation
import Testing
@testable import PhonePairing

@Test func aNonStringVimModeRefusesTheRowAndNamesTheField() throws {
    let json = #"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s","depth":0,"label":"agent","vim":42}]}]}"#
    guard case let .snapshot(frame) = try PanelEvent.decode("data: \(json)\n\n") else {
        Issue.record("expected a snapshot")
        return
    }
    let group = try #require(frame.groups.first)
    #expect(group.unreadable.map(\.refusal) == [
        .wrongType(path: "groups[0].rows[0].vim", expected: "string", value: "42")
    ])
    #expect(group.rows.isEmpty)
}

@Test func aCardOffersAPhotoWhereTheMacWouldTypeIt() throws {
    let program = """
    import json
    import sidebar

    def agent(pane, name, state="idle", **more):
        return {"session_id": f"w0t0p{pane}:{name}", "window_id": "w0", "tab_id": "t0", "window_index": 1,
                "tab_index": 1, "pane_index": pane, "path": f"/tmp/{name}", "auto_name": name,
                "job_name": "node", "agent_state": state, "provider": "claude", **more}

    frame = sidebar.snapshot([
        agent(0, "claude"), agent(1, "working", "working"), agent(2, "codex", provider="openai"),
        agent(3, "omp", provider="omp"), agent(4, "remote", host="build-box"), agent(5, "waiting", "blocked"),
        agent(6, "exited", "exited"), agent(7, "editor", in_front="vim"), agent(8, "normal", vim="NORMAL"),
    ], here="this-mac")
    agents = next(group for group in frame["groups"] if group["name"] == "AGENTS")["rows"]
    print(json.dumps({"frame": json.dumps(frame),
                      "refusals": json.dumps({row["session_id"]: sidebar.photo_refusal_in(frame, row["session_id"])
                                              for row in agents})}))
    """
    let mac = try MacSide.runPython(program)
    let written = try #require(mac["refusals"])
    let refusals = try #require(try JSONSerialization.jsonObject(with: Data(written.utf8)) as? [String: Any])
    let snapshot = try #require(mac["frame"])
    guard case let .snapshot(frame) = try PanelEvent.decode("data: \(snapshot)\n\n") else {
        Issue.record("the Mac's snapshot is not a frame")
        return
    }
    let rows = try #require(frame.groups.first { $0.name == "AGENTS" }).rows
    #expect(rows.count == 9)
    #expect(Set(rows.map(\.sessionID)) == Set(refusals.keys))
    for row in rows {
        let refusal = refusals[row.sessionID] as? String
        if row.sessionID == "w0t0p8:normal" {
            #expect(!row.takesPhoto)
            #expect(refusal == "its prompt is in vim NORMAL mode; press i there first")
        } else {
            #expect(row.takesPhoto == (refusal == nil), "\(row.sessionID): the Mac says \(refusal ?? "it types")")
        }
    }
    #expect(rows.filter(\.takesPhoto).map(\.sessionID).sorted() == ["w0t0p0:claude", "w0t0p1:working"])
}
