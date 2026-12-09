import AppKit
import SwiftUI
import AIUsageBoardCore

// MARK: - Environment Key

private struct OpenSettingsKey: EnvironmentKey {
    nonisolated(unsafe) static let defaultValue: () -> Void = {}
}

extension EnvironmentValues {
    var openSettings: () -> Void {
        get { self[OpenSettingsKey.self] }
        set { self[OpenSettingsKey.self] = newValue }
    }
}

struct OverviewView: View {
    @ObservedObject var store: AIUsageBoardStore
    var maximumHeight: CGFloat
    @State private var headerHeight: CGFloat = 39
    @State private var dashboardContentHeight: CGFloat = 0
    @State private var draggedHeight: CGFloat?

    private var heightLimit: CGFloat {
        let savedHeight = PopoverLayout.maximumHeight(for: maximumHeight, percent: store.configuration.popoverMaximumHeightPercent)
        return PopoverLayout.resizeHeight(draggedHeight ?? savedHeight, maximumHeight: maximumHeight)
    }

    private var fittedHeightLimit: CGFloat {
        guard dashboardContentHeight > 0 else { return maximumHeight }
        return min(headerHeight + dashboardContentHeight + PopoverLayout.resizeHandleHeight, maximumHeight)
    }

    var body: some View {
        VStack(spacing: 0) {
            VStack(spacing: 0) {
                HStack(spacing: 8) {
                    AppIconSquircle(size: 22)
                    Text(AppIdentity.name)
                        .font(UB.Font.popoverTitle)
                        .tracking(-0.1)
                    Spacer()
                    if store.configuration.showUpdateBadge, let info = store.availableUpdate {
                        UpdateBadgeButton(info: info, store: store)
                    }
                    Button {
                        store.refreshAll()
                    } label: {
                        Image(systemName: "arrow.clockwise")
                            .font(.system(size: 13, weight: .medium))
                            .frame(width: 24, height: 24)
                    }
                    .buttonStyle(.borderless)
                    .help(AppLocalization.shared.text(.refresh))
                    .accessibilityLabel(AppLocalization.shared.text(.refresh))
                    SettingsButton(iconSize: 13, buttonSize: 24)
                    QuitButton(iconSize: 13, buttonSize: 24)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 7)

                Divider()
            }
            .background(
                GeometryReader { proxy in
                    Color.clear.preference(key: PopoverHeaderHeightKey.self, value: proxy.size.height)
                }
            )

            DashboardView(
                store: store,
                mode: store.configuration.overviewDisplayMode,
                maximumHeight: PopoverLayout.dashboardMaximumHeight(
                    popoverMaximumHeight: heightLimit,
                    headerHeight: headerHeight
                )
            )

            PopoverResizeHandle(
                onResize: { draggedHeight = PopoverLayout.resizeHeight($0, maximumHeight: fittedHeightLimit) },
                onResizeEnd: saveResize
            )
            .frame(maxWidth: .infinity)
            .frame(height: PopoverLayout.resizeHandleHeight)
        }
        .frame(maxHeight: heightLimit)
        // Keep the hosting window's maximum height tied to the current content,
        // so a shorter tab can shrink a popover that previously grew taller.
        .fixedSize(horizontal: false, vertical: true)
        .onPreferenceChange(PopoverHeaderHeightKey.self) { height in
            if height > 0, abs(headerHeight - height) > 0.5 {
                headerHeight = height
            }
        }
        .onPreferenceChange(ContentHeightKey.self) { height in
            if abs(dashboardContentHeight - height) > 1 {
                dashboardContentHeight = height
            }
        }
    }

    private func saveResize() {
        guard let draggedHeight, maximumHeight > 0 else { return }
        self.draggedHeight = nil
        // Reaching the full content height restores automatic sizing for other tabs too.
        let percent = draggedHeight >= fittedHeightLimit - 1 ? 100 : Int((draggedHeight / maximumHeight * 100).rounded())
        if store.configuration.popoverMaximumHeightPercent != percent {
            store.configuration.popoverMaximumHeightPercent = percent
            store.persistConfiguration()
        }
    }
}

enum PopoverLayout {
    static let width: CGFloat = 540
    static let initialHeight: CGFloat = 400
    static let initialVerticalInset: CGFloat = 32
    static let resizeHandleHeight: CGFloat = 14

    static func width(for visibleScreenWidth: CGFloat) -> CGFloat {
        // Keep the popover's native window border inside narrow displays.
        min(width, max(1, visibleScreenWidth - 32))
    }

    static func maximumHeight(
        for availableHeight: CGFloat,
        percent: Int = AppConfiguration.popoverMaximumHeightRange.upperBound
    ) -> CGFloat {
        max(availableHeight, 0) * CGFloat(percent) / 100
    }

    @MainActor
    static func maximumContentHeight(for window: NSWindow, windowHeightLimit: CGFloat) -> CGFloat {
        let frame = window.frame
        let chromeHeight = max(frame.height - window.contentRect(forFrameRect: frame).height, 0)
        return max(windowHeightLimit - chromeHeight, 0)
    }

    static func dashboardMaximumHeight(popoverMaximumHeight: CGFloat, headerHeight: CGFloat) -> CGFloat {
        max(popoverMaximumHeight - max(headerHeight, 0) - resizeHandleHeight, 0)
    }

    static func resizeHeight(_ height: CGFloat, maximumHeight: CGFloat) -> CGFloat {
        min(max(height, 120), max(maximumHeight, 0))
    }
}

private struct PopoverHeaderHeightKey: PreferenceKey {
    static let defaultValue: CGFloat = 0

    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

/// 有新版本时显示在刷新按钮前的更新图标，点击打开更新提示。
struct UpdateBadgeButton: View {
    let info: UpdateInfo
    let store: AIUsageBoardStore

    var body: some View {
        Button {
            UpdatePrompt.present(info: info, store: store)
        } label: {
            Image(systemName: "arrow.up.circle")
                .font(.system(size: 13, weight: .medium))
                .frame(width: 24, height: 24)
        }
        .buttonStyle(.borderless)
        .disabled(store.isUpdating || store.isCheckingForUpdates)
        .help(AppLocalization.shared.updateAvailableTitle(latestVersion: info.latestVersion))
        .accessibilityLabel(AppLocalization.shared.updateAvailableTitle(latestVersion: info.latestVersion))
    }
}

struct SettingsButton: View {
    @Environment(\.openSettings) private var openSettings
    var iconSize: CGFloat = 13
    var buttonSize: CGFloat = 24

    var body: some View {
        Button {
            openSettings()
        } label: {
            Image(systemName: "gear")
                .font(.system(size: iconSize, weight: .medium))
                .frame(width: buttonSize, height: buttonSize)
        }
        .buttonStyle(.borderless)
        .help(AppLocalization.shared.text(.settingsWindowTitle))
        .accessibilityLabel(AppLocalization.shared.text(.settingsWindowTitle))
    }
}

struct QuitButton: View {
    var iconSize: CGFloat = 13
    var buttonSize: CGFloat = 24
    private var strings: AppLocalization {
        .shared
    }

    var body: some View {
        Button {
            NSApp.terminate(nil)
        } label: {
            Image(systemName: "power")
                .font(.system(size: iconSize, weight: .medium))
                .frame(width: buttonSize, height: buttonSize)
        }
        .buttonStyle(.borderless)
        .help(strings.text(.quitApp))
        .accessibilityLabel(strings.text(.quitApp))
    }
}
