import SwiftUI

/// Ambient soft pastel backdrop so Liquid Glass surfaces refract subtle light.
struct LiquidGlassBackdrop: View {
    let enabled: Bool

    var body: some View {
        ZStack {
            if enabled {
                Color(red: 0.95, green: 0.96, blue: 0.98)
                Circle()
                    .fill(Color.blue.opacity(0.20))
                    .frame(width: 280, height: 280)
                    .blur(radius: 65)
                    .offset(x: -110, y: -260)
                Circle()
                    .fill(Color.orange.opacity(0.16))
                    .frame(width: 240, height: 240)
                    .blur(radius: 60)
                    .offset(x: 130, y: -180)
                Circle()
                    .fill(Color.purple.opacity(0.18))
                    .frame(width: 280, height: 280)
                    .blur(radius: 70)
                    .offset(x: 100, y: 240)
                Circle()
                    .fill(Color.mint.opacity(0.15))
                    .frame(width: 220, height: 220)
                    .blur(radius: 60)
                    .offset(x: -100, y: 220)
            } else {
                Color(red: 0.97, green: 0.96, blue: 0.95)
            }
        }
        .ignoresSafeArea()
    }
}

struct GlassCardModifier: ViewModifier {
    let enabled: Bool
    var radius: CGFloat = 20

    func body(content: Content) -> some View {
        if enabled {
            content
                .padding(15)
                .background(RoundedRectangle(cornerRadius: radius, style: .continuous).fill(.ultraThinMaterial))
                .overlay(
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .strokeBorder(Color.white.opacity(0.75), lineWidth: 1)
                )
                .shadow(color: Color.black.opacity(0.06), radius: 14, x: 0, y: 6)
        } else {
            content
                .padding(15)
                .background(RoundedRectangle(cornerRadius: radius, style: .continuous).fill(Color.white))
                .overlay(
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .strokeBorder(Color.black.opacity(0.06), lineWidth: 1)
                )
        }
    }
}

extension View {
    func liquidGlassCard(enabled: Bool = true, radius: CGFloat = 20) -> some View {
        modifier(GlassCardModifier(enabled: enabled, radius: radius))
    }
}
