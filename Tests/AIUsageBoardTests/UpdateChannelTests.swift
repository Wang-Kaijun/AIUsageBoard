import Foundation
@testable import AIUsageBoardCore
#if canImport(XCTest)
import XCTest

final class UpdateChannelTests: XCTestCase {
    func testChannelSelection() async throws {
        try await verifyUpdateChannels()
    }
}
#endif

// Also runnable from the Command Line Tools without the XCTest framework.
func verifyUpdateChannels() async throws {
    let decoder = AIUsageBoardJSON.decoder()
    for json in [#"{}"#, #"{"updateChannel":"unknown"}"#] {
        let config = try decoder.decode(AppConfiguration.self, from: Data(json.utf8))
        precondition(config.updateChannel == .stable)
    }
    let saved = try AIUsageBoardJSON.encoder().encode(AppConfiguration(updateChannel: .beta))
    let restored = try decoder.decode(AppConfiguration.self, from: saved)
    precondition(restored.updateChannel == .beta)
    let feed = URL(string: "https://github.com/Wang-Kaijun/AIUsageBoard/releases/latest/download/version.json")!
    let manifest = Data(#"{"latestVersion":"2.0.7","latestBuild":90,"downloadURL":"https://example.com/stable.zip"}"#.utf8)
    let previews = Data(#"""
    [
        {"draft":false,"prerelease":true,"tag_name":"v2.0.8-beta.102","body":"Fix","assets":[{"name":"AIUsageBoard-2.0.8.zip","state":"uploaded"}]},
        {"draft":false,"prerelease":true,"tag_name":"v2.0.8-beta.99","assets":[{"name":"AIUsageBoard-2.0.8.zip","state":"uploaded"}]},
        {"draft":true,"prerelease":true,"tag_name":"v2.0.9-beta.103","assets":[{"name":"AIUsageBoard-2.0.9.zip","state":"uploaded"}]},
        {"draft":false,"prerelease":true,"tag_name":"v2.0.9-beta.104","assets":[]},
        {"draft":false,"prerelease":false,"tag_name":"v2.0.9-beta.105","assets":[{"name":"AIUsageBoard-2.0.9.zip","state":"uploaded"}]},
        {"draft":false,"prerelease":true,"tag_name":"v2.0.9-beta.bad","assets":[{"name":"AIUsageBoard-2.0.9.zip","state":"uploaded"}]}
    ]
    """#.utf8)
    let stableOnly = UpdateChecker { url in
        precondition(url == feed)
        return manifest
    }
    let upgrade = try await stableOnly.check(currentVersion: "2.0.6", currentBuild: 5, url: feed)
    precondition(upgrade.hasUpdate && upgrade.info.latestVersion == "2.0.7")
    let switchBack = try await stableOnly.check(currentVersion: "2.0.8", currentBuild: 102, url: feed)
    precondition(!switchBack.hasUpdate)
    let checker = UpdateChecker { url in
        precondition(url == feed || url == UpdateChecker.releases)
        return url == feed ? manifest : previews
    }
    let beta = try await checker.check(currentVersion: "2.0.8", currentBuild: 99, url: feed, channel: .beta)
    precondition(beta.hasUpdate && beta.info.latestBuild == 102 && beta.info.channel == .beta)
    precondition(beta.info.downloadURL == "https://github.com/Wang-Kaijun/AIUsageBoard/releases/download/v2.0.8-beta.102/AIUsageBoard-2.0.8.zip")
    let same = try await checker.check(currentVersion: "2.0.8", currentBuild: 102, url: feed, channel: .beta)
    precondition(!same.hasUpdate)
    let promotion = UpdateChecker { url in
        url == feed ? Data(#"{"latestVersion":"2.0.8","latestBuild":103,"downloadURL":"https://example.com/stable.zip"}"#.utf8) : previews
    }
    let promoted = try await promotion.check(currentVersion: "2.0.8", currentBuild: 102, url: feed, channel: .beta)
    precondition(promoted.hasUpdate && promoted.info.latestBuild == 103 && promoted.info.channel != .beta)
    let unavailable = UpdateChecker { url in
        if url != feed { throw URLError(.badServerResponse) }
        return manifest
    }
    let fallback = try await unavailable.check(currentVersion: "2.0.6", currentBuild: 5, url: feed, channel: .beta)
    precondition(fallback == upgrade)
    let empty = UpdateChecker { url in url == feed ? manifest : Data("[]".utf8) }
    let initial = try await empty.check(currentVersion: "2.0.6", currentBuild: 5, url: feed, channel: .beta)
    precondition(initial == upgrade)
}
