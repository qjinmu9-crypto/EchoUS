import Foundation

/// On-device American English G2P (CMUdict + Weak Forms + Flap/Glottal-T + D-Flap),
/// OOV-wildcard DP Aligner, and CTC Viterbi Forced-Alignment GOP Scorer.
final class PhonemeEngine {
    static let shared = PhonemeEngine()

    private var cmuDict: [String: [String]] = [:]

    private let vowels: Set<String> = [
        "AA", "AE", "AH", "AO", "AW", "AX", "AY",
        "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"
    ]

    // Teaching IPA display table (preserves ʌ vs ə, ɔ, ʒ, ɾ, ʔ)
    let displayIPA: [String: String] = [
        "AA": "ɑ", "AE": "æ", "AH": "ʌ", "AX": "ə", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ",
        "EH": "ɛ", "ER": "ɝ", "EY": "eɪ", "IH": "ɪ", "IY": "i", "OW": "oʊ", "OY": "ɔɪ",
        "UH": "ʊ", "UW": "u", "P": "p", "B": "b", "T": "t", "T_FLAP": "ɾ", "T_GLOTTAL": "ʔ",
        "D": "d", "D_FLAP": "ɾ", "K": "k", "G": "ɡ", "CH": "tʃ", "JH": "dʒ", "F": "f",
        "V": "v", "TH": "θ", "DH": "ð", "S": "s", "Z": "z", "SH": "ʃ", "ZH": "ʒ",
        "HH": "h", "M": "m", "N": "n", "NG": "ŋ", "L": "l", "R": "ɹ", "W": "w", "Y": "j"
    ]

    // TIMIT 42-token acceptable realizations
    private let timitMap: [String: [[String]]] = [
        "AA": [["ɑ"]], "AE": [["æ"]], "AH": [["ə"]], "AX": [["ə"], ["ɪ"]],
        "AO": [["ɑ"], ["oʊ"]], "EH": [["ɛ"]], "ER": [["ɝ"], ["ə", "ɹ"]],
        "IH": [["ɪ"], ["ə"]], "IY": [["i"]], "UH": [["ʊ"]], "UW": [["u"]],
        "AY": [["aɪ"], ["ɑ", "ɪ"]], "AW": [["aʊ"], ["ɑ", "ʊ"]], "OY": [["ɔɪ"], ["oʊ", "ɪ"]],
        "EY": [["eɪ"], ["ɛ", "ɪ"]], "OW": [["oʊ"]],
        "P": [["p"]], "B": [["b"]], "T": [["t"]], "D": [["d"]], "K": [["k"]], "G": [["g"]],
        "CH": [["ʧ"], ["t", "ʃ"]], "JH": [["ʤ"], ["d", "ʃ"]],
        "F": [["f"]], "V": [["v"]], "TH": [["θ"]], "DH": [["ð"]],
        "S": [["s"]], "Z": [["z"]], "SH": [["ʃ"]], "ZH": [["ʃ"], ["ʤ"]], "HH": [["h"]],
        "M": [["m"]], "N": [["n"]], "NG": [["ŋ"], ["n", "g"]],
        "L": [["l"]], "R": [["ɹ"], ["ɝ"]], "W": [["w"]], "Y": [["j"]]
    ]

    private let weakForms: [String: (strong: [[String]], weak: [[String]])] = [
        "to": ([["T", "UW"]], [["T", "AX"], ["T", "UH"]]),
        "of": ([["AH", "V"], ["AA", "V"]], [["AX", "V"], ["AX"]]),
        "for": ([["F", "AO", "R"]], [["F", "ER"]]),
        "at": ([["AE", "T"]], [["AX", "T"]]),
        "from": ([["F", "R", "AH", "M"]], [["F", "R", "AX", "M"], ["F", "ER", "M"]]),
        "a": ([["EY"]], [["AX"]]),
        "an": ([["AE", "N"]], [["AX", "N"]]),
        "the": ([["DH", "IY"]], [["DH", "AX"], ["DH", "IH"]]),
        "some": ([["S", "AH", "M"]], [["S", "AX", "M"]]),
        "that": ([["DH", "AE", "T"]], [["DH", "AX", "T"]]),
        "and": ([["AE", "N", "D"]], [["AX", "N", "D"], ["AX", "N"], ["N"]]),
        "but": ([["B", "AH", "T"]], [["B", "AX", "T"]]),
        "or": ([["AO", "R"]], [["ER"]]),
        "as": ([["AE", "Z"]], [["AX", "Z"]]),
        "than": ([["DH", "AE", "N"]], [["DH", "AX", "N"]]),
        "can": ([["K", "AE", "N"]], [["K", "AX", "N"], ["K", "N"]]),
        "was": ([["W", "AA", "Z"], ["W", "AH", "Z"]], [["W", "AX", "Z"]]),
        "are": ([["AA", "R"]], [["ER"]]),
        "is": ([["IH", "Z"]], [["AX", "Z"], ["Z"]]),
        "be": ([["B", "IY"]], [["B", "IH"]]),
        "do": ([["D", "UW"]], [["D", "AX"], ["D", "UH"]]),
        "have": ([["HH", "AE", "V"]], [["HH", "AX", "V"]]),
        "you": ([["Y", "UW"]], [["Y", "AX"], ["Y", "UH"]]),
        "your": ([["Y", "AO", "R"]], [["Y", "ER"]]),
        "him": ([["HH", "IH", "M"]], [["HH", "AX", "M"], ["IH", "M"]]),
        "her": ([["HH", "ER"]], [["ER"]]),
        "he": ([["HH", "IY"]], [["HH", "IH"]]),
        "she": ([["SH", "IY"]], [["SH", "IH"]]),
        "we": ([["W", "IY"]], [["W", "IH"]]),
        "them": ([["DH", "EH", "M"]], [["DH", "AX", "M"]]),
    ]

    private init() {
        loadCMUDict()
    }

    private func loadCMUDict() {
        guard let url = Bundle.main.url(forResource: "cmudict", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let parsed = try? JSONDecoder().decode([String: [String]].self, from: data) else {
            return
        }
        self.cmuDict = parsed
    }

    func teachingIPA(for phones: [String]) -> String {
        phones.map { displayIPA[$0] ?? $0.lowercased() }.joined()
    }

    func acceptable(for arpa: String, flapPolicy: FlapTPolicy) -> [[String]] {
        if arpa == "T_FLAP" {
            return flapPolicy == .both ? [["ɾ"], ["t"]] : [["ɾ"]]
        }
        if arpa == "D_FLAP" { return [["d"], ["ɾ"]] }
        if arpa == "T_GLOTTAL" { return [["t"], ["d"], ["ɾ"], []] }
        return timitMap[arpa] ?? [[arpa.lowercased()]]
    }

    private func stripStress(_ p: String) -> String {
        if let last = p.last, "012".contains(last) { return String(p.dropLast()) }
        return p
    }

    private func normalizePhone(_ raw: String) -> String {
        raw == "AH0" ? "AX" : stripStress(raw)
    }

    private func annotateAllophones(_ raw: [String]) -> [String] {
        var out: [String] = []
        let n = raw.count
        for i in 0..<n {
            let base = stripStress(raw[i])
            if (base == "T" || base == "D") && i > 0 && i < n - 1 {
                let prev = stripStress(raw[i - 1])
                let nextRaw = raw[i + 1]
                let prevOK = vowels.contains(prev) || prev == "R"
                let nextUnstressedVowel = vowels.contains(stripStress(nextRaw)) && nextRaw.last == "0"
                if base == "T" && prevOK && nextUnstressedVowel {
                    if nextRaw == "AH0" && i + 2 == n - 1 && stripStress(raw[i + 2]) == "N" {
                        out.append("T_GLOTTAL")
                        continue
                    }
                    out.append("T_FLAP")
                    continue
                }
                if base == "D" && prevOK && nextUnstressedVowel {
                    out.append("D_FLAP")
                    continue
                }
            }
            out.append(normalizePhone(raw[i]))
        }
        return out
    }

    func textToTargets(_ text: String) -> [WordTarget] {
        let cleaned = text.replacingOccurrences(of: "’", with: "'").replacingOccurrences(of: "‘", with: "'")
        let pattern = #"([A-Za-z]+(?:'[A-Za-z]+)*)|([.,;?!]+)"#
        guard let regex = try? NSRegularExpression(pattern: pattern) else { return [] }
        let ns = cleaned as NSString
        let matches = regex.matches(in: cleaned, range: NSRange(location: 0, length: ns.length))

        var tokens: [(word: String, initial: Bool, boundaryAfter: Bool)] = []
        var nextInit = true
        for m in matches {
            if m.range(at: 1).location != NSNotFound {
                tokens.append((ns.substring(with: m.range(at: 1)), nextInit, false))
                nextInit = false
            } else if m.range(at: 2).location != NSNotFound && !tokens.isEmpty {
                tokens[tokens.count - 1].boundaryAfter = true
                nextInit = true
            }
        }
        if !tokens.isEmpty { tokens[tokens.count - 1].boundaryAfter = true }

        var targets: [WordTarget] = []
        for (tok, isInit, boundaryAfter) in tokens {
            let key = tok.lowercased()
            if let fw = weakForms[key] {
                var vars: [PronunciationVariant] = []
                var seen = Set<[String]>()
                let weakSet = Set(fw.weak)
                for seq in fw.strong where !seen.contains(seq) {
                    vars.append(PronunciationVariant(phones: seq, tag: weakSet.contains(seq) ? "neutral" : "strong"))
                    seen.insert(seq)
                }
                if !boundaryAfter {
                    for seq in fw.weak where !seen.contains(seq) {
                        vars.append(PronunciationVariant(phones: seq, tag: "weak"))
                        seen.insert(seq)
                    }
                }
                targets.append(WordTarget(word: tok, normalized: key, variants: vars, isOOV: false, isFunctionWord: true, phraseBoundaryAfter: boundaryAfter, phraseInitial: isInit))
            } else if let entries = cmuDict[key] {
                var vars: [PronunciationVariant] = []
                var seen = Set<[String]>()
                for line in entries {
                    let raw = line.split(separator: " ").map(String.init)
                    let ann = annotateAllophones(raw)
                    if !seen.contains(ann) {
                        vars.append(PronunciationVariant(phones: ann, tag: "standard"))
                        seen.insert(ann)
                    }
                    // Syllabic L/N variant (e.g. little, bottle, button)
                    if raw.count >= 3 && raw[raw.count - 2] == "AH0" {
                        let lastBase = stripStress(raw[raw.count - 1])
                        let prevBase = stripStress(raw[raw.count - 3])
                        if (lastBase == "L" || lastBase == "N") && !vowels.contains(prevBase) {
                            let collapsed = Array(ann.dropLast(2)) + [ann.last!]
                            if !seen.contains(collapsed) {
                                vars.append(PronunciationVariant(phones: collapsed, tag: "standard"))
                                seen.insert(collapsed)
                            }
                        }
                    }
                }
                targets.append(WordTarget(word: tok, normalized: key, variants: vars, isOOV: false, isFunctionWord: false, phraseBoundaryAfter: boundaryAfter, phraseInitial: isInit))
            } else {
                targets.append(WordTarget(word: tok, normalized: key, variants: [], isOOV: true, isFunctionWord: false, phraseBoundaryAfter: boundaryAfter, phraseInitial: isInit))
            }
        }

        // Cross-word flap-T (respecting phrase boundaries)
        for i in 0..<targets.count {
            if !targets[i].phraseBoundaryAfter && i + 1 < targets.count {
                let nextStartsVowel = targets[i + 1].variants.contains { v in
                    guard let first = v.phones.first else { return false }
                    return vowels.contains(first)
                }
                if nextStartsVowel {
                    var existing = Set(targets[i].variants.map { $0.phones })
                    var extras: [PronunciationVariant] = []
                    for v in targets[i].variants {
                        if v.phones.count >= 2 && v.phones.last == "T" {
                            let prev = v.phones[v.phones.count - 2]
                            if vowels.contains(prev) || prev == "R" {
                                let cand = Array(v.phones.dropLast()) + ["T_FLAP"]
                                if !existing.contains(cand) {
                                    extras.append(PronunciationVariant(phones: cand, tag: v.tag))
                                    existing.insert(cand)
                                }
                            }
                        }
                    }
                    targets[i].variants.append(contentsOf: extras)
                }
            }
            if targets[i].normalized == "to" && i > 0 && !targets[i - 1].phraseBoundaryAfter {
                let prevVocalic = targets[i - 1].variants.contains { v in
                    guard let last = v.phones.last else { return false }
                    return vowels.contains(last) || last == "R"
                }
                if prevVocalic {
                    var existing = Set(targets[i].variants.map { $0.phones })
                    var extras: [PronunciationVariant] = []
                    for v in targets[i].variants where v.tag == "weak" && v.phones.first == "T" {
                        let cand = ["T_FLAP"] + Array(v.phones.dropFirst())
                        if !existing.contains(cand) {
                            extras.append(PronunciationVariant(phones: cand, tag: v.tag))
                            existing.insert(cand)
                        }
                    }
                    targets[i].variants.append(contentsOf: extras)
                }
            }
        }

        return targets
    }

    // MARK: - Edit-Distance Assessment
    func assessEditDistance(text: String, recognized: [String], flapPolicy: FlapTPolicy) -> AssessmentResult {
        let targets = textToTargets(text)
        let W = targets.count
        let M = recognized.count
        let INF = 1_000_000

        var dp = Array(repeating: Array(repeating: INF, count: M + 1), count: W + 1)
        var choice: [[(start: Int, variant: PronunciationVariant?)?]] = Array(
            repeating: Array(repeating: nil, count: M + 1),
            count: W + 1
        )
        dp[0][0] = 0

        for w in 0..<W {
            let wt = targets[w]
            if wt.variants.isEmpty {
                let maxWild = w == W - 1 ? M : max(3, Int(Double(wt.word.count) * 1.6))
                for s in 0...M where dp[w][s] < INF {
                    let lim = min(M, s + maxWild)
                    for e in s...lim where dp[w][s] < dp[w + 1][e] {
                        dp[w + 1][e] = dp[w][s]
                        choice[w + 1][e] = (s, nil)
                    }
                }
                continue
            }

            let maxSpan = (wt.variants.map { $0.phones.count }.max() ?? 1) * 2 + 3
            for s in 0...M where dp[w][s] < INF {
                let maxEnd = w == W - 1 ? M : min(M, s + maxSpan)
                let slice = Array(recognized[s..<maxEnd])
                for v in wt.variants {
                    let row = variantPrefixCosts(v.phones, slice, flapPolicy)
                    for len in 0...slice.count {
                        let tot = dp[w][s] + row[len]
                        if tot < dp[w + 1][s + len] {
                            dp[w + 1][s + len] = tot
                            choice[w + 1][s + len] = (s, v)
                        }
                    }
                }
            }
        }

        var assessed: [AssessedWord] = []
        var curJ = M
        var totalPhones = 0
        var totalErrors = 0
        var diffParts: [String] = []

        for w in stride(from: W - 1, through: 0, by: -1) {
            let wt = targets[w]
            guard let step = choice[w + 1][curJ] else {
                assessed.append(AssessedWord(word: wt.word, status: .ok, subTag: "OOV", targetIPA: "OOV", recognizedIPA: "", note: "跳过"))
                continue
            }
            let span = Array(recognized[step.start..<curJ])
            if let v = step.variant {
                let dist = variantPrefixCosts(v.phones, span, flapPolicy)[span.count]
                totalPhones += v.phones.count
                totalErrors += min(dist, v.phones.count)
                let tIPA = teachingIPA(for: v.phones)
                let rIPA = span.joined(separator: " ")
                let hasFlap = v.phones.contains("T_FLAP") && span.contains("ɾ")
                let hasFullT = v.phones.contains("T_FLAP") && span.contains("t")

                let status: WordStatus
                let subTag: String
                let note: String
                var pat: String? = nil
                var pTitle: String? = nil

                if dist > 0 {
                    status = .err
                    subTag = "差\(dist)音"
                    note = "目标 /\(tIPA)/，识别 /\(rIPA)/"
                    pat = "\(wt.word): /\(tIPA)/→/\(rIPA)/"
                    pTitle = "\(wt.word) 发音偏差"
                    diffParts.append("\(wt.word):/\(tIPA)/->/\(rIPA)/")
                } else if hasFullT {
                    status = .warn
                    subTag = "清晰 t"
                    note = "发成了清晰 /t/（美音常弱化为闪音 /ɾ/）"
                    pat = "ɾ → t"
                    pTitle = "元音间 Flap-T 发成清晰 /t/"
                    diffParts.append("\(wt.word)(清晰t)")
                } else if hasFlap {
                    status = .natural
                    subTag = "ɾ 闪音"
                    note = "使用了地道美音闪音 /ɾ/"
                    diffParts.append("\(wt.word)(flap_t)")
                } else if wt.isFunctionWord && v.tag == "weak" {
                    status = .natural
                    subTag = "弱读"
                    note = "弱读了，很自然"
                    diffParts.append("\(wt.word)(弱读)")
                } else {
                    status = .ok
                    subTag = "准确"
                    note = "发音准确"
                }

                assessed.append(AssessedWord(word: wt.word, status: status, subTag: subTag, pattern: pat, patternTitle: pTitle, targetIPA: tIPA, recognizedIPA: rIPA, note: note))
            } else {
                assessed.append(AssessedWord(word: wt.word, status: .ok, subTag: "OOV", targetIPA: "OOV", recognizedIPA: span.joined(separator: " "), note: "超纲词（通配跳过）"))
            }
            curJ = step.start
        }
        assessed.reverse()
        diffParts.reverse()

        let acc = totalPhones > 0 ? max(0, Int(round(100.0 * Double(totalPhones - totalErrors) / Double(totalPhones)))) : 100
        return AssessmentResult(
            mode: .editDistance,
            text: text,
            score: acc,
            headline: "编辑距离对齐：\(acc)%",
            summary: "识别：/\(recognized.joined(separator: " "))/",
            compactDiff: diffParts.isEmpty ? "ALL_OK" : diffParts.joined(separator: " | "),
            words: assessed,
            timestamp: Date()
        )
    }

    private func variantPrefixCosts(_ target: [String], _ slice: [String], _ flapPolicy: FlapTPolicy) -> [Int] {
        let n = target.count
        let L = slice.count
        let INF = 1_000_000
        var dp = Array(repeating: Array(repeating: INF, count: L + 1), count: n + 1)
        dp[0][0] = 0
        for i in 0...n {
            for j in 0...L {
                let cur = dp[i][j]
                if cur >= INF { continue }
                if j < L && cur + 1 < dp[i][j + 1] { dp[i][j + 1] = cur + 1 }
                if i < n {
                    let accepts = acceptable(for: target[i], flapPolicy: flapPolicy)
                    var len0 = false
                    var len1 = false
                    for r in accepts {
                        let k = r.count
                        if k == 0 {
                            if cur < dp[i + 1][j] { dp[i + 1][j] = cur }
                            len0 = true
                        } else if j + k <= L && Array(slice[j..<(j + k)]) == r {
                            if cur < dp[i + 1][j + k] { dp[i + 1][j + k] = cur }
                            if k == 1 { len1 = true }
                        }
                    }
                    if !len0 && cur + 1 < dp[i + 1][j] { dp[i + 1][j] = cur + 1 }
                    if j < L && !len1 && cur + 1 < dp[i + 1][j + 1] { dp[i + 1][j + 1] = cur + 1 }
                }
            }
        }
        return dp[n]
    }

    // MARK: - CTC Forced Alignment + GOP (0-100)
    func assessGOP(text: String, posterior: ModelPosteriorOutput, flapPolicy: FlapTPolicy) -> AssessmentResult {
        let targets = textToTargets(text)
        let T = posterior.logProbs.count
        let V = posterior.logProbs.first?.count ?? 0
        guard T > 0, V > 0 else {
            return AssessmentResult(mode: .gop, text: text, score: 0, headline: "音频为空", summary: "", compactDiff: "EMPTY", words: [], timestamp: Date())
        }

        // Flat target tokens
        var entries: [(wIdx: Int, arpa: String, primaryTok: String, accIds: [Int])] = []
        for (wIdx, wt) in targets.enumerated() {
            let phones = wt.primaryPhones
            for arpa in phones {
                let accIds = acceptable(for: arpa, flapPolicy: flapPolicy)
                    .filter { $0.count == 1 }
                    .compactMap { posterior.tokenToId[$0[0]] }
                if let firstId = accIds.first, let tok = posterior.idToToken[firstId] {
                    entries.append((wIdx, arpa, tok, accIds))
                }
            }
        }

        let spans = ctcViterbiAlign(logProbs: posterior.logProbs, tokenIds: entries.map { $0.accIds[0] }, blankId: posterior.padId)
        let secPerFrame = posterior.durationSec / Double(max(1, T))

        let ignoreToks: Set<String> = ["[PAD]", "<pad>", "[UNK]", "<unk>", "<s>", "</s>", "|", " "]
        let ignoreIds = Set(ignoreToks.compactMap { posterior.tokenToId[$0] } + [posterior.padId])

        var byWord: [Int: [PhoneGOPItem]] = [:]
        for (idx, entry) in entries.enumerated() {
            let (t0, t1) = spans[idx]
            var diffs: [Float] = []
            var compCounts: [Int: Int] = [:]
            for t in t0...t1 {
                let row = posterior.logProbs[t]
                let targetLP = entry.accIds.map { row[$0] }.max() ?? -10
                var bestLP: Float = -1e9
                var bestId = posterior.padId
                for v in 0..<V where !ignoreIds.contains(v) {
                    if row[v] > bestLP {
                        bestLP = row[v]
                        bestId = v
                    }
                }
                diffs.append(targetLP - bestLP)
                compCounts[bestId, default: 0] += 1
            }
            diffs.sort()
            let keep = max(1, (diffs.count + 1) / 2)
            let topMean = diffs.suffix(keep).reduce(0, +) / Float(keep)
            let score = max(0, min(100, Int(round(100.0 * exp(Double(topMean) / 2.2)))))
            let compId = compCounts.max(by: { $0.value < $1.value })?.key ?? posterior.padId
            let compTok = posterior.idToToken[compId] ?? "?"
            let status: WordStatus = score >= 75 ? .ok : (score >= 55 ? .warn : .err)
            byWord[entry.wIdx, default: []].append(
                PhoneGOPItem(
                    ipa: displayIPA[entry.arpa] ?? entry.arpa.lowercased(),
                    score: score,
                    status: status,
                    competitor: compTok,
                    startSec: Double(t0) * secPerFrame,
                    endSec: Double(t1 + 1) * secPerFrame
                )
            )
        }

        var wordsOut: [AssessedWord] = []
        var allScores: [Int] = []
        var diffParts: [String] = []

        for (wIdx, wt) in targets.enumerated() {
            let ps = byWord[wIdx] ?? []
            if ps.isEmpty {
                wordsOut.append(AssessedWord(word: wt.word, status: .ok, score: 100, subTag: "OOV", targetIPA: "OOV", recognizedIPA: "", note: "超纲词跳过"))
                continue
            }
            let avg = Int(round(Double(ps.reduce(0) { $0 + $1.score }) / Double(ps.count)))
            allScores.append(contentsOf: ps.map { $0.score })
            let low = ps.filter { $0.status == .err }
            let status: WordStatus = !low.isEmpty ? .err : (ps.contains { $0.status == .warn } ? .warn : .ok)
            var pat: String? = nil
            var pTitle: String? = nil
            var note = "GOP 均分 \(avg) 分"
            if let firstLow = low.first {
                pat = "\(firstLow.ipa) → \(firstLow.competitor)"
                pTitle = "GOP 低分：/\(firstLow.ipa)/ 偏像 /\(firstLow.competitor)/"
                note = "/\(firstLow.ipa)/ 仅 \(firstLow.score) 分（声学最像 /\(firstLow.competitor)/）"
                diffParts.append("\(wt.word):\(firstLow.ipa)->\(firstLow.competitor)(\(firstLow.score)分)")
            }
            wordsOut.append(
                AssessedWord(
                    word: wt.word,
                    status: status,
                    score: avg,
                    subTag: "\(avg)分",
                    pattern: pat,
                    patternTitle: pTitle,
                    targetIPA: ps.map { $0.ipa }.joined(separator: " "),
                    recognizedIPA: ps.map { "\($0.competitor)(\($0.score))" }.joined(separator: " "),
                    note: note,
                    phones: ps
                )
            )
        }

        let overall = allScores.isEmpty ? 100 : Int(round(Double(allScores.reduce(0, +)) / Double(allScores.count)))
        return AssessmentResult(
            mode: .gop,
            text: text,
            score: overall,
            headline: "GOP 逐音素打分：\(overall) 分",
            summary: "点击任意词查看每个音素的 0–100 GOP 得分条",
            compactDiff: diffParts.isEmpty ? "GOP_ALL_OK(\(overall)分)" : diffParts.joined(separator: " | "),
            words: wordsOut,
            timestamp: Date()
        )
    }

    private func ctcViterbiAlign(logProbs: [[Float]], tokenIds: [Int], blankId: Int) -> [(Int, Int)] {
        let T = logProbs.count
        let N = tokenIds.count
        guard T > 0, N > 0 else { return [] }
        let S = 2 * N + 1
        var states = Array(repeating: blankId, count: S)
        for i in 0..<N { states[2 * i + 1] = tokenIds[i] }

        let NEG: Double = -1e15
        var dp = Array(repeating: Array(repeating: NEG, count: S), count: T)
        var bp = Array(repeating: Array(repeating: 0, count: S), count: T)

        dp[0][0] = Double(logProbs[0][states[0]])
        if S > 1 { dp[0][1] = Double(logProbs[0][states[1]]) }

        for t in 1..<T {
            for s in 0..<S {
                var best = dp[t - 1][s]
                var prev = s
                if s >= 1 && dp[t - 1][s - 1] > best {
                    best = dp[t - 1][s - 1]
                    prev = s - 1
                }
                if s >= 2 && states[s] != blankId && states[s] != states[s - 2] && dp[t - 1][s - 2] > best {
                    best = dp[t - 1][s - 2]
                    prev = s - 2
                }
                dp[t][s] = best + Double(logProbs[t][states[s]])
                bp[t][s] = prev
            }
        }

        var endS = S - 1
        if S >= 2 && dp[T - 1][S - 2] > dp[T - 1][S - 1] { endS = S - 2 }
        var path = Array(repeating: 0, count: T)
        path[T - 1] = endS
        for t in stride(from: T - 2, through: 0, by: -1) {
            path[t] = bp[t + 1][path[t + 1]]
        }

        var spans: [(Int, Int)] = []
        for i in 0..<N {
            let targetS = 2 * i + 1
            var first = -1, last = -1
            for t in 0..<T where path[t] == targetS {
                if first == -1 { first = t }
                last = t
            }
            if first != -1 {
                spans.append((first, last))
            } else {
                let est = min(T - 1, Int(Double(i) / Double(max(1, N)) * Double(T)))
                spans.append((est, est))
            }
        }
        return spans
    }
}
