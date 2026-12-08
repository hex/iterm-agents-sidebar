// ABOUTME: Plays a helper stream through the video decode spike's own reader and decoder on the Mac, frame by frame.
// ABOUTME: Built with swiftc beside VideoDecode/App/StreamFile.swift and Decoder.swift; usage: play-check <folder> <name>.
import CoreVideo
import Foundation

let arguments = CommandLine.arguments
guard arguments.count == 3 else {
    print("usage: play-check <folder> <stream name>")
    exit(2)
}
let stream = try StreamFile(name: arguments[2], folder: URL(fileURLWithPath: arguments[1], isDirectory: true))
let decoder = Decoder()
var problems: [String] = []
var unread = 0
for (position, units) in stream.frames.enumerated() {
    let index = stream.manifest.frames[position].index
    let frame = try decoder.decode(units, index: index, fps: stream.manifest.fps)
    guard frame.status == noErr, !frame.dropped, let image = frame.image else {
        problems.append("frame \(position): status \(frame.status), dropped \(frame.dropped), image \(frame.image != nil)")
        continue
    }
    let size = (CVPixelBufferGetWidth(image), CVPixelBufferGetHeight(image))
    if size != (stream.manifest.width, stream.manifest.height) {
        problems.append("frame \(position) decoded at \(size.0)x\(size.1), the manifest says \(stream.manifest.width)x\(stream.manifest.height)")
    }
    // A capture carries no marker, so the spike reads none; a marker read here would mean the reader saw what is not there.
    if readMarker(image, manifest: stream.manifest) == .unread { unread += 1 }
}
for problem in problems.prefix(5) { print("FAIL \(problem)") }
if !problems.isEmpty {
    print("FAIL \(problems.count) frames")
    exit(1)
}
print("OK \(stream.frames.count) frames decoded by the spike's decoder in \(decoder.sessionsMade) session, \(unread) markers unread")
