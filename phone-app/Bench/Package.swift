// swift-tools-version:6.0
import PackageDescription

let package = Package(
    name: "TermBench",
    platforms: [.macOS(.v14), .iOS(.v17)],
    products: [
        .library(name: "TermBenchKit", targets: ["TermBenchKit"]),
        // The app's renderer and key mapping call libghostty-vt's C API directly.
        .library(name: "GhosttyVt", targets: ["GhosttyVt"]),
    ],
    dependencies: [
        // The release GitHub marks Latest on 2026-12-04; 1.21.0 of the same day is the older line's.
        .package(url: "https://github.com/migueldeicaza/SwiftTerm.git", exact: "1.99.5"),
    ],
    targets: [
        // Built from Ghostty's vt-1.0.2 tag by build-ghostty.sh; not in git.
        .binaryTarget(name: "GhosttyVt", path: "Vendor/ghostty-vt.xcframework"),
        .target(
            name: "TermBenchKit",
            dependencies: [
                "GhosttyVt",
                .product(name: "SwiftTerm", package: "SwiftTerm"),
            ]
        ),
        .testTarget(
            name: "TermBenchKitTests",
            dependencies: ["TermBenchKit"]
        ),
    ]
)
