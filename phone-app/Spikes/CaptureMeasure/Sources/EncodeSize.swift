// ABOUTME: The encode size of decision 4: the pane scaled by the least of 1, the box over the pane and the bound over the pane.
// ABOUTME: Integer arithmetic only, so a side the box names exactly is never lost to a floating-point remainder.

struct PixelSize: Equatable, CustomStringConvertible {
    let width: Int
    let height: Int
    var description: String { "\(width)x\(height)" }
}

/// The video decode spike's marker geometry (its generator's, read by App/Decoder.swift's readMarker): a top strip of
/// index and check bits, one block of pixels each. The manifest declares it, and the spike's reader traps on a picture
/// narrower than the strip, so the helper never writes a stream that narrow.
let spikeMarker = (indexBits: 10, checkBits: 26, block: 32)

/// Why the video decode spike cannot read a stream of this size, or nil when it can.
func spikeWidthProblem(_ size: PixelSize) -> String? {
    let strip = (spikeMarker.indexBits + spikeMarker.checkBits) * spikeMarker.block
    guard size.width < strip else { return nil }
    return "the encode size \(size) is narrower than the video decode spike's \(strip)-pixel marker strip, which traps "
        + "its reader; choose a pane, or a --box, at least \(strip) pixels wide"
}

/// The largest size a pane is encoded at: 3024 by 1890 for a pane at least as wide as it is tall, 1890 by 3024 otherwise.
func encodeBound(for pane: PixelSize) -> PixelSize {
    pane.width >= pane.height ? PixelSize(width: 3024, height: 1890) : PixelSize(width: 1890, height: 3024)
}

/// `W·s` by `H·s`, each rounded down to an even number, where s is the least of 1, Bw/W, Bh/H, Lw/W and Lh/H.
func encodeSize(pane: PixelSize, box: PixelSize) -> PixelSize {
    precondition(pane.width > 0 && pane.height > 0, "pane \(pane) has no pixels")
    let bound = encodeBound(for: pane)
    // Each candidate scale as a fraction; the least is found by cross-multiplying, never by dividing.
    var least = (numerator: 1, denominator: 1)
    for candidate in [(box.width, pane.width), (box.height, pane.height), (bound.width, pane.width), (bound.height, pane.height)]
    where candidate.0 * least.denominator < least.numerator * candidate.1 {
        least = (candidate.0, candidate.1)
    }
    let even = { (side: Int) in side * least.numerator / least.denominator & ~1 }
    return PixelSize(width: even(pane.width), height: even(pane.height))
}
