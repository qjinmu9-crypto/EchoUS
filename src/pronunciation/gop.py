"""CTC Forced Alignment & Goodness of Pronunciation (GOP) Per-Phoneme Scorer.

Uses the known target text + Wav2Vec2 frame-level log posteriors (T, V) to:
  1. Force-align each target phoneme to its exact frame span [t_start, t_end]
     using exact CTC Viterbi alignment (pure NumPy, no torchaudio dependency).
  2. Compute Witt & Young log-posterior ratio GOP per phoneme:
        GOP(p) = mean_{t in span} [ max_{q in accept(p)} log P(q|x_t) - max_{r != blank} log P(r|x_t) ]
  3. Map GOP to an intuitive 0..100 score per phoneme & per word, alongside the
     top acoustic competitor phone and start/end timestamps.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .aligner import align_utterance
from .g2p import WordTarget
from .recognizer import PosteriorRecognition
from .symbol_map import FlapTPolicy, SymbolMap


@dataclass
class PhoneGOPScore:
    arpa: str
    display_ipa: str
    model_token: str
    score: int              # 0..100
    gop_log: float          # <= 0.0
    status: str             # "ok" | "warn" | "err"
    top_competitor: str     # highest-probability acoustic phone in span
    start_sec: float
    end_sec: float


@dataclass
class WordGOPResult:
    word: str
    word_index: int
    is_oov: bool
    is_function_word: bool
    score: int              # 0..100 average over word's phones
    status: str             # "ok" | "warn" | "err"
    target_ipa: str
    phones: list[PhoneGOPScore] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class GOPResult:
    text: str
    overall_score: int      # 0..100
    duration_sec: float
    words: list[WordGOPResult]
    compact_diff: str


def _ctc_viterbi_align(
    log_probs: np.ndarray,
    token_ids: list[int],
    blank_id: int,
) -> list[tuple[int, int]]:
    """Exact CTC Viterbi forced alignment.

    Args:
        log_probs: (T, V) float32 log-probabilities.
        token_ids: length-N sequence of target vocab IDs.
        blank_id: CTC blank/pad token ID.

    Returns:
        List of N (t_start, t_end_inclusive) frame spans for each target token.
    """
    T = log_probs.shape[0]
    N = len(token_ids)
    if N == 0 or T == 0:
        return []

    # Expanded CTC state sequence: [blank, tok_0, blank, tok_1, ..., blank]
    S = 2 * N + 1
    states = np.full(S, blank_id, dtype=np.int32)
    for i, tid in enumerate(token_ids):
        states[2 * i + 1] = tid

    NEG_INF = -1e18
    dp = np.full((T, S), NEG_INF, dtype=np.float64)
    bp = np.zeros((T, S), dtype=np.int32)

    dp[0, 0] = log_probs[0, states[0]]
    if S > 1:
        dp[0, 1] = log_probs[0, states[1]]

    for t in range(1, T):
        emit = log_probs[t, states]
        prev = dp[t - 1]
        for s in range(S):
            best_score = prev[s]
            best_prev = s
            if s >= 1 and prev[s - 1] > best_score:
                best_score = prev[s - 1]
                best_prev = s - 1
            # Skip blank between two DIFFERENT consecutive target tokens
            if s >= 2 and states[s] != blank_id and states[s] != states[s - 2]:
                if prev[s - 2] > best_score:
                    best_score = prev[s - 2]
                    best_prev = s - 2
            dp[t, s] = best_score + emit[s]
            bp[t, s] = best_prev

    # End in last token state or final blank state
    end_s = S - 1
    if S >= 2 and dp[T - 1, S - 2] > dp[T - 1, S - 1]:
        end_s = S - 2

    path = np.zeros(T, dtype=np.int32)
    path[T - 1] = end_s
    for t in range(T - 2, -1, -1):
        path[t] = bp[t + 1, path[t + 1]]

    # Collect frame spans for each odd state (2*i + 1)
    spans: list[tuple[int, int]] = []
    for i in range(N):
        target_state = 2 * i + 1
        frames = np.where(path == target_state)[0]
        if len(frames) > 0:
            spans.append((int(frames[0]), int(frames[-1])))
        else:
            # Fallback if audio was too short for all tokens
            est = min(T - 1, int((i / max(1, N)) * T))
            spans.append((est, est))
    return spans


def score_utterance_gop(
    text: str,
    word_targets: list[WordTarget],
    posterior: PosteriorRecognition,
    symbol_map: SymbolMap,
    flap_policy: FlapTPolicy | None = None,
) -> GOPResult:
    """Force-align target phonemes and compute per-phoneme 0..100 GOP scores."""
    policy = flap_policy or FlapTPolicy(accept_full_t=True)
    log_probs = posterior.log_probs  # (T, V)
    T, V = log_probs.shape
    blank_id = posterior.pad_id
    tok2id = posterior.token_to_id
    id2tok = posterior.id_to_token
    sec_per_frame = posterior.duration_sec / max(1, T)

    # Mask blank & special tokens when computing acoustic best competitor
    ignore_ids = {
        tok2id[t]
        for t in ("[PAD]", "<pad>", "[UNK]", "<unk>", "<s>", "</s>", "|", " ")
        if t in tok2id
    }
    ignore_ids.add(blank_id)
    non_blank_mask = np.ones(V, dtype=bool)
    for idx in ignore_ids:
        if 0 <= idx < V:
            non_blank_mask[idx] = False

    # Use fast alignment to pick each word's best-matching pronunciation variant
    # (e.g. weak form for 'to'/'can'/'a', cross-word flap-T for 'write a') before GOP!
    aln = align_utterance(text, word_targets, posterior.tokens, symbol_map, policy)
    chosen_phones_by_word = {wr.word_index: wr.target_arpa for wr in aln.words}

    # Build flat target token sequence (one primary token per ARPAbet phone)
    flat_entries: list[tuple[int, str, str, list[int]]] = []  # (word_idx, arpa, primary_tok, acceptable_ids)
    for w_idx, wt in enumerate(word_targets):
        if not wt.variants:
            continue
        phones = chosen_phones_by_word.get(w_idx) or wt.primary_phones
        for arpa in phones:
            acceptables = symbol_map.acceptable_for(arpa, policy)
            acc_ids = [tok2id[r[0]] for r in acceptables if len(r) == 1 and r[0] in tok2id]
            if not acc_ids:
                continue
            primary_tok = id2tok[acc_ids[0]]
            flat_entries.append((w_idx, arpa, primary_tok, acc_ids))

    token_ids = [entry[3][0] for entry in flat_entries]
    spans = _ctc_viterbi_align(log_probs, token_ids, blank_id)

    # Compute GOP per aligned phoneme
    word_phones_map: dict[int, list[PhoneGOPScore]] = {i: [] for i in range(len(word_targets))}
    for (w_idx, arpa, primary_tok, acc_ids), (t0, t1) in zip(flat_entries, spans):
        frame_lps = log_probs[t0 : t1 + 1]  # (K, V)
        # Best log-prob among acceptable realizations of this phoneme at each frame
        target_lp = np.max(frame_lps[:, acc_ids], axis=1)  # (K,)
        # Best non-blank acoustic competitor at each frame
        masked = np.where(non_blank_mask[None, :], frame_lps, -1e9)
        best_lp = np.max(masked, axis=1)
        best_ids = np.argmax(masked, axis=1)

        # CTC is peaky: use top-50% highest-posterior frames in the aligned span
        # so transition frames at boundaries don't dilute a correctly spoken phoneme.
        frame_diffs = target_lp - best_lp  # <= 0.0
        k_keep = max(1, (len(frame_diffs) + 1) // 2)
        top_diffs = np.sort(frame_diffs)[-k_keep:]
        gop_log = float(np.mean(top_diffs))
        # Map gop_log (<= 0) to 0..100 with tau=2.2
        score = int(round(max(0.0, min(100.0, 100.0 * math.exp(gop_log / 2.2)))))

        # Majority top acoustic competitor across frames
        vals, counts = np.unique(best_ids, return_counts=True)
        comp_id = int(vals[int(np.argmax(counts))])
        comp_tok = id2tok.get(comp_id, "?")

        if score >= 75:
            status = "ok"
        elif score >= 55:
            status = "warn"
        else:
            status = "err"

        word_phones_map[w_idx].append(
            PhoneGOPScore(
                arpa=arpa,
                display_ipa=symbol_map.canonical_display(arpa),
                model_token=primary_tok,
                score=score,
                gop_log=round(gop_log, 3),
                status=status,
                top_competitor=comp_tok,
                start_sec=round(t0 * sec_per_frame, 2),
                end_sec=round((t1 + 1) * sec_per_frame, 2),
            )
        )

    word_results: list[WordGOPResult] = []
    all_phone_scores: list[int] = []
    diff_parts: list[str] = []

    for w_idx, wt in enumerate(word_targets):
        p_scores = word_phones_map.get(w_idx, [])
        if not p_scores:
            word_results.append(
                WordGOPResult(
                    word=wt.word,
                    word_index=w_idx,
                    is_oov=wt.is_oov,
                    is_function_word=wt.is_function_word,
                    score=100,
                    status="ok",
                    target_ipa="OOV",
                    phones=[],
                    notes=["超纲词（已跳过打分）"],
                )
            )
            continue

        avg_w = int(round(sum(p.score for p in p_scores) / len(p_scores)))
        all_phone_scores.extend(p.score for p in p_scores)
        low_phones = [p for p in p_scores if p.score < 55]
        warn_phones = [p for p in p_scores if 55 <= p.score < 75]

        if low_phones:
            w_status = "err"
        elif warn_phones:
            w_status = "warn"
        else:
            w_status = "ok"

        notes = []
        word_diffs = []
        for p in low_phones:
            if p.top_competitor != p.model_token:
                notes.append(f"/{p.display_ipa}/ 偏像 /{p.top_competitor}/（GOP {p.score}分）")
                word_diffs.append(f"{p.display_ipa}->{p.top_competitor}({p.score}分)")
            else:
                notes.append(f"/{p.display_ipa}/ 清晰度不足（GOP {p.score}分）")
                word_diffs.append(f"{p.display_ipa}弱({p.score}分)")
        if not low_phones and warn_phones:
            for p in warn_phones[:1]:
                notes.append(f"/{p.display_ipa}/ 可更饱满（GOP {p.score}分）")

        if word_diffs:
            diff_parts.append(f"{wt.word}:{';'.join(word_diffs)}")

        word_results.append(
            WordGOPResult(
                word=wt.word,
                word_index=w_idx,
                is_oov=wt.is_oov,
                is_function_word=wt.is_function_word,
                score=avg_w,
                status=w_status,
                target_ipa=" ".join(p.display_ipa for p in p_scores),
                phones=p_scores,
                notes=notes,
            )
        )

    overall = int(round(sum(all_phone_scores) / len(all_phone_scores))) if all_phone_scores else 100
    compact = " | ".join(diff_parts) if diff_parts else f"GOP_ALL_OK({overall}分)"

    return GOPResult(
        text=text,
        overall_score=overall,
        duration_sec=round(posterior.duration_sec, 2),
        words=word_results,
        compact_diff=compact,
    )
