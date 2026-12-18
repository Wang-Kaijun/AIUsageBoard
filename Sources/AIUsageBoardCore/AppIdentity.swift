import Foundation

public enum AppIdentity {
    public static let name = "AIUsageBoard"
    public static let bundleName = "\(name).app"
    public static let bundleIdentifier = "io.github.wang-kaijun.aiusageboard"
    public static let repositoryURL = URL(string: "https://github.com/Wang-Kaijun/AIUsageBoard")!
    public static var displayVersion: String {
        Bundle.main.object(forInfoDictionaryKey: "UBReleaseChannel") as? String == "beta" ? version + " Beta" : version
    }
    public static let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "2.0.7"
}
