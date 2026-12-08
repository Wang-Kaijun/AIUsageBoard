import SwiftUI

struct PlanTag: View {
    var text: String

    var body: some View {
        Text(text)
            .font(UB.Font.caption2.weight(.semibold))
            .foregroundStyle(UB.Text.supporting)
            .padding(.horizontal, 5)
            .padding(.vertical, 1.5)
            .background(
                RoundedRectangle(cornerRadius: 4, style: .continuous)
                    .fill(Color.primary.opacity(0.10))
            )
    }
}
