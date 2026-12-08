import SwiftUI
import AIUsageBoardCore

enum UsageMeterKind: Equatable {
    case fiveHour, weekly, monthly, payAsYouGoBalance, other

    var color: Color {
        switch self {
        case .fiveHour: return .green
        case .weekly: return .blue
        case .monthly: return UB.Tint.yellow
        case .payAsYouGoBalance: return .gray
        case .other: return .primary
        }
    }

    init(item: UsageItem) {
        switch item.id.lowercased() {
        case "kimi-window-300": self = .fiveHour
        case "kimi-window-10080": self = .weekly
        default:
            // The ID is language-independent. Some plugins (e.g. MiniMax) put the period only in the label.
            self = Self.match(item.id) ?? Self.match(item.name) ?? .other
        }
    }

    // Match whole periods so, for example, a 15-hour window doesn't match 5 hours.
    private static let labels: [(kind: Self, pattern: String)] = [
        (.fiveHour, #"(?<![a-z0-9.])(?:5|five) *(?:hours?|hrs?|h|小[时時])(?![a-z0-9])"#),
        (.weekly, [
            #"(?<!bi )\bweekly\b|(?<!two )(?<![2-9] )\bweek\b"#,
            #"(?<![a-z0-9.])(?:(?:7|seven) *(?:days?|d|天)|168 *(?:hours?|h))(?![a-z0-9])"#,
            #"[每本][周週]|(?:^|[\s(（·])[周週](?=[用额額限上)）\s]|$)"#
        ].joined(separator: "|")),
        (.payAsYouGoBalance, [
            #"\bbalance\b|(?<!剩)[余餘][额額]"#,
            #"按量.{0,8}(?:剩[余餘]|可用)[额額]度"#,
            #"\b(?:on ?demand|pay as you go|payg) (?:budget )?(?:remaining|left)\b"#
        ].joined(separator: "|")),
        (.monthly, #"\bmonth(?:ly)?\b|[每本当當]月|(?:^|[\s(（·])月(?=[用额額限上)）\s]|$)"#)
    ]

    private static func match(_ source: String) -> Self? {
        let text = source.lowercased().replacingOccurrences(of: #"[\p{Pd}_\s]+"#, with: " ", options: .regularExpression)
        return labels.first { text.range(of: $0.pattern, options: .regularExpression) != nil }?.kind
    }
}

struct UsageMeter {
    let item: UsageItem
    let kind: UsageMeterKind
    let usedFraction: Double

    static let grokMonthlyPools: Set<String> = ["grok-models", "grok-other", "grok-plan"]

    func balanceHelp(language: AppLanguage) -> String? {
        guard kind == .payAsYouGoBalance, item.limit > 0 else { return nil }
        let percent = Int((100 * usedFraction).rounded())
        if item.id.hasPrefix("balance-") {
            return language == .en
                ? "\(percent)% of the configured reference amount used. The number shows the reported balance."
                : "按设置的参考额度计算，已用 \(percent)%。数字为账户实际余额。"
        }
        return language == .en
            ? "\(percent)% of budget used. The number shows the remaining balance."
            : "预算已用 \(percent)%。数字为剩余额度。"
    }

    init(_ source: UsageItem, language: AppLanguage) {
        var display = source
        switch source.id {
        case let id where Self.grokMonthlyPools.contains(id):
            // Cursor's legacy plan reports monthly pools. Unified subscriptions have a separate weekly ID.
            kind = .monthly
            if !source.name.contains("月") && !source.name.localizedCaseInsensitiveContains("month") {
                display.name += language == .en ? " · Monthly" : " · 本月"
            }
        case "grok-ondemand" where source.displayStyle == .ratio && source.used.isFinite
            && source.used >= 0 && source.limit.isFinite && source.limit > 0:
            // Both Grok readers report USD spent against a cap. Project a balance for display only.
            display.used = max(0, source.limit - source.used)
            display.name = language == .en ? "On-demand budget left (USD)" : "按量剩余额度（美元）"
            kind = .payAsYouGoBalance
        default:
            kind = UsageMeterKind(item: source)
        }
        item = display
        if kind == .payAsYouGoBalance && source.id != "grok-ondemand" {
            usedFraction = source.limit.isFinite && source.limit > 0 && source.used.isFinite ? 1 - source.progress : 0
        } else {
            usedFraction = source.progress
        }
    }
}
