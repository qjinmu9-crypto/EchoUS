import SwiftUI

struct PhonemePose {
    let ipa: String
    let isVowel: Bool
    let voiced: Bool
    let nasal: Bool
    let isFricative: Bool
    let jaw: CGFloat
    let lipRound: CGFloat
    let tipX: CGFloat
    let tipY: CGFloat
    let bodyX: CGFloat
    let bodyY: CGFloat
    let tip: String

    static func pose(for arpa: String) -> PhonemePose {
        switch arpa {
        case "IY": return PhonemePose(ipa: "i", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.16, lipRound: 0, tipX: 98, tipY: 108, bodyX: 126, bodyY: 74, tip: "高前展唇元音（sheep）：舌前抬高，嘴角微拉。")
        case "IH": return PhonemePose(ipa: "ɪ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.28, lipRound: 0, tipX: 102, tipY: 114, bodyX: 130, bodyY: 88, tip: "次高前松元音（ship）：比 /i/ 更放松短促。")
        case "EH": return PhonemePose(ipa: "ɛ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.52, lipRound: 0, tipX: 100, tipY: 124, bodyX: 134, bodyY: 106, tip: "中前元音（bed）：开口约一指宽，舌前放平。")
        case "AE": return PhonemePose(ipa: "æ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.84, lipRound: 0, tipX: 96, tipY: 136, bodyX: 132, bodyY: 122, tip: "梅花音（cat/bad）：下巴明显下拉张大口。")
        case "AA": return PhonemePose(ipa: "ɑ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.86, lipRound: 0.1, tipX: 112, tipY: 136, bodyX: 176, bodyY: 124, tip: "低后元音（father）：张大口，舌身后缩。")
        case "AO": return PhonemePose(ipa: "ɔ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.72, lipRound: 0.55, tipX: 116, tipY: 130, bodyX: 180, bodyY: 114, tip: "后圆唇（water/thought）：嘴唇微圆，舌根后缩。")
        case "AH": return PhonemePose(ipa: "ʌ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.56, lipRound: 0, tipX: 108, tipY: 124, bodyX: 154, bodyY: 112, tip: "重读央元音（cup）：口腔放松半开短促。")
        case "ER": return PhonemePose(ipa: "ɝ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.38, lipRound: 0.62, tipX: 130, tipY: 84, bodyX: 162, bodyY: 88, tip: "美音卷舌元音（bird/water）：舌尖向后上卷不碰上颚，嘴唇微圆。")
        case "UW": return PhonemePose(ipa: "u", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.18, lipRound: 0.95, tipX: 122, tipY: 118, bodyX: 186, bodyY: 74, tip: "高后圆唇（food）：双唇前突出小圆孔。")
        case "UH": return PhonemePose(ipa: "ʊ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.30, lipRound: 0.65, tipX: 118, tipY: 120, bodyX: 178, bodyY: 88, tip: "次高后圆唇（book）：比 /u/ 更放松。")
        case "EY": return PhonemePose(ipa: "eɪ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.40, lipRound: 0, tipX: 102, tipY: 118, bodyX: 132, bodyY: 96, tip: "双元音（say）：舌前平滑上滑至 /ɪ/。")
        case "AY": return PhonemePose(ipa: "aɪ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.78, lipRound: 0, tipX: 104, tipY: 132, bodyX: 146, bodyY: 120, tip: "双元音（write）：大开口起音滑向高前 /ɪ/。")
        case "OW": return PhonemePose(ipa: "oʊ", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.44, lipRound: 0.85, tipX: 118, tipY: 122, bodyX: 182, bodyY: 96, tip: "双元音（go）：圆唇起音继续收圆。")
        case "TH": return PhonemePose(ipa: "θ", isVowel: false, voiced: false, nasal: false, isFricative: true, jaw: 0.24, lipRound: 0, tipX: 68, tipY: 104, bodyX: 132, bodyY: 106, tip: "清咬舌音（think）：舌尖轻夹上下门牙之间吹气，声带不振！")
        case "DH": return PhonemePose(ipa: "ð", isVowel: false, voiced: true, nasal: false, isFricative: true, jaw: 0.24, lipRound: 0, tipX: 68, tipY: 104, bodyX: 132, bodyY: 106, tip: "浊咬舌音（this/the）：舌尖轻夹齿间，同时声带振动。")
        case "S":  return PhonemePose(ipa: "s", isVowel: false, voiced: false, nasal: false, isFricative: true, jaw: 0.16, lipRound: 0, tipX: 94, tipY: 80, bodyX: 138, bodyY: 96, tip: "清齿龈擦音（sink）：舌尖靠近上齿龈留窄缝（不露齿外）。")
        case "Z":  return PhonemePose(ipa: "z", isVowel: false, voiced: true, nasal: false, isFricative: true, jaw: 0.16, lipRound: 0, tipX: 94, tipY: 80, bodyX: 138, bodyY: 96, tip: "浊齿龈擦音（zoo）：与 /s/ 同舌位，声带振动。")
        case "SH": return PhonemePose(ipa: "ʃ", isVowel: false, voiced: false, nasal: false, isFricative: true, jaw: 0.22, lipRound: 0.6, tipX: 112, tipY: 76, bodyX: 146, bodyY: 84, tip: "清腭龈擦音（ship）：舌叶抬向硬腭前部，嘴唇微撅。")
        case "ZH": return PhonemePose(ipa: "ʒ", isVowel: false, voiced: true, nasal: false, isFricative: true, jaw: 0.22, lipRound: 0.6, tipX: 112, tipY: 76, bodyX: 146, bodyY: 84, tip: "浊腭龈擦音（measure）：与 /ʃ/ 同口型，声带振动。")
        case "T_FLAP", "D_FLAP":
            return PhonemePose(ipa: "ɾ", isVowel: false, voiced: true, nasal: false, isFricative: false, jaw: 0.24, lipRound: 0, tipX: 96, tipY: 74, bodyX: 144, bodyY: 96, tip: "美音闪音 Flap-T（water/better）：舌尖极轻极快轻弹上齿龈即离！")
        case "T_GLOTTAL":
            return PhonemePose(ipa: "ʔ", isVowel: false, voiced: false, nasal: false, isFricative: false, jaw: 0.22, lipRound: 0, tipX: 96, tipY: 74, bodyX: 152, bodyY: 102, tip: "美音喉塞音（button/written）：声门短促一卡再接鼻音 n。")
        case "T", "D", "L":
            return PhonemePose(ipa: arpa.lowercased(), isVowel: false, voiced: arpa != "T", nasal: false, isFricative: false, jaw: 0.18, lipRound: 0, tipX: 95, tipY: 70, bodyX: 142, bodyY: 94, tip: "齿龈音：舌尖抵住上齿龈。")
        case "K", "G":
            return PhonemePose(ipa: arpa == "G" ? "ɡ" : "k", isVowel: false, voiced: arpa == "G", nasal: false, isFricative: false, jaw: 0.26, lipRound: 0, tipX: 116, tipY: 122, bodyX: 186, bodyY: 66, tip: "软腭爆破音：舌根高抬贴紧软腭后爆破。")
        case "NG":
            return PhonemePose(ipa: "ŋ", isVowel: false, voiced: true, nasal: true, isFricative: false, jaw: 0.26, lipRound: 0, tipX: 118, tipY: 124, bodyX: 186, bodyY: 68, tip: "后鼻音（think/ring）：舌根贴软腭，气流走鼻腔。")
        case "M", "N":
            return PhonemePose(ipa: arpa.lowercased(), isVowel: false, voiced: true, nasal: true, isFricative: false, jaw: 0.12, lipRound: 0, tipX: arpa == "N" ? 95 : 108, tipY: arpa == "N" ? 70 : 116, bodyX: 146, bodyY: 98, tip: "鼻音：软腭下垂，声带振动气流从鼻腔流出。")
        case "R":
            return PhonemePose(ipa: "ɹ", isVowel: false, voiced: true, nasal: false, isFricative: false, jaw: 0.30, lipRound: 0.65, tipX: 128, tipY: 82, bodyX: 162, bodyY: 88, tip: "美音卷舌音（write/car）：舌尖后卷悬空不碰上颚，嘴唇微圆。")
        default:
            return PhonemePose(ipa: PhonemeEngine.shared.displayIPA[arpa] ?? "ə", isVowel: true, voiced: true, nasal: false, isFricative: false, jaw: 0.34, lipRound: 0, tipX: 108, tipY: 116, bodyX: 152, bodyY: 102, tip: "中央放松口型，自然过渡。")
        }
    }
}

struct ArticulatorSheetView: View {
    let word: String
    let arpaPhones: [String]
    @ObservedObject var ttsManager: TTSManager
    @Environment(\.dismiss) private var dismiss

    @State private var activeIdx: Int = 0
    @State private var animTask: Task<Void, Never>?

    private var currentPose: PhonemePose {
        guard !arpaPhones.isEmpty else { return PhonemePose.pose(for: "AX") }
        let idx = min(max(0, activeIdx), arpaPhones.count - 1)
        return PhonemePose.pose(for: arpaPhones[idx])
    }

    var body: some View {
        NavigationView {
            VStack(spacing: 12) {
                HStack {
                    Text(word).font(.title2.bold())
                    Text("/\(PhonemeEngine.shared.teachingIPA(for: arpaPhones))/")
                        .font(.system(.subheadline, design: .monospaced))
                        .foregroundColor(.blue)
                    Spacer()
                }
                .padding(.horizontal, 16)

                // Clickable Consonant / Vowel pills
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(Array(arpaPhones.enumerated()), id: \.offset) { idx, arpa in
                            let p = PhonemePose.pose(for: arpa)
                            let selected = idx == activeIdx
                            Button {
                                withAnimation(.easeInOut(duration: 0.22)) { activeIdx = idx }
                            } label: {
                                VStack(spacing: 2) {
                                    Text(p.ipa).font(.system(.headline, design: .monospaced))
                                    Text(p.isVowel ? "元音" : "辅音").font(.caption2)
                                }
                                .padding(.horizontal, 12).padding(.vertical, 6)
                                .foregroundColor(p.isVowel ? .orange : .indigo)
                                .background((p.isVowel ? Color.orange : Color.indigo).opacity(0.14), in: RoundedRectangle(cornerRadius: 12))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 12)
                                        .stroke(selected ? (p.isVowel ? Color.orange : Color.indigo) : .clear, lineWidth: 2)
                                )
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(.horizontal, 16)
                }

                // Midsagittal Vocal Tract Canvas
                VocalTractCanvas(pose: currentPose)
                    .frame(height: 215)
                    .padding(.horizontal, 12)
                    .background(Color.white.opacity(0.85), in: RoundedRectangle(cornerRadius: 18))
                    .padding(.horizontal, 16)

                Text(currentPose.tip)
                    .font(.subheadline)
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color.blue.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
                    .padding(.horizontal, 16)

                HStack(spacing: 10) {
                    Button {
                        playWithAnimation(slow: false)
                    } label: {
                        Text("🔊 播放整词 + 舌位动画")
                            .font(.subheadline.bold())
                            .foregroundColor(.white)
                            .frame(maxWidth: .infinity).padding(.vertical, 12)
                            .background(Color.blue, in: RoundedRectangle(cornerRadius: 14))
                    }
                    Button {
                        playWithAnimation(slow: true)
                    } label: {
                        Text("🐢 慢速")
                            .font(.subheadline.bold())
                            .padding(.horizontal, 16).padding(.vertical, 12)
                            .background(Color.gray.opacity(0.15), in: RoundedRectangle(cornerRadius: 14))
                    }
                }
                .padding(.horizontal, 16)
                Spacer()
            }
            .padding(.top, 10)
            .navigationTitle("👅 舌位示意图")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("关闭") { dismiss() }
                }
            }
            .onDisappear { animTask?.cancel() }
        }
    }

    private func playWithAnimation(slow: Bool) {
        animTask?.cancel()
        ttsManager.speak(word, slow: slow)
        guard !arpaPhones.isEmpty else { return }
        activeIdx = 0
        let interval = slow ? 0.36 : 0.22
        let count = arpaPhones.count
        animTask = Task { @MainActor in
            for step in 1..<count {
                try? await Task.sleep(nanoseconds: UInt64(interval * 1_000_000_000))
                if Task.isCancelled { break }
                withAnimation(.easeInOut(duration: interval * 0.85)) {
                    activeIdx = step
                }
            }
        }
    }
}

private struct VocalTractCanvas: View {
    let pose: PhonemePose

    var body: some View {
        GeometryReader { geo in
            let sx = geo.size.width / 320.0
            let sy = geo.size.height / 212.0
            let jawDrop = pose.jaw * 26.0

            ZStack(alignment: .topLeading) {
                Canvas { ctx, _ in
                    ctx.scaleBy(x: sx, y: sy)

                    // Palate & Alveolar ridge
                    var palate = Path()
                    palate.move(to: CGPoint(x: 76, y: 74))
                    palate.addQuadCurve(to: CGPoint(x: 114, y: 60), control: CGPoint(x: 95, y: 62))
                    palate.addQuadCurve(to: CGPoint(x: 190, y: 56), control: CGPoint(x: 152, y: 46))
                    palate.addLine(to: CGPoint(x: 186, y: 64))
                    palate.addQuadCurve(to: CGPoint(x: 114, y: 68), control: CGPoint(x: 152, y: 55))
                    palate.addQuadCurve(to: CGPoint(x: 80, y: 82), control: CGPoint(x: 96, y: 71))
                    palate.closeSubpath()
                    ctx.fill(palate, with: .color(Color.orange.opacity(0.45)))

                    // Upper & lower teeth
                    let upperTooth = CGRect(x: 74, y: 80, width: 8, height: 20)
                    ctx.fill(Path(roundedRect: upperTooth, cornerRadius: 2), with: .color(.white))
                    ctx.stroke(Path(roundedRect: upperTooth, cornerRadius: 2), with: .color(.gray), lineWidth: 1)

                    let lowerTooth = CGRect(x: 74, y: 108 + jawDrop, width: 8, height: 18)
                    ctx.fill(Path(roundedRect: lowerTooth, cornerRadius: 2), with: .color(.white))
                    ctx.stroke(Path(roundedRect: lowerTooth, cornerRadius: 2), with: .color(.gray), lineWidth: 1)

                    // Lips
                    let lipX = 52 - pose.lipRound * 10
                    ctx.fill(Path(ellipseIn: CGRect(x: lipX, y: 80, width: 20, height: 15)), with: .color(Color.pink.opacity(0.6)))
                    ctx.fill(Path(ellipseIn: CGRect(x: lipX, y: 110 + jawDrop, width: 20, height: 15)), with: .color(Color.pink.opacity(0.6)))

                    // Tongue Bezier
                    var tongue = Path()
                    tongue.move(to: CGPoint(x: 102, y: 148 + jawDrop * 0.4))
                    tongue.addCurve(
                        to: CGPoint(x: pose.tipX, y: pose.tipY),
                        control1: CGPoint(x: pose.tipX - 8, y: pose.tipY + 18),
                        control2: CGPoint(x: pose.tipX - 6, y: pose.tipY - 2)
                    )
                    tongue.addCurve(
                        to: CGPoint(x: pose.bodyX, y: pose.bodyY),
                        control1: CGPoint(x: (pose.tipX + pose.bodyX) * 0.5, y: min(pose.tipY, pose.bodyY) - 6),
                        control2: CGPoint(x: pose.bodyX - 14, y: pose.bodyY - 4)
                    )
                    tongue.addCurve(
                        to: CGPoint(x: 196, y: 198),
                        control1: CGPoint(x: pose.bodyX + 26, y: pose.bodyY + 8),
                        control2: CGPoint(x: 204, y: pose.bodyY + 34)
                    )
                    tongue.addLine(to: CGPoint(x: 166, y: 198))
                    tongue.closeSubpath()
                    ctx.fill(tongue, with: .color(Color.pink.opacity(0.88)))
                    ctx.stroke(tongue, with: .color(Color.red.opacity(0.8)), lineWidth: 1.5)

                    // Airflow line
                    var air = Path()
                    if pose.nasal {
                        air.move(to: CGPoint(x: 210, y: 150))
                        air.addQuadCurve(to: CGPoint(x: 70, y: 46), control: CGPoint(x: 200, y: 40))
                    } else {
                        air.move(to: CGPoint(x: 208, y: 160))
                        air.addQuadCurve(to: CGPoint(x: 44, y: 98 + jawDrop * 0.2), control: CGPoint(x: pose.bodyX, y: max(66, pose.bodyY - 12)))
                    }
                    ctx.stroke(air, with: .color(pose.isFricative ? .red : .blue), style: StrokeStyle(lineWidth: 2.2, dash: [5, 4]))
                }

                // IPA & Voicing overlay badges
                HStack {
                    Text("/\(pose.ipa)/")
                        .font(.system(.headline, design: .monospaced).bold())
                        .padding(.horizontal, 10).padding(.vertical, 4)
                        .background(Color.white.opacity(0.9), in: RoundedRectangle(cornerRadius: 8))
                    Spacer()
                    Text(pose.voiced ? "🔊 浊音（声带振）" : "🔇 清音（不振动）")
                        .font(.caption2.bold())
                        .foregroundColor(pose.voiced ? .blue : .secondary)
                        .padding(.horizontal, 8).padding(.vertical, 4)
                        .background(Color.white.opacity(0.9), in: Capsule())
                }
                .padding(10)
            }
        }
    }
}
