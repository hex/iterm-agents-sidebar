// ABOUTME: The phone keeps valid camera marks in the Mac's order and drops only the ones it cannot draw.
// ABOUTME: The overlay uses the frozen shot's pixels, even when the model saw a smaller JPEG.
import CoreGraphics
import Foundation
import Testing
@testable import PhonePairing

private let valid = #"""
[
  {"kind":"box","x":0.25,"y":0,"w":0.5,"h":0.25,"label":" Left\u202e\n "},
  {"kind":"ring","x":0.5,"y":0.5,"w":0.5,"h":0.5},
  {"kind":"arrow","from":[0,0.5],"to":[0.75,0.5],"label":"Here"},
  {"kind":"label","x":0.25,"y":1,"text":"B\u2066ottom"}
]
"""#

private func parsed(_ json: String) throws -> [ShotMark] {
    let values = try #require(try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [Any])
    return ShotMarks.parse(values)
}

@Test func eachKindKeepsItsFractionsAndCleanCaption() throws {
    let expected: [ShotMark] = [
        .box(CGRect(x: 0.25, y: 0, width: 0.5, height: 0.25), label: "Left"),
        .ring(CGRect(x: 0.5, y: 0.5, width: 0.5, height: 0.5), label: nil),
        .arrow(from: CGPoint(x: 0, y: 0.5), to: CGPoint(x: 0.75, y: 0.5), label: "Here"),
        .label(CGPoint(x: 0.25, y: 1), text: "Bottom"),
    ]
    #expect(try parsed(valid) == expected)
}

@Test func anUnreadableMarkDoesNotCostItsNeighbours() throws {
    let marks = try parsed(#"""
    [
      {"kind":"label","x":1,"y":0,"text":"First"},
      {"kind":"arrow","from":[0,-0.1],"to":[1,1]},
      {"kind":"box","x":0.75,"y":0,"w":0.5,"h":1},
      {"kind":"ring","x":0,"y":0,"w":1,"h":0},
      {"kind":"arrow","from":[0,0],"to":[true,1]},
      {"kind":"label","x":0,"y":0,"text":"\n"},
      {"kind":"box","x":0,"y":0,"w":1,"h":1,"label":"12345678901234567890123456789012345678901"},
      {"kind":"circle","x":0,"y":0,"w":1,"h":1},
      {"kind":"label","x":0,"y":1,"text":"Last"}
    ]
    """#)
    #expect(marks == [.label(CGPoint(x: 1, y: 0), text: "First"), .label(CGPoint(x: 0, y: 1), text: "Last")])
}

@Test func theFirstSixteenMarksFit() {
    let values: [[String: Any]] = (1...17).map { ["kind": "label", "x": 0, "y": 0, "text": String($0)] }
    #expect(ShotMarks.parse(values) == (1...16).map { ShotMark.label(.zero, text: String($0)) })
}

@Test func aFullCameraShotPlacesTheHeadAtTheArrowsDestination() throws {
    let drawing = ShotMarks(try parsed(valid), pixels: CGSize(width: 4032, height: 3024))
    #expect(drawing.strokeWidth == 24.192)
    #expect(drawing.dash == [72.576, 40.32])
    #expect(drawing.fontSize == 120.96)
    let shapes: [ShotMarks.Shape] = [
        .box(CGRect(x: 1008, y: 0, width: 2016, height: 756)),
        .pill(center: CGPoint(x: 1008, y: 0), text: "Left"),
        .ellipse(CGRect(x: 2016, y: 1512, width: 2016, height: 1512)),
        .arrow(from: CGPoint(x: 0, y: 1512), to: CGPoint(x: 3024, y: 1512),
               left: CGPoint(x: 2903.04, y: 1451.52), right: CGPoint(x: 2903.04, y: 1572.48)),
        .pill(center: CGPoint(x: 0, y: 1512), text: "Here"),
        .pill(center: CGPoint(x: 1008, y: 3024), text: "Bottom"),
    ]
    #expect(drawing.shapes == shapes)
}
