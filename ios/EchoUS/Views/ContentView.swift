import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @StateObject private var store = EchoUSStore()
    @StateObject private var modelManager = ModelManager()
    @StateObject private var recorder = AudioRecorder()

    @State private var selectedTab: Int = 0
    @State private var toastText: String?

    var body: some View {
        ZStack(alignment: .bottom) {
            LiquidGlassBackdrop(enabled: store.liquidGlass)

            Group {
                switch selectedTab {
                case 0: DraftInputView(store: store, onStartPractice: { selectedTab = 1 })
                case 1: PracticeView(store: store, modelManager: modelManager, recorder: recorder, onEvaluated: { selectedTab = 2 }, showToast: showToast)
                case 2: ResultAndMistakesView(store: store, onAskAI: { prompt in
                    selectedTab = 3
                    Task { await store.sendMessage(prompt) }
                }, showToast: showToast)
                case 3: AgentChatView(store: store, onOpenSettings: { selectedTab = 4 })
                default: SettingsView(store: store, modelManager: modelManager, showToast: showToast)
                }
            }
            .padding(.bottom, 76)

            // Floating Liquid Glass 5-Tab Bar
            floatingTabBar
                .padding(.horizontal, 14)
                .padding(.bottom, 8)

            if let msg = toastText {
                VStack {
                    Text(msg)
                        .font(.caption.weight(.semibold))
                        .foregroundColor(.white)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(Color.black.opacity(0.82), in: Capsule())
                        .padding(.top, 10)
                    Spacer()
                }
                .transition(.opacity)
            }
        }
    }

    private var floatingTabBar: some View {
        HStack(spacing: 4) {
            tabItem(0, icon: "doc.text", label: "定稿")
            tabItem(1, icon: "mic.fill", label: "跟读")
            tabItem(2, icon: "sparkles", label: "纠音", badge: store.mistakes.count)
            tabItem(3, icon: "bubble.left.and.bubble.right.fill", label: "AI 教练")
            tabItem(4, icon: "gearshape.fill", label: "设置")
        }
        .padding(.horizontal, 6)
        .padding(.vertical, 6)
        .background(Capsule().fill(.ultraThinMaterial))
        .overlay(Capsule().strokeBorder(Color.white.opacity(0.82), lineWidth: 1))
        .shadow(color: Color.black.opacity(0.12), radius: 18, x: 0, y: 8)
    }

    private func tabItem(_ idx: Int, icon: String, label: String, badge: Int = 0) -> some View {
        let active = selectedTab == idx
        return Button {
            withAnimation(.spring(response: 0.28, dampingFraction: 0.8)) { selectedTab = idx }
        } label: {
            ZStack(alignment: .topTrailing) {
                VStack(spacing: 2) {
                    Image(systemName: icon)
                        .font(.system(size: 16, weight: .semibold))
                    Text(label)
                        .font(.system(size: 10, weight: active ? .semibold : .medium))
                }
                .foregroundColor(active ? .blue : .secondary)
                .frame(maxWidth: .infinity)
                .frame(height: 48)
                .background(
                    Group {
                        if active {
                            Capsule()
                                .fill(Color.white.opacity(0.78))
                                .shadow(color: Color.blue.opacity(0.14), radius: 6, x: 0, y: 2)
                        }
                    }
                )

                if badge > 0 {
                    Text("\(badge)")
                        .font(.system(size: 9, weight: .bold))
                        .foregroundColor(.white)
                        .padding(.horizontal, 5)
                        .padding(.vertical, 1)
                        .background(Color.red, in: Capsule())
                        .offset(x: -8, y: 3)
                }
            }
        }
        .buttonStyle(.plain)
    }

    private func showToast(_ text: String) {
        withAnimation { toastText = text }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            withAnimation { if toastText == text { toastText = nil } }
        }
    }
}

// MARK: - 1. Draft Input View
struct DraftInputView: View {
    @ObservedObject var store: EchoUSStore
    let onStartPractice: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("粘贴定稿").font(.largeTitle.bold())
                    Text("粘贴经 AI 批改后的定稿文章，自动拆句并离线标音").font(.subheadline).foregroundColor(.secondary)
                }

                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        Text("定稿文本").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                        Spacer()
                        Text("\(store.sentences.count) 句").font(.caption.weight(.semibold)).foregroundColor(.blue)
                    }
                    TextEditor(text: $store.draftText)
                        .frame(minHeight: 120)
                        .padding(8)
                        .background(Color.white.opacity(0.65), in: RoundedRectangle(cornerRadius: 12))
                }
                .liquidGlassCard(enabled: store.liquidGlass)

                VStack(alignment: .leading, spacing: 8) {
                    Text("已自动分句（点选要练的句子）").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                    ForEach(Array(store.sentences.enumerated()), id: \.offset) { idx, sent in
                        Button {
                            store.currentSentenceIdx = idx
                        } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text("句子 \(idx + 1)").font(.caption2.bold()).foregroundColor(.blue)
                                Text(sent).font(.subheadline).foregroundColor(.primary).multilineTextAlignment(.leading)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(10)
                            .background(
                                RoundedRectangle(cornerRadius: 12)
                                    .fill(store.currentSentenceIdx == idx ? Color.white.opacity(0.9) : Color.white.opacity(0.45))
                                    .overlay(
                                        RoundedRectangle(cornerRadius: 12)
                                            .stroke(store.currentSentenceIdx == idx ? Color.blue : Color.clear, lineWidth: 1.5)
                                    )
                            )
                        }
                        .buttonStyle(.plain)
                    }
                }
                .liquidGlassCard(enabled: store.liquidGlass)

                Button(action: onStartPractice) {
                    Text("开始逐句跟读 →")
                        .font(.headline)
                        .foregroundColor(.white)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .background(Color.blue, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                }
            }
            .padding(16)
        }
    }
}

// MARK: - 2. Practice View
struct PracticeView: View {
    @ObservedObject var store: EchoUSStore
    @ObservedObject var modelManager: ModelManager
    @ObservedObject var recorder: AudioRecorder
    let onEvaluated: () -> Void
    let showToast: (String) -> Void

    @State private var isAssessing = false

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                HStack {
                    Text("第 \(store.currentSentenceIdx + 1) / \(max(1, store.sentences.count)) 句")
                        .font(.subheadline.weight(.semibold)).foregroundColor(.secondary)
                    Spacer()
                    Button("上一句") { if store.currentSentenceIdx > 0 { store.currentSentenceIdx -= 1 } }
                        .disabled(store.currentSentenceIdx <= 0)
                    Button("下一句") { if store.currentSentenceIdx + 1 < store.sentences.count { store.currentSentenceIdx += 1 } }
                        .disabled(store.currentSentenceIdx + 1 >= store.sentences.count)
                }
                .font(.caption.weight(.semibold))

                // Reading card with local CMUdict IPA
                let targets = PhonemeEngine.shared.textToTargets(store.currentSentence)
                VStack(alignment: .leading, spacing: 10) {
                    Text(store.currentSentence)
                        .font(.title3.weight(.semibold))
                    if store.showIPA {
                        Text(targets.map { "/\(PhonemeEngine.shared.teachingIPA(for: $0.primaryPhones))/" }.joined(separator: " "))
                            .font(.system(.caption, design: .monospaced))
                            .foregroundColor(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .liquidGlassCard(enabled: store.liquidGlass)

                Picker("评分模式", selection: $store.scoringMode) {
                    ForEach(ScoringMode.allCases) { m in Text(m.title).tag(m) }
                }
                .pickerStyle(.segmented)

                VStack(spacing: 14) {
                    Button {
                        toggleRecording()
                    } label: {
                        Image(systemName: recorder.isRecording ? "stop.fill" : "mic.fill")
                            .font(.system(size: 28))
                            .foregroundColor(.white)
                            .frame(width: 78, height: 78)
                            .background(recorder.isRecording ? Color.red : Color.primary, in: Circle())
                            .shadow(color: (recorder.isRecording ? Color.red : Color.black).opacity(0.25), radius: 14, y: 6)
                    }
                    .disabled(isAssessing)

                    Text(isAssessing ? "本地 Core ML 识别与评分中…" : (recorder.isRecording ? "正在本地收音… 再次点击结束" : "点击开始朗读这一句"))
                        .font(.subheadline.weight(.medium)).foregroundColor(.secondary)

                    let pillColor: Color = modelManager.isLoaded ? .green : .orange
                    Text(modelManager.isLoaded ? "🔒 本地模型就绪：\(modelManager.modelName)" : "⚠️ 请先在「设置」导入 Core ML 模型")
                        .font(.caption)
                        .foregroundColor(pillColor)
                        .padding(.horizontal, 12).padding(.vertical, 5)
                        .background(pillColor.opacity(0.12), in: Capsule())
                }
                .frame(maxWidth: .infinity)
                .liquidGlassCard(enabled: store.liquidGlass)
            }
            .padding(16)
        }
    }

    private func toggleRecording() {
        if !recorder.isRecording {
            do {
                try recorder.startRecording()
            } catch {
                showToast("麦克风启动失败：\(error.localizedDescription)")
            }
        } else {
            guard let url = recorder.stopRecording() else { return }
            guard modelManager.isLoaded else {
                showToast("请先去「设置」导入 Core ML 模型")
                return
            }
            isAssessing = true
            let text = store.currentSentence
            let mode = store.scoringMode
            let policy = store.flapPolicy
            DispatchQueue.global(qos: .userInitiated).async {
                do {
                    let samples = try AudioRecorder.loadFloatSamples(from: url)
                    let posterior = try modelManager.recognize(samples: samples)
                    let res: AssessmentResult
                    if mode == .gop {
                        res = PhonemeEngine.shared.assessGOP(text: text, posterior: posterior, flapPolicy: policy)
                    } else {
                        res = PhonemeEngine.shared.assessEditDistance(text: text, recognized: posterior.tokens, flapPolicy: policy)
                    }
                    DispatchQueue.main.async {
                        store.latestResult = res
                        isAssessing = false
                        onEvaluated()
                    }
                } catch {
                    DispatchQueue.main.async {
                        isAssessing = false
                        showToast("识别失败：\(error.localizedDescription)")
                    }
                }
            }
        }
    }
}

// MARK: - 3. Results & Mistake Notebook View
struct ResultAndMistakesView: View {
    @ObservedObject var store: EchoUSStore
    let onAskAI: (String) -> Void
    let showToast: (String) -> Void

    @State private var subTab: Int = 0
    @State private var selectedWordIdx: Int = 0

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("纠音与错题本").font(.title2.bold())
                    Spacer()
                    Button("问 AI →") { onAskAI("请结合我最近一次评估结果，讲解口型与舌位改进方法") }
                        .font(.caption.weight(.semibold))
                }

                Picker("", selection: $subTab) {
                    Text("本次反馈").tag(0)
                    Text("常犯错误本 (\(store.mistakes.count))").tag(1)
                }
                .pickerStyle(.segmented)

                if subTab == 0 {
                    if let res = store.latestResult {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack(spacing: 14) {
                                Text(res.mode == .gop ? "\(res.score)分" : "\(res.score)%")
                                    .font(.title2.bold())
                                    .frame(width: 66, height: 66)
                                    .background(Color.green.opacity(0.14), in: Circle())
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(res.headline).font(.headline)
                                    Text(res.summary).font(.caption).foregroundColor(.secondary)
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .liquidGlassCard(enabled: store.liquidGlass)

                        VStack(alignment: .leading, spacing: 10) {
                            Text("逐词结果（点击看详情）").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 8) {
                                    ForEach(Array(res.words.enumerated()), id: \.element.id) { idx, w in
                                        Button {
                                            selectedWordIdx = idx
                                        } label: {
                                            VStack(spacing: 2) {
                                                Text(w.word).font(.subheadline.bold())
                                                Text(w.subTag).font(.system(size: 10, design: .monospaced))
                                            }
                                            .padding(.horizontal, 10).padding(.vertical, 6)
                                            .foregroundColor(color(for: w.status))
                                            .background(color(for: w.status).opacity(0.14), in: RoundedRectangle(cornerRadius: 10))
                                            .overlay(
                                                RoundedRectangle(cornerRadius: 10)
                                                    .stroke(selectedWordIdx == idx ? color(for: w.status) : .clear, lineWidth: 1.5)
                                            )
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                            }

                            if selectedWordIdx < res.words.count {
                                let w = res.words[selectedWordIdx]
                                VStack(alignment: .leading, spacing: 6) {
                                    Text("\(w.word) · 目标 /\(w.targetIPA)/").font(.subheadline.bold())
                                    if !w.phones.isEmpty {
                                        ScrollView(.horizontal, showsIndicators: false) {
                                            HStack(spacing: 6) {
                                                ForEach(w.phones) { p in
                                                    VStack(spacing: 1) {
                                                        Text("/\(p.ipa)/").font(.system(.caption, design: .monospaced).bold())
                                                        Text("\(p.score)分").font(.system(size: 10, weight: .semibold))
                                                    }
                                                    .padding(.horizontal, 8).padding(.vertical, 4)
                                                    .foregroundColor(color(for: p.status))
                                                    .background(color(for: p.status).opacity(0.14), in: RoundedRectangle(cornerRadius: 8))
                                                }
                                            }
                                        }
                                    }
                                    Text(w.note).font(.caption).foregroundColor(.secondary)
                                    HStack {
                                        if let pat = w.pattern {
                                            Button("📌 记入错题本") {
                                                store.addOrUpdateMistake(pattern: pat, title: w.patternTitle ?? w.note, example: w.word, source: "user")
                                                showToast("已记入错题本")
                                            }
                                            .font(.caption.weight(.semibold))
                                        }
                                        Button("💬 问 AI 怎么读") {
                                            onAskAI("教我把 \(w.word) 读地道（目标 /\(w.targetIPA)/，识别 /\(w.recognizedIPA)/）")
                                        }
                                        .font(.caption.weight(.semibold))
                                    }
                                }
                                .padding(10)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(Color.white.opacity(0.55), in: RoundedRectangle(cornerRadius: 12))
                            }
                        }
                        .liquidGlassCard(enabled: store.liquidGlass)
                    } else {
                        Text("还没有评估记录，去「跟读」页朗读一句吧！")
                            .font(.subheadline).foregroundColor(.secondary)
                            .frame(maxWidth: .infinity).padding(.vertical, 36)
                            .liquidGlassCard(enabled: store.liquidGlass)
                    }
                } else {
                    ForEach(store.mistakes) { m in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(m.pattern).font(.system(.subheadline, design: .monospaced).bold()).foregroundColor(.red)
                                Spacer()
                                Text("累计 \(m.count) 次").font(.caption2.bold()).foregroundColor(.red)
                                    .padding(.horizontal, 8).padding(.vertical, 2)
                                    .background(Color.red.opacity(0.12), in: Capsule())
                            }
                            Text(m.title).font(.subheadline.weight(.medium))
                            Text("例词：" + m.examples.joined(separator: " / ")).font(.caption).foregroundColor(.secondary)
                            HStack {
                                Button("问 AI 怎么改") { onAskAI("我错题本里的 \(m.pattern) 错了 \(m.count) 次，教我练法") }
                                Spacer()
                                Button("✓ 已掌握") { store.markMastered(id: m.id); showToast("已移出错题本") }
                                    .foregroundColor(.green)
                            }
                            .font(.caption.weight(.semibold))
                        }
                        .liquidGlassCard(enabled: store.liquidGlass)
                    }
                }
            }
            .padding(16)
        }
    }

    private func color(for status: WordStatus) -> Color {
        switch status {
        case .ok: return .green
        case .natural: return .indigo
        case .warn: return .orange
        case .err: return .red
        }
    }
}

// MARK: - 4. Agent Chat View
@MainActor
struct AgentChatView: View {
    @ObservedObject var store: EchoUSStore
    let onOpenSettings: () -> Void
    @State private var inputText: String = ""

    var body: some View {
        VStack(spacing: 8) {
            chatHeader
            chatMessageList
            chatComposer
        }
    }

    private var chatHeader: some View {
        HStack(spacing: 8) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(store.sessions) { s in
                        SessionTabPill(
                            title: s.title,
                            count: s.messageCount,
                            isActive: s.id == store.activeSessionId,
                            onTap: { store.loadSession(id: s.id) }
                        )
                    }
                }
            }
            Button("压缩") { store.compactActiveSession() }
                .font(.caption)
            Button("+ 新") { store.createNewSession() }
                .font(.caption)
            Button("设置") { onOpenSettings() }
                .font(.caption)
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    private var chatMessageList: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                ForEach(store.messages) { m in
                    ChatMessageRow(message: m)
                }
            }
            .padding(.horizontal, 16)
        }
    }

    private var chatComposer: some View {
        HStack(spacing: 8) {
            TextField("问 AI 教练（支持 /compact）…", text: $inputText)
                .textFieldStyle(.plain)
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
            Button {
                let q = inputText
                inputText = ""
                Task { await store.sendMessage(q) }
            } label: {
                Image(systemName: "arrow.up.circle.fill")
                    .font(.system(size: 30))
                    .foregroundColor(.blue)
            }
            .disabled(store.isAgentBusy)
        }
        .padding(.trailing, 6)
        .background(Capsule().fill(.ultraThinMaterial))
        .overlay(Capsule().strokeBorder(Color.white.opacity(0.8), lineWidth: 1))
        .padding(.horizontal, 14)
        .padding(.bottom, 6)
    }
}

private struct SessionTabPill: View {
    let title: String
    let count: Int
    let isActive: Bool
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            Text("\(title) (\(count))")
                .font(.caption2.weight(.semibold))
                .foregroundColor(isActive ? Color.white : Color.primary)
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(
                    Capsule().fill(isActive ? Color.blue : Color.white.opacity(0.65))
                )
        }
        .buttonStyle(.plain)
    }
}

private struct ChatMessageRow: View {
    let message: ChatBubble

    private var isUser: Bool { message.role == "user" }
    private var textColor: Color { isUser ? Color.white : Color.primary }

    var body: some View {
        HStack {
            if isUser { Spacer(minLength: 40) }
            VStack(alignment: .leading, spacing: 4) {
                if !message.tools.isEmpty {
                    HStack(spacing: 4) {
                        ForEach(message.tools) { t in
                            Text("🔧 \(t.name)")
                                .font(.system(size: 10, design: .monospaced))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Color.blue.opacity(0.12), in: Capsule())
                                .foregroundColor(.blue)
                        }
                    }
                }
                Text(message.text).font(.subheadline)
                if !message.meta.isEmpty {
                    Text(message.meta).font(.caption2).foregroundColor(.secondary)
                }
            }
            .padding(12)
            .foregroundColor(textColor)
            .background(bubbleBackground)
            if !isUser { Spacer(minLength: 40) }
        }
    }

    @ViewBuilder
    private var bubbleBackground: some View {
        if isUser {
            RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Color.blue)
        } else {
            RoundedRectangle(cornerRadius: 16, style: .continuous).fill(.ultraThinMaterial)
        }
    }
}

// MARK: - 5. Settings View (Model Folder Import + API Fetch Models + Prompt)
struct SettingsView: View {
    @ObservedObject var store: EchoUSStore
    @ObservedObject var modelManager: ModelManager
    let showToast: (String) -> Void

    @State private var showFileImporter = false
    @State private var isFetchingModels = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("设置与模型导入").font(.title2.bold())

                // 1. LOCAL COREML MODEL IMPORT CARD
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("本地 Core ML 音素模型导入").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                        Spacer()
                        if modelManager.isBusy {
                            ProgressView().scaleEffect(0.75)
                        }
                        Text(modelManager.isLoaded ? "已就绪 \(modelManager.modelSizeText)" : (modelManager.isBusy ? "加载中…" : "未导入"))
                            .font(.caption2.bold())
                            .foregroundColor(modelManager.isLoaded ? .green : .orange)
                    }
                    Text(modelManager.statusMessage).font(.caption).foregroundColor(.secondary)
                    Text("方式 1：在 iPhone「文件」App → 我的 iPhone → EchoUS → Models 放入 .mlpackage / .mlmodelc，再点扫描。\n方式 2：直接点下方按钮导入。")
                        .font(.caption2).foregroundColor(.secondary)

                    HStack(spacing: 8) {
                        Button("📂 导入模型文件") { showFileImporter = true }
                            .font(.caption.weight(.semibold))
                            .frame(maxWidth: .infinity).padding(.vertical, 9)
                            .background(Color.blue, in: RoundedRectangle(cornerRadius: 10))
                            .foregroundColor(.white)

                        Button("🔄 扫描 Models 文件夹") {
                            modelManager.scanModelsFolder()
                            showToast("已重新扫描 EchoUS/Models")
                        }
                        .font(.caption.weight(.semibold))
                        .frame(maxWidth: .infinity).padding(.vertical, 9)
                        .background(Color.white.opacity(0.75), in: RoundedRectangle(cornerRadius: 10))
                    }
                }
                .liquidGlassCard(enabled: store.liquidGlass)
                .fileImporter(
                    isPresented: $showFileImporter,
                    allowedContentTypes: [.item, .folder, .json],
                    allowsMultipleSelection: false
                ) { result in
                    if case .success(let urls) = result, let first = urls.first {
                        modelManager.importFile(from: first)
                    }
                }

                // 2. CLOUD AI API CONFIG + FETCH MODELS
                VStack(alignment: .leading, spacing: 9) {
                    Text("云端 AI API 接入").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                    Picker("Provider", selection: $store.apiConfig.provider) {
                        Text("OpenAI 兼容").tag("openai")
                        Text("Google Gemini").tag("gemini")
                    }
                    .pickerStyle(.segmented)

                    if store.apiConfig.provider == "openai" {
                        TextField("Base URL (https://api.openai.com/v1)", text: $store.apiConfig.baseURL)
                            .textFieldStyle(.roundedBorder)
                            .autocapitalization(.none)
                    }

                    HStack {
                        TextField("Model 名称", text: $store.apiConfig.model)
                            .textFieldStyle(.roundedBorder)
                            .autocapitalization(.none)
                        Button(isFetchingModels ? "拉取中…" : "🔄 拉取模型") {
                            Task {
                                isFetchingModels = true
                                defer { isFetchingModels = false }
                                do {
                                    let list = try await store.fetchModels()
                                    showToast("已拉取 \(list.count) 个模型")
                                } catch {
                                    showToast("拉取失败：\(error.localizedDescription)")
                                }
                            }
                        }
                        .font(.caption.weight(.semibold))
                        .disabled(isFetchingModels)
                    }

                    if !store.fetchedModels.isEmpty {
                        Picker("选择已拉取模型", selection: $store.apiConfig.model) {
                            ForEach(store.fetchedModels, id: \.self) { m in Text(m).tag(m) }
                        }
                        .pickerStyle(.menu)
                    }

                    SecureField("API Key (sk-... / AIza...)", text: $store.apiConfig.apiKey)
                        .textFieldStyle(.roundedBorder)

                    Button("💾 保存 API 配置") {
                        store.saveAPIConfig()
                        showToast("API 配置已保存")
                    }
                    .font(.caption.weight(.semibold))
                    .frame(maxWidth: .infinity).padding(.vertical, 9)
                    .background(Color.blue, in: RoundedRectangle(cornerRadius: 10))
                    .foregroundColor(.white)
                }
                .liquidGlassCard(enabled: store.liquidGlass)

                // 3. CUSTOM AI PROMPT
                VStack(alignment: .leading, spacing: 8) {
                    Text("AI 偏好提示词（System Prompt）").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                    TextEditor(text: $store.customPrompt)
                        .frame(minHeight: 90)
                        .padding(6)
                        .background(Color.white.opacity(0.65), in: RoundedRectangle(cornerRadius: 10))
                    Button("保存提示词") {
                        store.saveCustomPrompt()
                        showToast("偏好提示词已保存")
                    }
                    .font(.caption.weight(.semibold))
                }
                .liquidGlassCard(enabled: store.liquidGlass)

                // 4. PREFERENCES
                VStack(alignment: .leading, spacing: 10) {
                    Text("发音评估与外观").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                    Picker("评分方式", selection: $store.scoringMode) {
                        ForEach(ScoringMode.allCases) { m in Text(m.title).tag(m) }
                    }
                    .pickerStyle(.segmented)
                    Picker("Flap-T 标准", selection: $store.flapPolicy) {
                        ForEach(FlapTPolicy.allCases) { p in Text(p.title).tag(p) }
                    }
                    .pickerStyle(.segmented)
                    Toggle("Apple 液态玻璃材质", isOn: $store.liquidGlass)
                    Toggle("显示目标音标 (IPA)", isOn: $store.showIPA)
                }
                .liquidGlassCard(enabled: store.liquidGlass)
            }
            .padding(16)
        }
    }
}
