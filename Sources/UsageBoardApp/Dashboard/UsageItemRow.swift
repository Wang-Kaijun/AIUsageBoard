import SwiftUI
import UsageBoardCore

struct UsageMetricsView: View {
    var items: [UsageItem]
    var credits: [PluginResetCredit]
    var language: AppLanguage
    @Binding var isExpanded: Bool

    private var sortedCredits: [PluginResetCredit] {
        credits.sorted { ($0.expiresAt ?? .distantFuture) < ($1.expiresAt ?? .distantFuture) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 212), spacing: 22, alignment: .bottomLeading)],
                      alignment: .leading, spacing: 7) {
                ForEach(items) { item in
                    UsageItemRow(meter: UsageMeter(item, language: language), language: language)
                }
                if !credits.isEmpty {
                    ResetCreditsDisclosure(credits: sortedCredits, language: language, isExpanded: $isExpanded)
                }
            }
            if isExpanded && !credits.isEmpty {
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 8), GridItem(.flexible())], spacing: 8) {
                    ForEach(sortedCredits) { credit in
                        ResetCreditCard(credit: credit, language: language)
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct UsageItemRow: View {
    var meter: UsageMeter
    var language: AppLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    name.fixedSize()
                    Spacer(minLength: 0)
                    reset
                    amount.fixedSize()
                }
                VStack(alignment: .leading, spacing: 2) {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        name
                        Spacer(minLength: 0)
                        amount.layoutPriority(1)
                    }
                    reset
                }
            }
            UsageProgressBar(value: meter.usedFraction, color: meter.kind.color)
                .accessibilityHidden(true)
        }
        .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }

    private var name: some View {
        Text(meter.item.name)
            .font(UB.Font.label)
            .foregroundStyle(UB.Text.supporting)
            .lineLimit(2)
            .fixedSize(horizontal: false, vertical: true)
            .help(meter.item.name)
    }

    private var amount: some View {
        Text(meter.item.displayValue())
            .font(.system(size: 12, weight: .semibold))
            .monospacedDigit()
            .lineLimit(1)
            .minimumScaleFactor(0.85)
            .help(meter.balanceHelp(language: language) ?? meter.item.displayValue())
    }

    @ViewBuilder private var reset: some View {
        let time = meter.item.resetText(language: language)
        if time != "--" {
            let description = language == .en ? "Resets \(time)" : "\(time) 重置"
            HStack(spacing: 3) {
                Image(systemName: "clock")
                    .font(.system(size: 9))
                Text(time)
                    .font(UB.Font.caption)
                    .monospacedDigit()
            }
            .foregroundStyle(.secondary)
            .fixedSize()
            .help(description)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(description)
        }
    }
}

private struct ResetCreditsDisclosure: View {
    var credits: [PluginResetCredit]
    var language: AppLanguage
    @Binding var isExpanded: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var colorScheme

    private var strings: AppLocalization { AppLocalization(language: language) }
    private var recordDate: String? {
        guard let observed = credits.compactMap(\.observedAt).min() else { return nil }
        let date = observed.formatted(.dateTime.month(.defaultDigits).day(.defaultDigits).hour().minute())
        return language == .en ? "Recorded \(date)" : "\(date) 记录"
    }

    var body: some View {
        Button {
            withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.2)) {
                isExpanded.toggle()
            }
        } label: {
            HStack(spacing: 5) {
                Image(systemName: "ticket")
                    .accessibilityHidden(true)
                Text("\(strings.text(.resetCards)) ×\(credits.count)")
                    .layoutPriority(1)
                Spacer(minLength: 2)
                if let recordDate {
                    Text(recordDate)
                        .monospacedDigit()
                        .help(recordDate)
                } else if let credit = credits.first, credit.expiresAt != nil {
                    ViewThatFits(in: .horizontal) {
                        Text(strings.resetCardsSummary(remaining: credit.remainingText(language: language)))
                            .fixedSize()
                        Text(credit.remainingText(language: language))
                    }
                    .monospacedDigit()
                    .foregroundStyle(credit.urgency().foregroundColor(in: colorScheme))
                }
                Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                    .font(.system(size: 9, weight: .semibold))
                    .frame(width: 10)
                    .accessibilityHidden(true)
            }
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
            .lineLimit(1)
            .frame(minHeight: 22)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(strings.resetCardsAction(isExpanded: isExpanded))
        .accessibilityValue(strings.disclosureState(isExpanded: isExpanded))
    }
}

struct ResetCreditCard: View {
    var credit: PluginResetCredit
    var language: AppLanguage
    @Environment(\.colorScheme) private var colorScheme

    private var urgency: PluginResetCredit.ResetCreditUrgency { credit.urgency() }

    var body: some View {
        HStack(spacing: 5) {
            Circle()
                .fill(urgency.accentColor)
                .frame(width: 5, height: 5)
            if let title = credit.title, !title.isEmpty {
                Text(title)
                    .font(.system(size: 10))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            Text(credit.remainingText(language: language))
                .font(.system(size: 11, weight: .semibold))
                .monospacedDigit()
                .foregroundStyle(urgency.foregroundColor(in: colorScheme))
                .lineLimit(1)
                .fixedSize()
            Spacer(minLength: 2)
            Text(credit.compactExpiryText())
                .font(.system(size: 10))
                .monospacedDigit()
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(
                    LinearGradient(
                        colors: [urgency.accentColor.opacity(0.14), urgency.accentColor.opacity(0.05)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
        )
        .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .stroke(urgency.accentColor.opacity(0.28), lineWidth: 0.5)
        )
        .help(credit.lineText(language: language))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(credit.lineText(language: language))
    }
}

private extension PluginResetCredit.ResetCreditUrgency {
    /// 装饰色（圆点 / 渐变底 / 描边）：可用卡也给绿色点缀，避免整组灰底。
    var accentColor: Color {
        switch self {
        case .fresh: return .green
        case .approaching: return .orange
        case .soon: return .red
        case .expired, .unknown: return .gray
        }
    }

    func foregroundColor(in scheme: ColorScheme) -> Color {
        switch self {
        case .fresh, .expired, .unknown: return .secondary
        case .approaching: return scheme == .dark ? .orange : Color(red: 0.58, green: 0.30, blue: 0.02)
        case .soon: return scheme == .dark ? .red : Color(red: 0.70, green: 0.13, blue: 0.10)
        }
    }
}

struct UsageProgressBar: View {
    var value: Double
    var color: Color

    var body: some View {
        GeometryReader { proxy in
            let ratio = max(0, min(value, 1))
            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: UB.Radius.bar, style: .continuous)
                    .fill(color.opacity(0.24))
                RoundedRectangle(cornerRadius: UB.Radius.bar, style: .continuous)
                    .fill(color)
                    .frame(width: ratio * proxy.size.width)
            }
        }
        .frame(height: 4)
    }
}
