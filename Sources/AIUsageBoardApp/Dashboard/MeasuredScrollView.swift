import SwiftUI

struct MeasuredScrollView<Content: View>: View {
    var maxHeight: CGFloat
    @ViewBuilder var content: Content
    @State private var contentHeight: CGFloat = 0

    var body: some View {
        let viewportHeight = min(contentHeight > 0 ? contentHeight : 100, max(maxHeight, 0))
        ScrollView {
            content
                .background(
                    GeometryReader { proxy in
                        Color.clear.preference(key: ContentHeightKey.self, value: proxy.size.height)
                    }
                )
        }
        .scrollIndicators(contentHeight > viewportHeight ? .visible : .hidden, axes: .vertical)
        .frame(height: viewportHeight)
        .onPreferenceChange(ContentHeightKey.self) { height in
            if height > 0, abs(contentHeight - height) > 1 {
                contentHeight = height
            }
        }
    }
}

struct ContentHeightKey: PreferenceKey {
    static let defaultValue: CGFloat = 0

    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}
