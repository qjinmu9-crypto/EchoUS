import AVFoundation
import CoreML
import Foundation

enum TTSEngineMode: String, Codable, CaseIterable, Identifiable {
    case systemUS = "system_us"
    case cloudAPI = "cloud_api"
    case localModel = "local_model"
    var id: String { rawValue }
    var title: String {
        switch self {
        case .systemUS: return "系统美音"
        case .cloudAPI: return "千问/API"
        case .localModel: return "本地模型"
        }
    }
}

struct TTSAPIConfig: Codable {
    var mode: TTSEngineMode = .systemUS
    var provider: String = "qwen_dashscope" // "qwen_dashscope" | "openai"
    var baseURL: String = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    var model: String = "qwen-audio-3.1-tts-flash"
    var voiceName: String = "Cherry"
    var apiKey: String = ""
}

/// Manages local TTS model & reference voice discovery in `Documents/TTSModels/`
/// (mirrored with `Documents/Models/` for the phoneme recognizer, directly visible
/// in iPhone Files App -> On My iPhone -> EchoUS -> TTSModels).
final class TTSManager: NSObject, ObservableObject {
    @Published var config: TTSAPIConfig = TTSAPIConfig()
    @Published var isLocalModelLoaded: Bool = false
    @Published var isBusy: Bool = false
    @Published var localModelName: String = "未导入语音模型"
    @Published var localModelSizeText: String = ""
    @Published var statusMessage: String = "可将语音模型 (.mlmodelc/.mlpackage) 与参考音色 (.wav) 放入「我的 iPhone → EchoUS → TTSModels」"
    @Published var discoveredRefVoices: [URL] = []
    @Published var selectedRefVoiceName: String = ""

    private var ttsMLModel: MLModel?
    private let synthesizer = AVSpeechSynthesizer()
    private var audioPlayer: AVAudioPlayer?

    var ttsModelsDirectory: URL {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let dir = docs.appendingPathComponent("TTSModels", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let hint = dir.appendingPathComponent("把语音模型和参考音色放这里.txt")
        if !FileManager.default.fileExists(atPath: hint.path) {
            try? "请将本地语音模型（如 Qwen3-TTS 的 .mlmodelc / .mlpackage）以及 3-10 秒参考干声（.wav，如动漫角色音色）放入此文件夹，然后回到 EchoUS 设置页点击「扫描 TTSModels 文件夹」。\n"
                .write(to: hint, atomically: true, encoding: .utf8)
        }
        return dir
    }

    override init() {
        super.init()
        _ = ttsModelsDirectory
        if let data = UserDefaults.standard.data(forKey: "echous_tts_cfg"),
           let saved = try? JSONDecoder().decode(TTSAPIConfig.self, from: data) {
            self.config = saved
        }
        scanTTSFolder()
    }

    func saveConfig() {
        if let data = try? JSONEncoder().encode(config) {
            UserDefaults.standard.set(data, forKey: "echous_tts_cfg")
        }
    }

    func scanTTSFolder() {
        let dir = ttsModelsDirectory
        let fm = FileManager.default

        var foundCompiled: URL?
        var foundPackage: URL?
        var refWavs: [URL] = []
        var topNames: [String] = []

        if let top = try? fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil) {
            topNames = top.map { $0.lastPathComponent }
        }

        func walk(_ folder: URL, depth: Int) {
            guard depth <= 3,
                  let entries = try? fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: [.isDirectoryKey]) else { return }
            for item in entries {
                let ext = item.pathExtension.lowercased()
                if ext == "mlmodelc" {
                    if foundCompiled == nil { foundCompiled = item }
                    continue
                }
                if ext == "mlpackage" {
                    if foundPackage == nil { foundPackage = item }
                    continue
                }
                if ext == "wav" || ext == "mp3" || ext == "m4a" {
                    refWavs.append(item)
                    continue
                }
                let isDir = (try? item.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) ?? false
                if isDir {
                    walk(item, depth: depth + 1)
                }
            }
        }

        walk(dir, depth: 0)

        DispatchQueue.main.async {
            self.discoveredRefVoices = refWavs.sorted { $0.lastPathComponent < $1.lastPathComponent }
            if self.selectedRefVoiceName.isEmpty, let first = self.discoveredRefVoices.first {
                self.selectedRefVoiceName = first.lastPathComponent
            }
        }

        if let compiled = foundCompiled {
            loadCompiledTTSModel(at: compiled)
        } else if let pkg = foundPackage {
            compileAndLoadTTSPackage(at: pkg)
        } else {
            DispatchQueue.main.async {
                self.isLocalModelLoaded = false
                self.isBusy = false
                self.localModelName = "未检测到语音模型"
                self.localModelSizeText = ""
                let seen = topNames.isEmpty ? "空" : topNames.joined(separator: ", ")
                self.statusMessage = "未找到 .mlmodelc/.mlpackage（TTSModels 当前看到：\(seen)；参考音色 \(refWavs.count) 个）"
            }
        }
    }

    func importFile(from sourceURL: URL) {
        DispatchQueue.global(qos: .userInitiated).async {
            DispatchQueue.main.async {
                self.isBusy = true
                self.statusMessage = "正在导入 \(sourceURL.lastPathComponent)…"
            }
            let accessed = sourceURL.startAccessingSecurityScopedResource()
            defer {
                if accessed { sourceURL.stopAccessingSecurityScopedResource() }
                DispatchQueue.main.async { self.isBusy = false }
            }
            let fm = FileManager.default
            let dest = self.ttsModelsDirectory.appendingPathComponent(sourceURL.lastPathComponent)
            do {
                if fm.fileExists(atPath: dest.path) { try fm.removeItem(at: dest) }
                try fm.copyItem(at: sourceURL, to: dest)
                self.scanTTSFolder()
            } catch {
                DispatchQueue.main.async {
                    self.statusMessage = "导入失败：\(error.localizedDescription)"
                }
            }
        }
    }

    private func compileAndLoadTTSPackage(at packageURL: URL) {
        DispatchQueue.global(qos: .userInitiated).async {
            DispatchQueue.main.async {
                self.isBusy = true
                self.statusMessage = "正在设备端编译语音模型 \(packageURL.lastPathComponent)…"
            }
            do {
                let compiledTmp = try MLModel.compileModel(at: packageURL)
                let targetName = packageURL.deletingPathExtension().lastPathComponent + ".mlmodelc"
                let persistent = self.ttsModelsDirectory.appendingPathComponent(targetName)
                let fm = FileManager.default
                if fm.fileExists(atPath: persistent.path) { try fm.removeItem(at: persistent) }
                try fm.moveItem(at: compiledTmp, to: persistent)
                self.loadCompiledTTSModel(at: persistent)
            } catch {
                DispatchQueue.main.async {
                    self.isBusy = false
                    self.isLocalModelLoaded = false
                    self.statusMessage = "语音模型编译失败：\(error.localizedDescription)"
                }
            }
        }
    }

    private func loadCompiledTTSModel(at url: URL) {
        DispatchQueue.main.async {
            self.isBusy = true
            self.statusMessage = "发现 \(url.lastPathComponent)，正在加载本地语音模型…"
        }
        DispatchQueue.global(qos: .userInitiated).async {
            let modes: [(MLComputeUnits, String)] = [(.cpuAndGPU, "CPU+GPU"), (.all, "ANE"), (.cpuOnly, "CPU")]
            var lastErr: Error?
            for (units, label) in modes {
                do {
                    let cfg = MLModelConfiguration()
                    cfg.computeUnits = units
                    let model = try MLModel(contentsOf: url, configuration: cfg)
                    let mb = Self.dirSizeMB(url)
                    DispatchQueue.main.async {
                        self.ttsMLModel = model
                        self.isLocalModelLoaded = true
                        self.isBusy = false
                        self.localModelName = url.lastPathComponent
                        self.localModelSizeText = String(format: "%.1f MB", mb)
                        self.statusMessage = "🟢 本地语音模型已就绪（\(label) · \(url.lastPathComponent)）"
                    }
                    return
                } catch {
                    lastErr = error
                }
            }
            DispatchQueue.main.async {
                self.isBusy = false
                self.isLocalModelLoaded = false
                self.statusMessage = "语音模型加载失败：\(lastErr?.localizedDescription ?? "未知错误")"
            }
        }
    }

    // MARK: - Playback
    func speak(_ text: String, slow: Bool = false) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }

        if config.mode == .cloudAPI, !config.apiKey.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            Task {
                do {
                    let audioData = try await fetchCloudTTS(text: trimmed)
                    await MainActor.run { self.playAudioData(audioData) }
                } catch {
                    await MainActor.run { self.speakSystemUS(trimmed, slow: slow) }
                }
            }
            return
        }

        // System offline American English (also graceful fallback while local CoreML TTS pipeline is wired)
        speakSystemUS(trimmed, slow: slow)
    }

    func playLocalFile(_ url: URL) {
        do {
            try AVAudioSession.sharedInstance().setCategory(.playback, mode: .default)
            try AVAudioSession.sharedInstance().setActive(true)
            audioPlayer = try AVAudioPlayer(contentsOf: url)
            audioPlayer?.play()
        } catch {
            // ignore playback error
        }
    }

    private func playAudioData(_ data: Data) {
        do {
            try AVAudioSession.sharedInstance().setCategory(.playback, mode: .default)
            try AVAudioSession.sharedInstance().setActive(true)
            audioPlayer = try AVAudioPlayer(data: data)
            audioPlayer?.play()
        } catch {
            // ignore
        }
    }

    private func speakSystemUS(_ text: String, slow: Bool) {
        synthesizer.stopSpeaking(at: .immediate)
        let utt = AVSpeechUtterance(string: text)
        utt.voice = AVSpeechSynthesisVoice(language: "en-US")
        utt.rate = slow ? 0.36 : 0.48
        synthesizer.speak(utt)
    }

    private func fetchCloudTTS(text: String) async throws -> Data {
        let key = config.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        let isDashScope = config.provider == "qwen_dashscope"
            || (config.baseURL.contains("dashscope.aliyuncs.com") && !config.baseURL.contains("compatible-mode"))
        if isDashScope {
            let voice = config.voiceName.isEmpty ? "Cherry" : config.voiceName
            let modelsToTry = config.model == "qwen3-tts-flash" ? ["qwen3-tts-flash"] : [config.model, "qwen3-tts-flash"]
            for m in modelsToTry {
                guard let url = URL(string: config.baseURL) else { throw URLError(.badURL) }
                var req = URLRequest(url: url)
                req.httpMethod = "POST"
                req.addValue("application/json", forHTTPHeaderField: "Content-Type")
                req.addValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
                let payload: [String: Any] = [
                    "model": m,
                    "input": ["text": text, "voice": voice, "language_type": "English"],
                    "parameters": ["voice": voice, "language_type": "English"]
                ]
                req.httpBody = try JSONSerialization.data(withJSONObject: payload)
                let (data, resp) = try await URLSession.shared.data(for: req)
                if let http = resp as? HTTPURLResponse, http.statusCode >= 400 {
                    continue
                }
                let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any]
                let out = obj?["output"] as? [String: Any]
                let audio = out?["audio"] as? [String: Any]
                if let audioURLStr = audio?["url"] as? String, let aURL = URL(string: audioURLStr) {
                    let (wavData, _) = try await URLSession.shared.data(from: aURL)
                    return wavData
                }
                if let b64 = audio?["data"] as? String, let raw = Data(base64Encoded: b64) {
                    return raw
                }
            }
            throw URLError(.cannotParseResponse)
        } else {
            var base = config.baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
            while base.hasSuffix("/") { base.removeLast() }
            let urlStr = base.hasSuffix("/audio/speech") ? base : "\(base)/audio/speech"
            guard let url = URL(string: urlStr) else { throw URLError(.badURL) }
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.addValue("application/json", forHTTPHeaderField: "Content-Type")
            req.addValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
            let payload: [String: Any] = [
                "model": config.model,
                "input": text,
                "voice": config.voiceName.isEmpty ? "alloy" : config.voiceName,
                "response_format": "mp3"
            ]
            req.httpBody = try JSONSerialization.data(withJSONObject: payload)
            let (data, _) = try await URLSession.shared.data(for: req)
            return data
        }
    }

    private static func dirSizeMB(_ url: URL) -> Double {
        let fm = FileManager.default
        guard let en = fm.enumerator(at: url, includingPropertiesForKeys: [.fileSizeKey]) else { return 0 }
        var total: Int64 = 0
        for case let f as URL in en {
            if let sz = try? f.resourceValues(forKeys: [.fileSizeKey]).fileSize { total += Int64(sz) }
        }
        return Double(total) / (1024.0 * 1024.0)
    }
}
