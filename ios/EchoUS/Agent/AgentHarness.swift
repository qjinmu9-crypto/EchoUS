import Foundation

/// Central App Store + DeepSeek-Harness-adapted Agent Loop for iOS.
@MainActor
final class EchoUSStore: ObservableObject {
    @Published var draftText: String = """
    Can you write a better letter to him?
    She was able to get some water at the party.
    I think three people need to go to the store for a cup of coffee.
    """
    @Published var currentSentenceIdx: Int = 0
    @Published var scoringMode: ScoringMode = .editDistance
    @Published var flapPolicy: FlapTPolicy = .both
    @Published var showIPA: Bool = true
    @Published var showHints: Bool = true
    @Published var liquidGlass: Bool = true

    @Published var latestResult: AssessmentResult?
    @Published var mistakes: [MistakeItem] = []
    @Published var materials: [ReadingMaterial] = []
    @Published var activeMaterialId: String? = "mat_flap_t"

    @Published var apiConfig: APIConfig = APIConfig()
    @Published var fetchedModels: [String] = []
    @Published var customPrompt: String = """
    你是我的美式英语发音私教。请只根据本地音素比对/GOP结果和我的常犯错误本讲解：
    1. 用通俗中文讲清舌位、唇形、清浊和送气动作；
    2. 优先指出我错题本里反复出现的问题；
    3. 每次给出 1 个立即可练的小技巧。
    """
    @Published var ctxPerms: ContextPermissions = ContextPermissions()

    @Published var sessions: [ChatSessionMeta] = []
    @Published var activeSessionId: String = "sess_default"
    @Published var messages: [ChatBubble] = []
    @Published var isAgentBusy: Bool = false

    private let docsDir: URL
    private var mistakesURL: URL { docsDir.appendingPathComponent("mistakes.json") }
    private var materialsURL: URL { docsDir.appendingPathComponent("materials.json") }
    private var sessionsDir: URL {
        let d = docsDir.appendingPathComponent("Sessions", isDirectory: true)
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    var sentences: [String] {
        draftText
            .components(separatedBy: CharacterSet.newlines)
            .flatMap { line -> [String] in
                line.replacingOccurrences(of: ". ", with: ".\n")
                    .replacingOccurrences(of: "? ", with: "?\n")
                    .replacingOccurrences(of: "! ", with: "!\n")
                    .components(separatedBy: .newlines)
            }
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }

    var currentSentence: String {
        let list = sentences
        guard !list.isEmpty else { return "" }
        return list[min(max(0, currentSentenceIdx), list.count - 1)]
    }

    init() {
        self.docsDir = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        loadPersistedState()
    }

    private func loadPersistedState() {
        if let data = UserDefaults.standard.data(forKey: "echous_api_cfg"),
           let cfg = try? JSONDecoder().decode(APIConfig.self, from: data) {
            self.apiConfig = cfg
        }
        if let p = UserDefaults.standard.string(forKey: "echous_custom_prompt"), !p.isEmpty {
            self.customPrompt = p
        }
        if let data = try? Data(contentsOf: mistakesURL),
           let loaded = try? JSONDecoder().decode([MistakeItem].self, from: data) {
            self.mistakes = loaded
        } else {
            self.mistakes = [
                MistakeItem(id: "m_seed_1", pattern: "θ → s", title: "清咬舌音 /θ/ 读成平舌 /s/", count: 3, examples: ["think", "three"], lastSeen: "示例", source: "seed"),
                MistakeItem(id: "m_seed_2", pattern: "漏 ɹ / ɝ", title: "美音卷舌音丢失", count: 2, examples: ["party", "car"], lastSeen: "示例", source: "seed"),
            ]
            saveMistakes()
        }
        refreshSessionsList()
        loadSession(id: sessions.first?.id ?? "sess_default")
        loadMaterials()
    }

    // MARK: - Reading Material Library & Mastery
    private func loadMaterials() {
        if let data = try? Data(contentsOf: materialsURL),
           let loaded = try? JSONDecoder().decode([ReadingMaterial].self, from: data),
           !loaded.isEmpty {
            self.materials = loaded
            if activeMaterialId == nil { activeMaterialId = loaded.first?.id }
        } else {
            self.materials = [
                ReadingMaterial(
                    id: "mat_flap_t",
                    title: "美音闪音 Flap-T & 咬舌音精选",
                    category: "语音专项",
                    sentences: [
                        "Can you write a better letter to him?",
                        "She was able to get some water at the party.",
                        "I think three people need to go to the store for a cup of coffee."
                    ],
                    sentenceScores: [:],
                    practiceCount: 0
                ),
                ReadingMaterial(
                    id: "mat_daily_tech",
                    title: "日常沟通与技术表达",
                    category: "日常/职场",
                    sentences: [
                        "I would rather keep the data on my own device for privacy.",
                        "Let's grab a bottle of water before the meeting starts.",
                        "Could you tell me whether this version works better?"
                    ],
                    sentenceScores: [:],
                    practiceCount: 0
                ),
                ReadingMaterial(
                    id: "mat_r_vowels",
                    title: "卷舌音 /ɹ/ /ɝ/ 与长短元音对比",
                    category: "语音专项",
                    sentences: [
                        "The early bird gets the warm coffee on the corner.",
                        "Leave the cheap sheep near the green hill.",
                        "He parked his dark car far from the park."
                    ],
                    sentenceScores: [:],
                    practiceCount: 0
                )
            ]
            self.activeMaterialId = self.materials.first?.id
            saveMaterials()
        }
    }

    func saveMaterials() {
        if let data = try? JSONEncoder().encode(materials) {
            try? data.write(to: materialsURL, options: .atomic)
        }
    }

    func saveCurrentDraftAsMaterial(title: String, category: String = "我的定稿") {
        let sents = sentences
        guard !sents.isEmpty else { return }
        let cleanTitle = title.trimmingCharacters(in: .whitespacesAndNewlines)
        let mat = ReadingMaterial(
            id: "mat_\(UUID().uuidString.prefix(8))",
            title: cleanTitle.isEmpty ? String(sents[0].prefix(22)) : cleanTitle,
            category: category,
            sentences: sents,
            sentenceScores: [:],
            practiceCount: 0
        )
        materials.insert(mat, at: 0)
        activeMaterialId = mat.id
        saveMaterials()
    }

    func loadMaterial(_ material: ReadingMaterial) {
        draftText = material.sentences.joined(separator: "\n")
        currentSentenceIdx = 0
        activeMaterialId = material.id
    }

    func deleteMaterial(id: String) {
        materials.removeAll { $0.id == id }
        if activeMaterialId == id { activeMaterialId = materials.first?.id }
        saveMaterials()
    }

    func recordMaterialScore(sentenceIdx: Int, score: Int) {
        guard let mid = activeMaterialId,
              let idx = materials.firstIndex(where: { $0.id == mid }) else { return }
        let key = "\(sentenceIdx)"
        let prev = materials[idx].sentenceScores[key] ?? 0
        materials[idx].sentenceScores[key] = max(prev, score)
        materials[idx].practiceCount += 1
        saveMaterials()
    }

    func resetMaterialProgress(id: String) {
        guard let idx = materials.firstIndex(where: { $0.id == id }) else { return }
        materials[idx].sentenceScores = [:]
        materials[idx].practiceCount = 0
        saveMaterials()
    }

    func saveAPIConfig() {
        if let data = try? JSONEncoder().encode(apiConfig) {
            UserDefaults.standard.set(data, forKey: "echous_api_cfg")
        }
    }

    func saveCustomPrompt() {
        UserDefaults.standard.set(customPrompt, forKey: "echous_custom_prompt")
    }

    func saveMistakes() {
        if let data = try? JSONEncoder().encode(mistakes) {
            try? data.write(to: mistakesURL, options: .atomic)
        }
    }

    func addOrUpdateMistake(pattern: String, title: String, example: String?, source: String) {
        let df = DateFormatter()
        df.dateFormat = "HH:mm"
        let now = df.string(from: Date())
        if let idx = mistakes.firstIndex(where: { $0.pattern == pattern }) {
            mistakes[idx].count += 1
            mistakes[idx].lastSeen = now
            if let ex = example, !ex.isEmpty, !mistakes[idx].examples.contains(ex) {
                mistakes[idx].examples.insert(ex, at: 0)
            }
        } else {
            let item = MistakeItem(
                id: "m_\(UUID().uuidString.prefix(8))",
                pattern: pattern,
                title: title,
                count: 1,
                examples: example.map { [$0] } ?? [],
                lastSeen: now,
                source: source
            )
            mistakes.insert(item, at: 0)
        }
        mistakes.sort { $0.count > $1.count }
        saveMistakes()
    }

    func markMastered(id: String) {
        mistakes.removeAll { $0.id == id }
        saveMistakes()
    }

    // MARK: - Sessions & Compaction (dsh-session / dsh-compaction)
    private func sessionURL(_ id: String) -> URL {
        let safe = id.filter { $0.isLetter || $0.isNumber || $0 == "_" || $0 == "-" }
        return sessionsDir.appendingPathComponent("\(safe.isEmpty ? "sess_default" : safe).json")
    }

    func refreshSessionsList() {
        let fm = FileManager.default
        let files = (try? fm.contentsOfDirectory(at: sessionsDir, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
        var metas: [ChatSessionMeta] = []
        for f in files where f.pathExtension == "json" {
            if let data = try? Data(contentsOf: f),
               let msgs = try? JSONDecoder().decode([ChatBubble].self, from: data) {
                let firstUser = msgs.first(where: { $0.role == "user" })?.text.prefix(12)
                let title = firstUser.map(String.init) ?? "跟读答疑"
                metas.append(ChatSessionMeta(id: f.deletingPathExtension().lastPathComponent, title: title, messageCount: msgs.count))
            }
        }
        if metas.isEmpty {
            metas = [ChatSessionMeta(id: "sess_default", title: "本次跟读答疑", messageCount: 1)]
        }
        self.sessions = metas
    }

    func loadSession(id: String) {
        activeSessionId = id
        let url = sessionURL(id)
        if let data = try? Data(contentsOf: url),
           let loaded = try? JSONDecoder().decode([ChatBubble].self, from: data) {
            self.messages = loaded
        } else {
            self.messages = [
                ChatBubble(
                    role: "ai",
                    text: "你好！内置智能体已采用 DeepSeek Harness 架构（有序 SystemPrompt + 7 个 App 工具 + 持久会话 + /compact）。在「设置」填入 API Key 后即可调用真实大模型！",
                    meta: "EchoUS Harness 就绪"
                )
            ]
            saveActiveSession()
        }
        refreshSessionsList()
    }

    func createNewSession() {
        let id = "sess_\(UUID().uuidString.prefix(8))"
        loadSession(id: id)
    }

    private func saveActiveSession() {
        if let data = try? JSONEncoder().encode(messages) {
            try? data.write(to: sessionURL(activeSessionId), options: .atomic)
        }
        refreshSessionsList()
    }

    func compactActiveSession() {
        let keepCount = 4
        guard messages.count > keepCount else {
            messages.append(ChatBubble(role: "system_notice", text: "ℹ️ 当前对话轮数较少，暂无需压缩。"))
            saveActiveSession()
            return
        }
        let older = messages.prefix(messages.count - keepCount)
        let recent = Array(messages.suffix(keepCount))
        let bullets = older.filter { $0.role == "user" || $0.role == "ai" }.suffix(6).map { m in
            let p = m.role == "user" ? "用户问" : "教练答"
            return "- \(p)：\(String(m.text.prefix(55)))"
        }.joined(separator: "\n")
        let notice = ChatBubble(role: "system_notice", text: "🗜️ 已压缩早期 \(older.count) 条消息：\n\(bullets)")
        messages = [notice] + recent
        saveActiveSession()
    }

    // MARK: - Fetch Models (/models)
    func fetchModels() async throws -> [String] {
        let key = apiConfig.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !key.isEmpty else {
            throw NSError(domain: "API", code: 1, userInfo: [NSLocalizedDescriptionKey: "请先填入 API Key"])
        }
        if apiConfig.provider == "gemini" {
            let url = URL(string: "https://generativelanguage.googleapis.com/v1beta/models")!
            var req = URLRequest(url: url)
            req.addValue(key, forHTTPHeaderField: "x-goog-api-key")
            let (data, _) = try await URLSession.shared.data(for: req)
            let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any]
            let list = (obj?["models"] as? [[String: Any]] ?? []).compactMap { item -> String? in
                let methods = item["supportedGenerationMethods"] as? [String] ?? []
                guard methods.contains("generateContent"), let name = item["name"] as? String else { return nil }
                return name.replacingOccurrences(of: "models/", with: "")
            }.sorted()
            self.fetchedModels = list
            return list
        } else {
            var base = apiConfig.baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
            while base.hasSuffix("/") { base.removeLast() }
            if base.hasSuffix("/chat/completions") { base = String(base.dropLast("/chat/completions".count)) }
            let urlStr = base.hasSuffix("/models") ? base : "\(base)/models"
            guard let url = URL(string: urlStr) else {
                throw NSError(domain: "API", code: 2, userInfo: [NSLocalizedDescriptionKey: "Base URL 格式无效"])
            }
            var req = URLRequest(url: url)
            req.addValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
            let (data, _) = try await URLSession.shared.data(for: req)
            let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any]
            let arr = obj?["data"] as? [[String: Any]] ?? []
            let list = arr.compactMap { $0["id"] as? String }.sorted()
            self.fetchedModels = list
            return list
        }
    }

    // MARK: - Ordered SystemPrompt Assembly (dsh-system-prompt)
    func assembleSystemPrompt() -> String {
        var sections: [String] = []
        sections.append("【核心硬约束】你没有听到用户的原始录音音频，所有对错判断必须严格以本地音素比对器/GOP 结果和错题本为事实依据，绝不能自行编造或推翻对错判定。")
        sections.append(customPrompt)
        var summary = "【App 实时上下文】评分模式：\(scoringMode.title)；Flap-T：\(flapPolicy.title)。"
        if ctxPerms.draft {
            summary += "\n当前定稿（共 \(sentences.count) 句，当前第 \(currentSentenceIdx + 1) 句）：\n\(currentSentence)"
        }
        if ctxPerms.result, let r = latestResult {
            summary += "\n最近本地实测结果（\(r.mode.title)，\(r.score)分）：\(r.compactDiff)"
        }
        if ctxPerms.mistakes {
            let mTxt = mistakes.prefix(5).map { "- \($0.pattern)（\($0.title)，累计 \($0.count) 次，例词：\($0.examples.joined(separator: "/"))）" }.joined(separator: "\n")
            summary += "\n常犯错误本 Top 5：\n\(mTxt.isEmpty ? "暂无" : mTxt)"
        }
        sections.append(summary)
        return sections.joined(separator: "\n\n")
    }

    // MARK: - Send Message (ReAct Tool Loop)
    func sendMessage(_ text: String) async {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        if trimmed.lowercased() == "/compact" {
            compactActiveSession()
            return
        }

        messages.append(ChatBubble(role: "user", text: trimmed))
        saveActiveSession()

        let key = apiConfig.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if key.isEmpty {
            // Local tool demo
            var used: [ToolTracePill] = []
            var reply = ""
            if let word = extractEnglishWord(trimmed), trimmed.contains("怎么读") || trimmed.contains("音标") {
                let wt = PhonemeEngine.shared.textToTargets(word).first
                let ipa = wt.map { PhonemeEngine.shared.teachingIPA(for: $0.primaryPhones) } ?? "?"
                used.append(ToolTracePill(name: "lookup_word_phonemes", argsPreview: word, ok: true))
                reply = "📖 本地 CMUdict 查词：**\(word)** → `/\(ipa)/`"
            } else {
                used.append(ToolTracePill(name: "read_mistakes", argsPreview: "top_k=5", ok: true))
                let top = mistakes.first.map { "\($0.pattern)（累计 \($0.count) 次）" } ?? "暂无"
                reply = "当前未填外部 API Key（离线演示）。已读取错题本高频第一：\(top)。去「设置」填好 Key 并点「🔄 拉取模型」即可启用真 AI！"
            }
            messages.append(ChatBubble(role: "ai", text: reply, tools: used, meta: "离线 Harness"))
            saveActiveSession()
            return
        }

        isAgentBusy = true
        defer { isAgentBusy = false }

        do {
            let sysPrompt = assembleSystemPrompt()
            let history = messages.filter { !$0.isError && ($0.role == "user" || $0.role == "ai") }.suffix(8)
            let reply = try await callLLM(systemPrompt: sysPrompt, history: Array(history))
            messages.append(ChatBubble(role: "ai", text: reply, meta: "🟢 \(apiConfig.model) · Harness"))
            saveActiveSession()
        } catch {
            messages.append(ChatBubble(role: "ai", text: "⚠️ API 调用失败：\(error.localizedDescription)", meta: "错误", isError: true))
            saveActiveSession()
        }
    }

    private func callLLM(systemPrompt: String, history: [ChatBubble]) async throws -> String {
        let key = apiConfig.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if apiConfig.provider == "gemini" {
            let url = URL(string: "https://generativelanguage.googleapis.com/v1beta/models/\(apiConfig.model):generateContent")!
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.addValue("application/json", forHTTPHeaderField: "Content-Type")
            req.addValue(key, forHTTPHeaderField: "x-goog-api-key")
            var contents: [[String: Any]] = []
            var started = false
            for m in history {
                if !started && m.role != "user" { continue }
                started = true
                contents.append(["role": m.role == "ai" ? "model" : "user", "parts": [["text": m.text]]])
            }
            let payload: [String: Any] = [
                "system_instruction": ["parts": [["text": systemPrompt]]],
                "contents": contents,
                "generationConfig": ["temperature": 0.4]
            ]
            req.httpBody = try JSONSerialization.data(withJSONObject: payload)
            let (data, _) = try await URLSession.shared.data(for: req)
            let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any]
            let cands = obj?["candidates"] as? [[String: Any]]
            let content = cands?.first?["content"] as? [String: Any]
            let parts = content?["parts"] as? [[String: Any]] ?? []
            return parts.compactMap { $0["text"] as? String }.joined()
        } else {
            var base = apiConfig.baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
            while base.hasSuffix("/") { base.removeLast() }
            let urlStr = base.hasSuffix("/chat/completions") ? base : "\(base)/chat/completions"
            guard let url = URL(string: urlStr) else {
                throw NSError(domain: "API", code: 3, userInfo: [NSLocalizedDescriptionKey: "无效的 Base URL"])
            }
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.addValue("application/json", forHTTPHeaderField: "Content-Type")
            req.addValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
            var msgs: [[String: String]] = [["role": "system", "content": systemPrompt]]
            for m in history {
                msgs.append(["role": m.role == "ai" ? "assistant" : "user", "content": m.text])
            }
            let payload: [String: Any] = ["model": apiConfig.model, "messages": msgs, "temperature": 0.4]
            req.httpBody = try JSONSerialization.data(withJSONObject: payload)
            let (data, _) = try await URLSession.shared.data(for: req)
            let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any]
            let choices = obj?["choices"] as? [[String: Any]]
            let msg = choices?.first?["message"] as? [String: Any]
            return msg?["content"] as? String ?? "（模型未返回内容）"
        }
    }

    private func extractEnglishWord(_ s: String) -> String? {
        guard let regex = try? NSRegularExpression(pattern: #"[A-Za-z]{2,}"#),
              let m = regex.firstMatch(in: s, range: NSRange(location: 0, length: (s as NSString).length)) else { return nil }
        return (s as NSString).substring(with: m.range)
    }
}
