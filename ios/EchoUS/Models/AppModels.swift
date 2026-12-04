import Foundation

enum ScoringMode: String, Codable, CaseIterable, Identifiable {
    case editDistance = "edit_distance"
    case gop = "gop"
    var id: String { rawValue }
    var title: String {
        switch self {
        case .editDistance: return "编辑距离对齐"
        case .gop: return "GOP 逐音素打分"
        }
    }
}

enum FlapTPolicy: String, Codable, CaseIterable, Identifiable {
    case both = "both"
    case strict = "strict"
    var id: String { rawValue }
    var title: String {
        switch self {
        case .both: return "两者都算对（打标）"
        case .strict: return "严格美音（必须 /ɾ/）"
        }
    }
}

enum WordStatus: String, Codable {
    case ok, natural, warn, err
}

struct PronunciationVariant: Hashable, Codable {
    let phones: [String]
    let tag: String // standard, strong, weak, neutral
}

struct WordTarget: Identifiable {
    let id = UUID()
    let word: String
    let normalized: String
    var variants: [PronunciationVariant]
    let isOOV: Bool
    let isFunctionWord: Bool
    let phraseBoundaryAfter: Bool
    let phraseInitial: Bool

    var primaryPhones: [String] {
        if let v = variants.first(where: { ["standard", "strong", "neutral"].contains($0.tag) }) {
            return v.phones
        }
        return variants.first?.phones ?? []
    }
}

struct PhoneGOPItem: Identifiable, Codable {
    let id: UUID
    let ipa: String
    let score: Int
    let status: WordStatus
    let competitor: String
    let startSec: Double
    let endSec: Double

    init(ipa: String, score: Int, status: WordStatus, competitor: String, startSec: Double, endSec: Double) {
        self.id = UUID()
        self.ipa = ipa
        self.score = score
        self.status = status
        self.competitor = competitor
        self.startSec = startSec
        self.endSec = endSec
    }
}

struct AssessedWord: Identifiable, Codable {
    let id: UUID
    let word: String
    let status: WordStatus
    let score: Int?
    let subTag: String
    let pattern: String?
    let patternTitle: String?
    let targetIPA: String
    let recognizedIPA: String
    let note: String
    let phones: [PhoneGOPItem]

    init(
        word: String,
        status: WordStatus,
        score: Int? = nil,
        subTag: String,
        pattern: String? = nil,
        patternTitle: String? = nil,
        targetIPA: String,
        recognizedIPA: String,
        note: String,
        phones: [PhoneGOPItem] = []
    ) {
        self.id = UUID()
        self.word = word
        self.status = status
        self.score = score
        self.subTag = subTag
        self.pattern = pattern
        self.patternTitle = patternTitle
        self.targetIPA = targetIPA
        self.recognizedIPA = recognizedIPA
        self.note = note
        self.phones = phones
    }
}

struct AssessmentResult: Codable {
    let mode: ScoringMode
    let text: String
    let score: Int
    let headline: String
    let summary: String
    let compactDiff: String
    let words: [AssessedWord]
    let timestamp: Date
}

struct MistakeItem: Identifiable, Codable {
    let id: String
    var pattern: String
    var title: String
    var count: Int
    var examples: [String]
    var lastSeen: String
    var source: String
}

struct ToolTracePill: Identifiable, Codable {
    let id: UUID
    let name: String
    let argsPreview: String
    let ok: Bool

    init(name: String, argsPreview: String, ok: Bool) {
        self.id = UUID()
        self.name = name
        self.argsPreview = argsPreview
        self.ok = ok
    }
}

struct ChatBubble: Identifiable, Codable {
    let id: UUID
    let role: String // "user" | "ai" | "system_notice"
    var text: String
    var tools: [ToolTracePill]
    var meta: String
    var isError: Bool

    init(role: String, text: String, tools: [ToolTracePill] = [], meta: String = "", isError: Bool = false) {
        self.id = UUID()
        self.role = role
        self.text = text
        self.tools = tools
        self.meta = meta
        self.isError = isError
    }
}

struct ChatSessionMeta: Identifiable, Codable {
    let id: String
    var title: String
    var messageCount: Int
}

struct APIConfig: Codable {
    var provider: String = "openai" // "openai" | "gemini"
    var baseURL: String = "https://api.openai.com/v1"
    var model: String = "gpt-4o-mini"
    var apiKey: String = ""
}

struct ContextPermissions: Codable {
    var draft: Bool = true
    var result: Bool = true
    var mistakes: Bool = true
    var settings: Bool = true
}

struct ReadingMaterial: Identifiable, Codable {
    let id: String
    var title: String
    var category: String
    var sentences: [String]
    var sentenceScores: [String: Int]
    var practiceCount: Int

    var masteredCount: Int {
        sentences.indices.filter { (sentenceScores["\($0)"] ?? 0) >= 85 }.count
    }

    var mastery: Int {
        guard !sentences.isEmpty else { return 0 }
        let total = sentences.indices.reduce(0) { $0 + (sentenceScores["\($1)"] ?? 0) }
        return Int(round(Double(total) / Double(sentences.count)))
    }
}

struct ArticulatorTarget: Identifiable {
    let id = UUID()
    let word: String
    let arpaPhones: [String]
}
