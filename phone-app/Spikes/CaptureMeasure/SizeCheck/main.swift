// ABOUTME: Checks the helper's encodeSize against worked examples of decision 4, each worked by hand from the spec, and the
// ABOUTME: narrowest stream the decode spike's marker reader takes; built by check_capture.py with swiftc, prints OK or each mismatch.
import Foundation

let cases: [(pane: PixelSize, box: PixelSize, expected: PixelSize, why: String)] = [
    (PixelSize(width: 1600, height: 1000), PixelSize(width: 1180, height: 2556), PixelSize(width: 1180, height: 736),
     "box width binds: s = 1180/1600, 1000·s = 737.5, down to 737, then to even 736"),
    (PixelSize(width: 1000, height: 600), PixelSize(width: 2556, height: 1180), PixelSize(width: 1000, height: 600),
     "never scaled up: every candidate is over 1"),
    (PixelSize(width: 4000, height: 2000), PixelSize(width: 4096, height: 4096), PixelSize(width: 3024, height: 1512),
     "wide bound binds: s = 3024/4000"),
    (PixelSize(width: 2000, height: 3400), PixelSize(width: 4096, height: 4096), PixelSize(width: 1778, height: 3024),
     "tall bound binds: s = 3024/3400, 2000·s = 1778.8, down to 1778"),
    (PixelSize(width: 1001, height: 601), PixelSize(width: 4096, height: 4096), PixelSize(width: 1000, height: 600),
     "odd sides round down to even at s = 1"),
    (PixelSize(width: 2000, height: 2000), PixelSize(width: 4096, height: 4096), PixelSize(width: 1890, height: 1890),
     "a square pane takes the wide bound: s = 1890/2000"),
    (PixelSize(width: 517, height: 400), PixelSize(width: 490, height: 4096), PixelSize(width: 490, height: 378),
     "the box's side kept whole: in doubles 517·(490/517) is just under 490, which would round down to 488"),
]
var failures = 0
for item in cases {
    let seen = encodeSize(pane: item.pane, box: item.box)
    if seen != item.expected {
        print("FAIL pane \(item.pane) box \(item.box): \(seen), expected \(item.expected) (\(item.why))")
        failures += 1
    }
}
// 36 marker blocks of 32 pixels: the spike's reader needs 1,152 pixels across.
let widths: [(size: PixelSize, playable: Bool)] = [
    (PixelSize(width: 1150, height: 2000), false), (PixelSize(width: 1152, height: 600), true), (PixelSize(width: 1000, height: 600), false),
]
for item in widths where (spikeWidthProblem(item.size) == nil) != item.playable {
    print("FAIL \(item.size): playable \(spikeWidthProblem(item.size) == nil), expected \(item.playable)")
    failures += 1
}
if failures > 0 { exit(1) }
print("OK \(cases.count + widths.count) cases")
