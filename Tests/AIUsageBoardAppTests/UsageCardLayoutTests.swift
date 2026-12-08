import AppKit
import SwiftUI
import AIUsageBoardCore
import XCTest
@testable import AIUsageBoardApp

final class UsageCardLayoutTests: XCTestCase {
    @MainActor
    func testPairedMetricsAreShorterAtDashboardWidthAndActionsShareTheHeader() async {
        let reset = Date().addingTimeInterval(7200)
        let items = (1...4).map {
            UsageItem(id: String($0), name: "Usage \($0)", used: 40, limit: 100, displayStyle: .percent, resetAt: reset)
        }
        let card = PluginSnapshot(id: UUID(), displayName: "Claude", state: .ready, items: items, badge: "Pro",
                                  chart: .init(period: "7d", bucketUnit: "day", buckets: []))

        func height(width: CGFloat, manual: Bool) async -> CGFloat {
            let view = NSHostingView(rootView: PluginGroupView(snapshot: card, language: .en, chartMode: .line,
                nextRefreshAt: reset, onRefresh: {}, onOnlineRefresh: manual ? {} : nil)
                .frame(width: width).fixedSize(horizontal: false, vertical: true))
            let window = NSWindow(contentRect: .init(x: 0, y: 0, width: width, height: 200),
                                  styleMask: [.borderless], backing: .buffered, defer: false)
            window.contentView = view
            defer { window.contentView = nil }
            try? await Task.sleep(for: .milliseconds(100))
            view.layoutSubtreeIfNeeded()
            XCTAssertEqual(view.fittingSize.width, width, accuracy: 1)
            return view.fittingSize.height
        }

        let narrow = await height(width: 340, manual: true)
        let wide = await height(width: 500, manual: true)
        let withoutManual = await height(width: 500, manual: false)
        XCTAssertLessThan(wide, narrow)
        XCTAssertLessThanOrEqual(wide, withoutManual + 3)
    }

    func testPopoverLeavesRoomForWindowEdgesOnSmallScreens() {
        XCTAssertEqual(PopoverLayout.width(for: 1080), PopoverLayout.width)
        XCTAssertLessThan(PopoverLayout.width(for: 420), 420)
    }
}
