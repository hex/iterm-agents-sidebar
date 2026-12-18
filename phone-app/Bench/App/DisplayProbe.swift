// ABOUTME: Display-link timing for the bench: waits for the next frame and counts the frames main missed.
// ABOUTME: A missed frame is a display-link gap past 1.5 refresh periods; every missed period counts once.
// ABOUTME: Its times are the display link's target timestamps, when a frame is due, not pixels anyone observed.
import QuartzCore
import UIKit

@MainActor
final class DisplayProbe: NSObject {
    private var link: CADisplayLink?
    private var waiters: [CheckedContinuation<CFTimeInterval, Never>] = []
    private var lastTimestamp: CFTimeInterval?
    private(set) var ticks = 0
    private(set) var missedFrames = 0

    func start() {
        let link = CADisplayLink(target: self, selector: #selector(tick(_:)))
        link.add(to: .main, forMode: .common)
        self.link = link
    }

    /// Starts counting missed frames and ticks from zero.
    func resetCounts() {
        ticks = 0
        missedFrames = 0
        lastTimestamp = nil
    }

    /// The target timestamp of the next display-link tick main gets to run: when that frame is due on screen.
    func nextFrame() async -> CFTimeInterval {
        await withCheckedContinuation { waiters.append($0) }
    }

    @objc private func tick(_ link: CADisplayLink) {
        ticks += 1
        if let lastTimestamp {
            let gap = link.timestamp - lastTimestamp
            if gap > link.duration * 1.5 { missedFrames += Int((gap / link.duration).rounded()) - 1 }
        }
        lastTimestamp = link.timestamp
        let ready = waiters
        waiters.removeAll()
        for waiter in ready { waiter.resume(returning: link.targetTimestamp) }
    }
}
