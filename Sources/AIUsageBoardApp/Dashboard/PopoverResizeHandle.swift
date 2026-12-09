import AppKit
import SwiftUI

struct PopoverResizeHandle: NSViewRepresentable {
    var onResize: (CGFloat) -> Void
    var onResizeEnd: () -> Void

    func makeNSView(context: Context) -> HandleView {
        HandleView()
    }

    func updateNSView(_ view: HandleView, context: Context) {
        view.onResize = onResize
        view.onResizeEnd = onResizeEnd
        view.toolTip = AppLocalization.shared.text(.resizePopover)
    }

    final class HandleView: NSView {
        var onResize: ((CGFloat) -> Void)?
        var onResizeEnd: (() -> Void)?
        private var dragStart: (pointerY: CGFloat, contentHeight: CGFloat)?

        override func resetCursorRects() {
            addCursorRect(bounds, cursor: .resizeUpDown)
        }

        override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

        override func mouseDown(with event: NSEvent) {
            guard let window else { return }
            dragStart = (screenY(of: event, in: window), window.contentRect(forFrameRect: window.frame).height)
        }

        override func mouseDragged(with event: NSEvent) {
            guard let window, let dragStart else { return }
            onResize?(dragStart.contentHeight + dragStart.pointerY - screenY(of: event, in: window))
        }

        override func mouseUp(with event: NSEvent) {
            dragStart = nil
            onResizeEnd?()
        }

        private func screenY(of event: NSEvent, in window: NSWindow) -> CGFloat {
            // The popover grows from the top, so use screen coordinates as the bottom moves.
            window.convertToScreen(NSRect(origin: event.locationInWindow, size: .zero)).minY
        }
    }
}
