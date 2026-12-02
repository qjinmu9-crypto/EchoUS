import CoreML
import Foundation

struct ModelPosteriorOutput {
    let tokens: [String]
    let logProbs: [[Float]] // [T][V]
    let durationSec: Double
    let idToToken: [Int: String]
    let tokenToId: [String: Int]
    let padId: Int
}

/// Manages local Core ML model discovery & import from `Documents/Models/`
/// (directly visible in iPhone Files App -> On My iPhone -> EchoUS -> Models).
final class ModelManager: ObservableObject {
    @Published var isLoaded: Bool = false
    @Published var modelName: String = "未导入模型"
    @Published var modelSizeText: String = ""
    @Published var statusMessage: String = "请将 .mlpackage 或 .mlmodelc 放入「文件 → 我的 iPhone → EchoUS → Models」或点击导入"
    @Published var isBusy: Bool = false

    private var mlModel: MLModel?
    private var idToToken: [Int: String] = [:]
    private var tokenToId: [String: Int] = [:]
    private var padId: Int = 41

    // Built-in default vocab for vitouphy/wav2vec2-xls-r-300m-timit-phoneme
    static let defaultTIMITVocab: [String: Int] = [
        "|": 0, "ɑ": 1, "æ": 2, "ə": 3, "aʊ": 4, "aɪ": 5, "b": 6, "ʧ": 7, "d": 8,
        "ð": 9, "ɾ": 10, "ɛ": 11, "ɝ": 12, "eɪ": 13, "f": 14, "g": 15, " ": 16,
        "h": 17, "ɪ": 18, "i": 19, "ʤ": 20, "k": 21, "l": 22, "m": 23, "n": 24,
        "ŋ": 25, "oʊ": 26, "ɔɪ": 27, "p": 28, "ɹ": 29, "s": 30, "ʃ": 31, "t": 32,
        "θ": 33, "ʊ": 34, "u": 35, "v": 36, "w": 37, "j": 38, "z": 39, "[UNK]": 40, "[PAD]": 41
    ]

    var modelsDirectory: URL {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let dir = docs.appendingPathComponent("Models", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        // Drop a tiny README so iOS Files app always reveals the EchoUS/Models folder
        let hint = dir.appendingPathComponent("把模型放这里.txt")
        if !FileManager.default.fileExists(atPath: hint.path) {
            try? "请将 Wav2Vec2Phoneme_int8.mlpackage（或 .mlmodelc）和可选的 vocab.json 放入此文件夹，然后回到 EchoUS 设置页点击「扫描 Models 文件夹」。\n"
                .write(to: hint, atomically: true, encoding: .utf8)
        }
        return dir
    }

    init() {
        _ = modelsDirectory
        loadVocab(from: nil)
        scanModelsFolder()
    }

    func scanModelsFolder() {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let modelsDir = modelsDirectory
        let fm = FileManager.default

        var foundVocab: URL?
        var foundCompiled: URL?
        var foundPackage: URL?
        var topNames: [String] = []

        if let top = try? fm.contentsOfDirectory(at: modelsDir, includingPropertiesForKeys: nil) {
            topNames = top.map { $0.lastPathComponent }
        }

        // Recursively scan Documents/Models and Documents root (max depth 3, skip inside .mlmodelc/.mlpackage)
        func walk(_ dir: URL, depth: Int) {
            guard depth <= 3,
                  let entries = try? fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: [.isDirectoryKey]) else { return }
            for item in entries {
                let name = item.lastPathComponent
                let ext = item.pathExtension.lowercased()
                if name == "vocab.json" && foundVocab == nil {
                    foundVocab = item
                    continue
                }
                if ext == "mlmodelc" {
                    if foundCompiled == nil { foundCompiled = item }
                    continue // do not descend into compiled bundle
                }
                if ext == "mlpackage" {
                    if foundPackage == nil { foundPackage = item }
                    continue // do not descend into package bundle
                }
                let isDir = (try? item.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) ?? false
                if isDir && name != "Sessions" {
                    walk(item, depth: depth + 1)
                }
            }
        }

        walk(modelsDir, depth: 0)
        if foundCompiled == nil && foundPackage == nil {
            walk(docs, depth: 0)
        }

        loadVocab(from: foundVocab)

        if let compiled = foundCompiled {
            loadCompiledModel(at: compiled)
        } else if let pkg = foundPackage {
            compileAndLoadPackage(at: pkg)
        } else {
            DispatchQueue.main.async {
                self.isLoaded = false
                self.isBusy = false
                self.modelName = "未检测到模型"
                self.modelSizeText = ""
                let seen = topNames.isEmpty ? "空" : topNames.joined(separator: ", ")
                self.statusMessage = "未找到 .mlmodelc / .mlpackage（Models 目录当前看到：\(seen)）"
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
            let dest = self.modelsDirectory.appendingPathComponent(sourceURL.lastPathComponent)
            do {
                if fm.fileExists(atPath: dest.path) {
                    try fm.removeItem(at: dest)
                }
                try fm.copyItem(at: sourceURL, to: dest)
                self.scanModelsFolder()
            } catch {
                DispatchQueue.main.async {
                    self.statusMessage = "导入失败：\(error.localizedDescription)"
                }
            }
        }
    }

    private func loadVocab(from url: URL?) {
        var map = Self.defaultTIMITVocab
        if let url, let data = try? Data(contentsOf: url),
           let parsed = try? JSONDecoder().decode([String: Int].self, from: data) {
            map = parsed
        }
        self.tokenToId = map
        self.idToToken = Dictionary(uniqueKeysWithValues: map.map { ($0.value, $0.key) })
        self.padId = map["[PAD]"] ?? map["<pad>"] ?? 41
    }

    private func compileAndLoadPackage(at packageURL: URL) {
        DispatchQueue.global(qos: .userInitiated).async {
            DispatchQueue.main.async {
                self.isBusy = true
                self.statusMessage = "首次加载，正在设备端编译 \(packageURL.lastPathComponent)…"
            }
            do {
                let compiledTmp = try MLModel.compileModel(at: packageURL)
                let targetName = packageURL.deletingPathExtension().lastPathComponent + ".mlmodelc"
                let persistent = self.modelsDirectory.appendingPathComponent(targetName)
                let fm = FileManager.default
                if fm.fileExists(atPath: persistent.path) {
                    try fm.removeItem(at: persistent)
                }
                try fm.moveItem(at: compiledTmp, to: persistent)
                self.loadCompiledModel(at: persistent)
            } catch {
                DispatchQueue.main.async {
                    self.isBusy = false
                    self.isLoaded = false
                    self.statusMessage = "模型编译失败：\(error.localizedDescription)"
                }
            }
        }
    }

    private func loadCompiledModel(at url: URL) {
        DispatchQueue.main.async {
            self.isBusy = true
            self.statusMessage = "发现 \(url.lastPathComponent)，正在加载 Core ML（首次约 5–15 秒）…"
        }
        DispatchQueue.global(qos: .userInitiated).async {
            let modes: [(MLComputeUnits, String)] = [
                (.cpuAndGPU, "CPU+GPU"),
                (.all, "ANE+GPU+CPU"),
                (.cpuOnly, "CPU"),
            ]
            var lastError: Error?
            for (units, label) in modes {
                do {
                    let cfg = MLModelConfiguration()
                    cfg.computeUnits = units
                    let model = try MLModel(contentsOf: url, configuration: cfg)
                    let mb = Self.directorySizeMB(url)
                    DispatchQueue.main.async {
                        self.mlModel = model
                        self.isLoaded = true
                        self.isBusy = false
                        self.modelName = url.lastPathComponent
                        self.modelSizeText = String(format: "%.1f MB", mb)
                        self.statusMessage = "🟢 已就绪（\(label) · \(url.lastPathComponent)）"
                    }
                    return
                } catch {
                    lastError = error
                }
            }
            DispatchQueue.main.async {
                self.isBusy = false
                self.isLoaded = false
                self.statusMessage = "模型加载失败：\(lastError?.localizedDescription ?? "未知错误")"
            }
        }
    }

    /// Run Core ML Wav2Vec2 inference with zero-mean unit-variance normalization.
    func recognize(samples: [Float], sampleRate: Double = 16000.0) throws -> ModelPosteriorOutput {
        guard let model = mlModel else {
            throw NSError(domain: "ModelManager", code: 10, userInfo: [NSLocalizedDescriptionKey: "请先在「设置」中导入 Core ML 模型"])
        }
        guard samples.count >= 8000 else {
            throw NSError(domain: "ModelManager", code: 11, userInfo: [NSLocalizedDescriptionKey: "录音时间太短，请至少朗读 0.5 秒"])
        }

        // Clamp to 15s (max dynamic length in export_coreml.py)
        let clipped = Array(samples.prefix(16000 * 15))
        let n = clipped.count

        // Wav2Vec2FeatureExtractor do_normalize=True: zero-mean, unit-variance
        let mean = clipped.reduce(0, +) / Float(n)
        var sumSq: Float = 0
        for x in clipped {
            let d = x - mean
            sumSq += d * d
        }
        let std = sqrt(sumSq / Float(n) + 1e-7)

        let arr = try MLMultiArray(shape: [1, NSNumber(value: n)], dataType: .float32)
        let ptr = arr.dataPointer.assumingMemoryBound(to: Float.self)
        for i in 0..<n {
            ptr[i] = (clipped[i] - mean) / std
        }

        let inputName = model.modelDescription.inputDescriptionsByName.keys.first ?? "audio_16khz"
        let provider = try MLDictionaryFeatureProvider(dictionary: [inputName: MLFeatureValue(multiArray: arr)])
        let output = try model.prediction(from: provider)

        let outName = model.modelDescription.outputDescriptionsByName.keys.first ?? "logits"
        guard let logits = output.featureValue(for: outName)?.multiArrayValue else {
            throw NSError(domain: "ModelManager", code: 12, userInfo: [NSLocalizedDescriptionKey: "模型输出缺少 logits"])
        }

        let T = logits.shape[1].intValue
        let V = logits.shape[2].intValue
        let strideT = logits.strides[1].intValue
        let strideV = logits.strides[2].intValue

        var logProbs = [[Float]](repeating: [Float](repeating: -10, count: V), count: T)
        var predIds = [Int](repeating: padId, count: T)

        let isFP16 = (logits.dataType == .float16)
        for t in 0..<T {
            var row = [Float](repeating: 0, count: V)
            var maxVal: Float = -Float.greatestFiniteMagnitude
            var bestV = padId
            for v in 0..<V {
                let idx = t * strideT + v * strideV
                let val: Float
                if isFP16 {
                    val = logits[idx].floatValue
                } else {
                    val = logits.dataPointer.assumingMemoryBound(to: Float.self)[idx]
                }
                row[v] = val
                if val > maxVal {
                    maxVal = val
                    bestV = v
                }
            }
            predIds[t] = bestV
            var sumExp: Float = 0
            for v in 0..<V { sumExp += exp(row[v] - maxVal) }
            let logZ = maxVal + log(max(sumExp, 1e-12))
            for v in 0..<V { logProbs[t][v] = row[v] - logZ }
        }

        let ignore: Set<String> = ["[PAD]", "<pad>", "[UNK]", "<unk>", "<s>", "</s>", "|", " ", ""]
        var tokens: [String] = []
        var prev: Int? = nil
        for idx in predIds {
            if idx == prev { continue }
            prev = idx
            if idx == padId { continue }
            if let tok = idToToken[idx], !ignore.contains(tok) {
                tokens.append(tok)
            }
        }

        return ModelPosteriorOutput(
            tokens: tokens,
            logProbs: logProbs,
            durationSec: Double(n) / sampleRate,
            idToToken: idToToken,
            tokenToId: tokenToId,
            padId: padId
        )
    }

    private static func directorySizeMB(_ url: URL) -> Double {
        let fm = FileManager.default
        guard let enumerator = fm.enumerator(at: url, includingPropertiesForKeys: [.fileSizeKey]) else { return 0 }
        var total: Int64 = 0
        for case let fileURL as URL in enumerator {
            if let sz = try? fileURL.resourceValues(forKeys: [.fileSizeKey]).fileSize {
                total += Int64(sz)
            }
        }
        return Double(total) / (1024.0 * 1024.0)
    }
}
