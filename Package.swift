// swift-tools-version: 6.2
// The swift-tools-version declares the minimum version of Swift required to build this package.

import PackageDescription

let package = Package(
    name: "AIUsageBoard",
    platforms: [
        .macOS(.v13)
    ],
    products: [
        .executable(name: "AIUsageBoard", targets: ["AIUsageBoardApp"]),
        .library(name: "AIUsageBoardCore", targets: ["AIUsageBoardCore"])
    ],
    targets: [
        .target(
            name: "AIUsageBoardCore"
        ),
        .executableTarget(
            name: "AIUsageBoardApp",
            dependencies: ["AIUsageBoardCore"]
        ),
        .testTarget(
            name: "AIUsageBoardTests",
            dependencies: ["AIUsageBoardCore"]
        ),
        .testTarget(
            name: "AIUsageBoardAppTests",
            dependencies: ["AIUsageBoardApp"]
        ),
    ],
    swiftLanguageModes: [.v6]
)
