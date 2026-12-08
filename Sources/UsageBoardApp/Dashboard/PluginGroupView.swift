import SwiftUI
import UsageBoardCore

struct PluginGroupView: View {
    var snapshot: PluginSnapshot
    var language: AppLanguage
    var chartMode: ChartMode
    var nextRefreshAt: Date?
    var onRefresh: (() -> Void)?
    var onOnlineRefresh: (() -> Void)? = nil
    @State private var isChartExpanded = false
    @State private var isCreditsExpanded = false
    private var strings: AppLocalization {
        .shared
    }

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let now = Date()
        let availableCredits = snapshot.credits.filter { ($0.expiresAt ?? .distantFuture) > now }
        VStack(alignment: .leading, spacing: 5) {
            header

            if case .failed(let message) = snapshot.state {
                Label {
                    Text(message)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                } icon: {
                    Image(systemName: "exclamationmark.triangle.fill")
                }
                .font(.callout)
                .foregroundStyle(.red)
            } else if snapshot.items.isEmpty && snapshot.chart == nil && availableCredits.isEmpty {
                Text(strings.text(.noUsageData))
                    .font(.callout)
                    .foregroundStyle(.secondary)
            } else if !snapshot.items.isEmpty || !availableCredits.isEmpty {
                UsageMetricsView(items: snapshot.items, credits: availableCredits,
                                 language: language, isExpanded: $isCreditsExpanded)
            }

            if let chart = snapshot.chart, snapshot.items.isEmpty || isChartExpanded {
                TokenUsageChartView(chart: chart, language: language, chartMode: chartMode)
                    .padding(.top, 2)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(
            RoundedRectangle(cornerRadius: UB.Radius.card, style: .continuous)
                .fill(UB.Canvas.cardBackground)
        )
        .overlay(
            RoundedRectangle(cornerRadius: UB.Radius.card, style: .continuous)
                .stroke(UB.Canvas.separator.opacity(0.7), lineWidth: 0.5)
        )
        .shadow(color: Color.black.opacity(0.02), radius: 1, y: 1)
    }

    private var badgeColor: String? {
        // Earlier CLI readers cached the monthly reset date in blue or purple.
        if let tint = snapshot.badgeColor?.lowercased(), ["blue", "purple"].contains(tint),
           snapshot.items.contains(where: { UsageMeter.grokMonthlyPools.contains($0.id) || $0.id == "grok-ondemand" }) {
            return "yellow"
        }
        return snapshot.badgeColor
    }

    private var header: some View {
        HStack(spacing: 6) {
            BrandTile(iconURL: snapshot.iconURL, fallbackName: snapshot.displayName, size: 20)
            Text(snapshot.displayName)
                .font(UB.Font.cardTitle)
                .lineLimit(1)
                .layoutPriority(1)
                .help(snapshot.displayName)
            if let badge = snapshot.badge {
                PlanTag(text: badge, colorName: badgeColor)
                    .lineLimit(1)
                    .help(badge)
            }
            if case .failed = snapshot.state {
                Text(strings.text(.errorBadge))
                    .font(.system(size: 10, weight: .medium))
                    .foregroundStyle(.red)
                    .padding(.horizontal, 5)
                    .background(Color.red.opacity(0.10), in: Capsule())
            }
            Spacer(minLength: 2)
            HStack(spacing: 5) {
                if let onOnlineRefresh {
                    Button(action: onOnlineRefresh) {
                        Text(strings.text(.refreshOnline))
                    }
                    .controlSize(.small)
                    .disabled(snapshot.state == .loading)
                    .help(strings.text(.refreshOnlineHelp))
                    .accessibilityIdentifier("usageboard.onlineRefresh")
                }
                if snapshot.chart != nil && !snapshot.items.isEmpty {
                    let title = strings.text(isChartExpanded ? .collapseTokenStats : .expandTokenStats)
                    Button {
                        withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.18)) {
                            isChartExpanded.toggle()
                        }
                    } label: {
                        Image(systemName: "chart.bar")
                            .font(.system(size: 12, weight: .medium))
                            .frame(width: 22, height: 22)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.borderless)
                    .foregroundStyle(isChartExpanded ? Color.accentColor : Color.secondary)
                    .help(title)
                    .accessibilityLabel(title)
                    .accessibilityValue(strings.disclosureState(isExpanded: isChartExpanded))
                    .accessibilityIdentifier("usageboard.toggleStats")
                }
                stateView
            }
            .fixedSize(horizontal: true, vertical: false)
        }
    }

    @ViewBuilder
    private var stateView: some View {
        switch snapshot.state {
        case .idle:
            Text(strings.text(.waitingRefresh))
                .font(UB.Font.countdown)
                .foregroundStyle(.secondary)
        case .loading:
            ProgressView()
                .controlSize(.small)
        case .ready, .failed:
            CountdownLabel(target: nextRefreshAt)
            Button {
                onRefresh?()
            } label: {
                Image(systemName: "arrow.clockwise")
                    .font(.system(size: 11))
                    .frame(width: 22, height: 22)
            }
            .buttonStyle(.borderless)
            .foregroundStyle(.secondary)
            .help(strings.text(.refresh))
            .accessibilityLabel("\(strings.text(.refresh)) \(snapshot.displayName)")
        }
    }

}
