@preconcurrency import Foundation

public enum AppLanguage: String, Codable, CaseIterable, Identifiable, Sendable {
    case zhHans = "zh-Hans"
    case en

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .zhHans: return "中文"
        case .en: return "English"
        }
    }
}

public enum DisplayMode: String, Codable, CaseIterable, Identifiable, Sendable {
    case grouped
    case tabs

    public var id: String { rawValue }
}

public enum ChartMode: String, Codable, CaseIterable, Identifiable, Sendable {
    case line
    case bar

    public var id: String { rawValue }
}

public enum UpdateChannel: String, Codable, CaseIterable, Identifiable, Sendable {
    case stable
    case beta

    public var id: String { rawValue }
}

public enum AppTheme: String, Codable, CaseIterable, Identifiable, Sendable {
    case light
    case dark
    case system

    public var id: String { rawValue }
}

public struct AppConfiguration: Codable, Equatable, Sendable {
    public static let popoverMaximumHeightRange = 1...100

    public var schemaVersion: Int
    public var language: AppLanguage
    public var theme: AppTheme
    public var overviewDisplayMode: DisplayMode
    public var chartMode: ChartMode
    public var plugins: [PluginConfiguration]
    public var launchAtLogin: Bool
    public var updateChannel: UpdateChannel
    public var showUpdateBadge: Bool
    public var popoverMaximumHeightPercent: Int {
        didSet { popoverMaximumHeightPercent = Self.clampedPopoverHeight(popoverMaximumHeightPercent) }
    }

    public init(
        schemaVersion: Int = 1,
        language: AppLanguage = .zhHans,
        theme: AppTheme = .system,
        overviewDisplayMode: DisplayMode = .tabs,
        chartMode: ChartMode = .line,
        plugins: [PluginConfiguration] = [],
        launchAtLogin: Bool = false,
        updateChannel: UpdateChannel = .stable,
        showUpdateBadge: Bool = true,
        popoverMaximumHeightPercent: Int = AppConfiguration.popoverMaximumHeightRange.upperBound
    ) {
        self.schemaVersion = schemaVersion
        self.language = language
        self.theme = theme
        self.overviewDisplayMode = overviewDisplayMode
        self.chartMode = chartMode
        self.plugins = plugins
        self.launchAtLogin = launchAtLogin
        self.updateChannel = updateChannel
        self.showUpdateBadge = showUpdateBadge
        self.popoverMaximumHeightPercent = Self.clampedPopoverHeight(popoverMaximumHeightPercent)
    }

    private enum CodingKeys: String, CodingKey {
        case schemaVersion
        case language
        case theme
        case overviewDisplayMode
        case chartMode
        case plugins
        case launchAtLogin
        case updateChannel
        case showUpdateBadge
        case popoverMaximumHeightPercent
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        language = try container.decodeIfPresent(AppLanguage.self, forKey: .language) ?? .zhHans
        theme = try container.decodeIfPresent(AppTheme.self, forKey: .theme) ?? .system
        overviewDisplayMode = try container.decodeIfPresent(DisplayMode.self, forKey: .overviewDisplayMode) ?? .tabs
        chartMode = try container.decodeIfPresent(ChartMode.self, forKey: .chartMode) ?? .line
        plugins = try container.decodeIfPresent([PluginConfiguration].self, forKey: .plugins) ?? []
        launchAtLogin = try container.decodeIfPresent(Bool.self, forKey: .launchAtLogin) ?? false
        updateChannel = (try? container.decode(UpdateChannel.self, forKey: .updateChannel)) ?? .stable
        showUpdateBadge = try container.decodeIfPresent(Bool.self, forKey: .showUpdateBadge) ?? true
        let popoverHeight = try container.decodeIfPresent(Int.self, forKey: .popoverMaximumHeightPercent)
        popoverMaximumHeightPercent = Self.clampedPopoverHeight(popoverHeight ?? Self.popoverMaximumHeightRange.upperBound)
    }

    private static func clampedPopoverHeight(_ percent: Int) -> Int {
        min(max(percent, popoverMaximumHeightRange.lowerBound), popoverMaximumHeightRange.upperBound)
    }
}
