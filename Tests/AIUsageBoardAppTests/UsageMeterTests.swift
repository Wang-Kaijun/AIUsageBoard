import SwiftUI
import AIUsageBoardCore
import XCTest
@testable import AIUsageBoardApp

final class UsageMeterTests: XCTestCase {
    func testWindowColorsIgnoreAmountStatusAndLegacyColor() {
        let fixtures: [(String, String, UsageMeterKind, Color)] = [
            ("claude-five-hour", "Current session", .fiveHour, .green),
            ("commandcode-five_hour", "用量", .fiveHour, .green),
            ("kimi-window-300", "用量", .fiveHour, .green),
            ("kimi-monthly", "共享月用量", .monthly, UB.Tint.yellow),
            ("minimax-general-interval", "文本 (5小时)", .fiveHour, .green),
            ("gemini-5h", "Gemini", .fiveHour, .green),
            ("3p-5h", "Claude / GPT", .fiveHour, .green),
            ("claude-seven-day", "用量", .weekly, .blue),
            ("codex-weekly", "Usage", .weekly, .blue),
            ("model-4-weekly", "Models", .weekly, .blue),
            ("grok-shared-week", "用量", .weekly, .blue),
            ("minimax-general-interval", "Text (week)", .weekly, .blue),
            ("third-party", "模型 · 每週", .weekly, .blue),
            ("balance-USD", "余额", .payAsYouGoBalance, .gray),
            ("custom-wallet", "按量付费剩余额度", .payAsYouGoBalance, .gray),
            ("glm-tool-month", "MCP 月用量", .monthly, UB.Tint.yellow),
            ("another", "15-hour usage", .other, .primary),
            ("another", "周期用量", .other, .primary),
            ("another", "模型剩余额度", .other, .primary)
        ]
        for (id, name, kind, color) in fixtures {
            for used in [0.0, 59, 80, 99, 100] {
                let source = UsageItem(id: id, name: name, used: used, limit: 100,
                                       displayStyle: .percent, status: .critical, color: "red")
                let meter = UsageMeter(source, language: .zhHans)
                XCTAssertEqual(meter.kind, kind, id)
                XCTAssertEqual(meter.kind.color, color, id)
                XCTAssertEqual(meter.item, source, id)
            }
        }
    }

    func testGrokMonthlyPoolsHaveTheirOwnPeriodAndKeepTheirValues() {
        for id in ["grok-models", "grok-other", "grok-plan"] {
            let source = UsageItem(id: id, name: "Models", used: 92, limit: 100, displayStyle: .percent, color: "red")
            for language in [AppLanguage.zhHans, .en] {
                let meter = UsageMeter(source, language: language)
                XCTAssertEqual(meter.kind.color, UB.Tint.yellow)
                XCTAssertEqual(meter.item.name, language == .en ? "Models · Monthly" : "Models · 本月")
                XCTAssertEqual(meter.item.displayValue(), "92%")
            }
        }
    }

    func testGrokShowsBudgetLeftAndKeepsReportedSpendIntact() {
        for (spend, left) in [(0.0, 20.0), (7.25, 12.75), (20, 0), (25, 0)] {
            let source = UsageItem(id: "grok-ondemand", name: "按量支出（美元）", used: spend, limit: 20,
                                   displayStyle: .ratio, status: .normal, color: "orange")
            for language in [AppLanguage.zhHans, .en] {
                let meter = UsageMeter(source, language: language)
                XCTAssertEqual(meter.kind.color, .gray)
                XCTAssertEqual(meter.item.used, left)
                XCTAssertEqual(meter.item.progress, left / 20)
                XCTAssertEqual(meter.usedFraction, min(spend / 20, 1))
                XCTAssertEqual(meter.item.name, language == .en ? "On-demand budget left (USD)" : "按量剩余额度（美元）")
            }
            XCTAssertEqual(source.used, spend)
        }
        let uncapped = UsageItem(id: "grok-ondemand", name: "On-demand spend", used: 7, limit: 0, displayStyle: .ratio)
        let meter = UsageMeter(uncapped, language: .en)
        XCTAssertEqual(meter.kind, .other)
        XCTAssertEqual(meter.item, uncapped)
    }

    func testBalanceFillAndBalanceNumberAreIndependent() {
        for (balance, expected) in [(100.0, 0.0), (75, 0.25), (0, 1), (125, 0), (-5, 1)] {
            let item = UsageItem(id: "balance-CNY", name: "余额", used: balance, limit: 100, displayStyle: .ratio)
            let meter = UsageMeter(item, language: .zhHans)
            XCTAssertEqual(meter.usedFraction, expected)
            XCTAssertEqual(meter.item.displayValue(), item.displayValue())
        }
        let zeroLimit = UsageItem(id: "balance-CNY", name: "余额", used: 4, limit: 0, displayStyle: .ratio)
        XCTAssertEqual(UsageMeter(zeroLimit, language: .en).usedFraction, 0)
    }
}
