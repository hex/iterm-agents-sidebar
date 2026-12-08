// ABOUTME: The verdict on a run of a stream whose size changes: clean only on evidence that the new size played whole.
// ABOUTME: Foundation only, so VerdictCheck builds it on the Mac with swiftc; the app states it in each run's result.
import Foundation

/// A picture size a run saw, from the frame where it first appeared.
struct PictureSize: Equatable {
    let width: Int
    let height: Int
    let from: Int
}

/// A picture seen at or after the change whose marker read as a frame index: the frame given (decoded, or the last
/// given to the layer before the read), the frame its marker names, and its size.
struct MarkedPicture: Equatable {
    let given: Int
    let marker: Int
    let width: Int
    let height: Int
}

/// What a run saw of a stream whose size changes, the counts over frames at or after the change.
struct AfterChange {
    let change: SizeChange
    /// Every picture size the run saw, in order, each from the frame where it first appeared.
    let sizes: [PictureSize]
    /// Every picture seen at or after the change whose marker read as an index, in order.
    let pictures: [MarkedPicture]
    let unread: Int
    let corrupt: Int
    /// Markers that read as a frame other than the one expected: in the VideoToolbox modes any other index, in the
    /// layer modes a frame never given in the run. A layer read of an earlier frame given is stale, not wrong.
    let wrong: Int
    let errors: Int
    /// Layer modes: reads that found no picture shown. The VideoToolbox modes count a frame without a picture as an
    /// error.
    let missing: Int
    /// Layer modes: "rendering", or the frame after which the renderer first failed or asked for a flush.
    let layerState: String?
}

/// "clean" only when the last picture seen is the new size, from the change's frame on, every picture that first
/// appeared from the change's frame on is the new size, every picture whose marker names a frame at or after the
/// change is the new size, and nothing after the change read unread, corrupt or wrong, failed or found no picture;
/// otherwise "not clean: " and each reason. A stale read, of a frame before the change, may show the old size, and a
/// picture size that first appeared on such a read, before the new size first showed from the change's frame on, is
/// not one from the change on: the layer modes name a size by the frame last given, not by the one shown. A run
/// whose reads found no picture after the change never saw the new size, so it cannot be clean. It judges neither how
/// late the new size first showed nor a layer that stays on one picture: pictureSizes and markerStale tell those.
func sizeChangeVerdict(_ seen: AfterChange) -> String {
    let change = seen.change
    let expected = "expected \(change.width)x\(change.height) from frame \(change.frame) on"
    let isNew = { (size: PictureSize) in size.width == change.width && size.height == change.height }
    var reasons: [String] = []
    if let last = seen.sizes.last {
        if !isNew(last) || last.from < change.frame {
            reasons.append("last picture \(last.width)x\(last.height) from frame \(last.from), \(expected)")
        }
    } else {
        reasons.append("no picture, \(expected)")
    }
    // The last picture has its reason above; any earlier one from the change's frame on must be the new size too,
    // unless it first appeared on a stale read before the new size first showed.
    let newShown = seen.sizes.firstIndex { $0.from >= change.frame && isNew($0) } ?? seen.sizes.count
    for (position, size) in seen.sizes.dropLast().enumerated() where size.from >= change.frame && !isNew(size) {
        let firstRead = seen.pictures.first {
            $0.given == size.from && $0.width == size.width && $0.height == size.height
        }
        if position < newShown, let firstRead, firstRead.marker < change.frame { continue }
        reasons.append("picture \(size.width)x\(size.height) from frame \(size.from) after the change")
    }
    // Judged by the frame each picture's own marker names, so a stale read of a frame before the change is allowed.
    let otherSize = seen.pictures.filter {
        $0.marker >= change.frame && ($0.width != change.width || $0.height != change.height)
    }
    if let first = otherSize.first {
        reasons.append("pictures of frames from the change on at another size than the new: \(otherSize.count), "
                       + "the first frame \(first.marker) at \(first.width)x\(first.height)")
    }
    for (count, name) in [(seen.unread, "unread markers"), (seen.corrupt, "corrupt markers"),
                          (seen.wrong, "wrong markers"), (seen.errors, "errors"),
                          (seen.missing, "reads with no picture")] where count > 0 {
        reasons.append("\(name) after the change: \(count)")
    }
    if let state = seen.layerState, state != "rendering" { reasons.append("layer \(state)") }
    return reasons.isEmpty ? "clean" : "not clean: " + reasons.joined(separator: "; ")
}
