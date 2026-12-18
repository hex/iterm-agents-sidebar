// swift-tools-version:5.9
// ABOUTME: Builds the Mac-side stream generator for the video decode spike.
// ABOUTME: A command-line tool only; it captures nothing from the screen.
import PackageDescription

let package = Package(
    name: "StreamGenerator",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "generate-streams", path: "Sources"),
    ]
)
