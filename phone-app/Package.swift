// swift-tools-version:6.0
import PackageDescription

let package = Package(
    name: "PhonePairing",
    platforms: [.macOS(.v14), .iOS(.v17)],
    products: [
        .library(name: "PhonePairing", targets: ["PhonePairing"]),
        .library(name: "PhoneNotice", targets: ["PhoneNotice"]),
        .library(name: "PhoneVoice", targets: ["PhoneVoice"]),
    ],
    dependencies: [
        .package(url: "https://github.com/apple/swift-certificates.git", exact: "1.21.1"),
        .package(url: "https://github.com/apple/swift-crypto.git", exact: "5.1.1"),
        .package(url: "https://github.com/apple/swift-asn1.git", exact: "1.7.4"),
    ],
    targets: [
        .target(name: "PhoneNotice"),
        .testTarget(name: "PhoneNoticeTests", dependencies: ["PhoneNotice"]),
        .target(name: "PhoneVoice"),
        .testTarget(name: "PhoneVoiceTests", dependencies: ["PhoneVoice"]),
        .target(
            name: "PhonePairing",
            dependencies: [
                "PhoneNotice",
                .product(name: "X509", package: "swift-certificates"),
                .product(name: "Crypto", package: "swift-crypto"),
                .product(name: "SwiftASN1", package: "swift-asn1"),
            ]
        ),
        .testTarget(
            name: "PhonePairingTests",
            dependencies: [
                "PhoneNotice",
                "PhonePairing",
                .product(name: "X509", package: "swift-certificates"),
                .product(name: "Crypto", package: "swift-crypto"),
                .product(name: "SwiftASN1", package: "swift-asn1"),
            ]
        ),
    ]
)
