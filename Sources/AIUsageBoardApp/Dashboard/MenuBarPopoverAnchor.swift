import AppKit
import Combine

@MainActor
struct MenuBarPopoverAnchor {
    let screen: NSScreen
    private let centerX: CGFloat
    private let menuBottom: CGFloat

    var availableHeight: CGFloat {
        let visible = screen.visibleFrame
        return max(0, min(menuBottom, visible.maxY) - visible.minY)
    }

    init?(button: NSView, clickLocation: NSPoint?) {
        guard let window = button.window else { return nil }
        let rect = window.convertToScreen(button.convert(button.bounds, to: nil))
        let clickedScreen = clickLocation.flatMap { point in
            NSScreen.screens.first { $0.frame.contains(point) }
        }
        guard let screen = clickedScreen ?? window.screen ?? NSScreen.main else { return nil }
        self.screen = screen
        // A menu bar item can be mirrored on a different display from its backing window.
        if screen.frame.contains(NSPoint(x: rect.midX, y: rect.midY)) {
            centerX = rect.midX
            menuBottom = rect.minY
        } else {
            centerX = clickLocation?.x ?? screen.visibleFrame.midX
            menuBottom = screen.frame.maxY - NSStatusBar.system.thickness
        }
    }

    func show(_ popover: NSPopover, below button: NSView) -> AnyCancellable? {
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: button.isFlipped ? .maxY : .minY)
        guard let window = popover.contentViewController?.view.window else { return nil }
        position(window)
        let center = NotificationCenter.default
        // AppKit can move the popover again when SwiftUI reports its measured content size.
        return center.publisher(for: NSWindow.didResizeNotification, object: window)
            .merge(with: center.publisher(for: NSWindow.didMoveNotification, object: window))
            .receive(on: DispatchQueue.main)
            .sink { [weak window] _ in
                if let window, window.isVisible { position(window) }
            }
    }

    private func position(_ window: NSWindow) {
        let visible = screen.visibleFrame
        let frame = window.frame
        let top = min(menuBottom, visible.maxY)
        let x = max(visible.minX, min(centerX - frame.width / 2, visible.maxX - frame.width))
        let y = max(visible.minY, top - frame.height)
        if abs(frame.minX - x) > 0.5 || abs(frame.minY - y) > 0.5 {
            window.setFrameOrigin(NSPoint(x: x, y: y))
        }
    }
}
