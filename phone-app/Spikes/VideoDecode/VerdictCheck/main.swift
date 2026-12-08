// ABOUTME: Checks the app's size-change verdict on the Mac, compiled with swiftc beside App/SizeChangeVerdict.swift.
// ABOUTME: Each case is what a run could see after the change; prints OK and the count, or each case that differs.
import Foundation

let change = SizeChange(frame: 300, width: 1180, height: 738)
let old = PictureSize(width: 1600, height: 1000, from: 0)
let new = PictureSize(width: 1180, height: 738, from: 300)

func seen(_ sizes: [PictureSize], pictures: [MarkedPicture] = [], unread: Int = 0, corrupt: Int = 0, wrong: Int = 0,
          errors: Int = 0, missing: Int = 0, layerState: String? = nil) -> AfterChange {
    AfterChange(change: change, sizes: sizes, pictures: pictures, unread: unread, corrupt: corrupt, wrong: wrong,
                errors: errors, missing: missing, layerState: layerState)
}

func picture(given: Int, marker: Int, _ size: PictureSize) -> MarkedPicture {
    MarkedPicture(given: given, marker: marker, width: size.width, height: size.height)
}

let cases: [(name: String, seen: AfterChange, verdict: String)] = [
    ("decoded at the new size", seen([old, new]), "clean"),
    ("the layer rendering the new size", seen([old, new], layerState: "rendering"), "clean"),
    ("the new size first seen a frame late", seen([old, PictureSize(width: 1180, height: 738, from: 301)]), "clean"),
    ("frame 300 decoded at the old size with its own marker",
     seen([old, PictureSize(width: 1180, height: 738, from: 301)],
          pictures: [picture(given: 300, marker: 300, old), picture(given: 301, marker: 301, new)]),
     "not clean: pictures of frames from the change on at another size than the new: 1, the first frame 300 at 1600x1000"),
    ("the layer showing frame 300 at the old size",
     seen([old, PictureSize(width: 1180, height: 738, from: 302)],
          pictures: [picture(given: 300, marker: 299, old), picture(given: 301, marker: 300, old),
                     picture(given: 302, marker: 301, new)], layerState: "rendering"),
     "not clean: pictures of frames from the change on at another size than the new: 1, the first frame 300 at 1600x1000"),
    ("a stale read of frame 299 at the old size after the change",
     seen([old, PictureSize(width: 1180, height: 738, from: 301)],
          pictures: [picture(given: 300, marker: 299, old), picture(given: 301, marker: 300, new)], layerState: "rendering"),
     "clean"),
    ("the first picture seen a stale read of frame 299 at the old size after the change",
     seen([PictureSize(width: 1600, height: 1000, from: 300), PictureSize(width: 1180, height: 738, from: 301)],
          pictures: [picture(given: 300, marker: 299, old), picture(given: 301, marker: 301, new)], layerState: "rendering"),
     "clean"),
    ("a read of frame 299 at the old size after the new size had shown",
     seen([old, new, PictureSize(width: 1600, height: 1000, from: 310), PictureSize(width: 1180, height: 738, from: 311)],
          pictures: [picture(given: 300, marker: 300, new), picture(given: 310, marker: 299, old),
                     picture(given: 311, marker: 311, new)], layerState: "rendering"),
     "not clean: picture 1600x1000 from frame 310 after the change"),
    ("every read after the change found no picture", seen([old], missing: 300, layerState: "rendering"),
     "not clean: last picture 1600x1000 from frame 0, expected 1180x738 from frame 300 on; reads with no picture after the change: 300"),
    ("no picture at all", seen([], missing: 600, layerState: "rendering"),
     "not clean: no picture, expected 1180x738 from frame 300 on; reads with no picture after the change: 600"),
    ("every read after the change stale at the old size", seen([old], layerState: "rendering"),
     "not clean: last picture 1600x1000 from frame 0, expected 1180x738 from frame 300 on"),
    ("the old size again after the new", seen([old, new, PictureSize(width: 1600, height: 1000, from: 310)]),
     "not clean: last picture 1600x1000 from frame 310, expected 1180x738 from frame 300 on"),
    ("the old size between two runs of the new",
     seen([old, new, PictureSize(width: 1600, height: 1000, from: 310), PictureSize(width: 1180, height: 738, from: 320)]),
     "not clean: picture 1600x1000 from frame 310 after the change"),
    ("the new size before the change only", seen([old, PictureSize(width: 1180, height: 738, from: 299)]),
     "not clean: last picture 1180x738 from frame 299, expected 1180x738 from frame 300 on"),
    ("one unread marker after the change", seen([old, new], unread: 1),
     "not clean: unread markers after the change: 1"),
    ("a wrong marker after the change", seen([old, new], wrong: 1),
     "not clean: wrong markers after the change: 1"),
    ("corrupt markers and errors after the change", seen([old, new], corrupt: 2, errors: 1),
     "not clean: corrupt markers after the change: 2; errors after the change: 1"),
    ("the layer failed", seen([old, new], layerState: "failed after frame 300"),
     "not clean: layer failed after frame 300"),
    ("the layer asked for a flush", seen([old, new], layerState: "asked for a flush after frame 301"),
     "not clean: layer asked for a flush after frame 301"),
]

var failed = 0
for item in cases {
    let verdict = sizeChangeVerdict(item.seen)
    if verdict != item.verdict {
        failed += 1
        print("FAIL \(item.name): \(verdict)\n  expected \(item.verdict)")
    }
}
if failed > 0 { exit(1) }
print("OK \(cases.count) cases")
