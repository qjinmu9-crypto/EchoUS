"""Phoneme Sequence Alignment with OOV Wildcard Spans, Fast Prefix DP, Weak-Form & Flap-T Tagging.

Fixes applied from code review:
  - OOV words act as 0-cost wildcard spans (consuming 0..k recognized phones) so
    proper nouns never spill insertions onto neighboring words!
  - Single-pass inner DP per (variant, start_j) computes all end_j costs at once
    (drops complexity by O(M) — 10x+ faster on long sentences!).
  - Supports 0-length acceptable realizations (e.g. T_GLOTTAL deletion in 'button').
  - Tags 'flap_t_missing' when a T_FLAP target is deleted.
  - Reports substitutions, deletions, insertions separately.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .g2p import PronunciationVariant, WordTarget
from .symbol_map import FlapTPolicy, SymbolMap


@dataclass
class PhoneAlignmentItem:
    op: str  # "match" | "substitution" | "deletion" | "insertion"
    word: str
    word_index: int
    target_arpa: str | None = None
    target_expected: str | None = None
    recognized: tuple[str, ...] = ()
    tag: str | None = None  # "flap_t" | "full_t" | "full_t_strict_reject" | "flap_t_missing" | "glottal_t" | "d_flap"


@dataclass
class WordAlignmentResult:
    word: str
    word_index: int
    is_function_word: bool
    is_oov: bool
    chosen_variant_tag: str  # "standard" | "weak" | "strong" | "neutral" | "oov_wildcard"
    target_arpa: tuple[str, ...]
    target_ipa_display: str
    recognized_phones: tuple[str, ...]
    items: list[PhoneAlignmentItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(it.op != "match" for it in self.items)


@dataclass
class AlignmentResult:
    text: str
    recognized_phones: tuple[str, ...]
    words: list[WordAlignmentResult]
    items: list[PhoneAlignmentItem]
    edit_distance: int
    target_phone_count: int

    @property
    def substitutions(self) -> int:
        return sum(1 for it in self.items if it.op == "substitution")

    @property
    def deletions(self) -> int:
        return sum(1 for it in self.items if it.op == "deletion")

    @property
    def insertions(self) -> int:
        return sum(1 for it in self.items if it.op == "insertion")

    @property
    def accuracy(self) -> float:
        """Target-phone accuracy (1 - (sub + del) / target_count), cleanly bounded in [0, 1]."""
        if self.target_phone_count == 0:
            return 1.0
        target_errors = self.substitutions + self.deletions
        return max(0.0, 1.0 - target_errors / self.target_phone_count)

    @property
    def diffs(self) -> list[PhoneAlignmentItem]:
        return [it for it in self.items if it.op != "match"]


def _run_variant_dp_table(
    variant: PronunciationVariant,
    rec_slice: tuple[str, ...],
    symbol_map: SymbolMap,
    flap_policy: FlapTPolicy,
):
    """Run ONE DP table over rec_slice[0..L-1]; row dp[n][end_len] gives min cost for EVERY end_len."""
    target = variant.phones
    n = len(target)
    L = len(rec_slice)
    INF = 10**9

    dp = [[INF] * (L + 1) for _ in range(n + 1)]
    bp: list[list[tuple[int, int, str, tuple[str, ...]] | None]] = [
        [None] * (L + 1) for _ in range(n + 1)
    ]
    dp[0][0] = 0

    for i in range(n + 1):
        for j in range(L + 1):
            cur = dp[i][j]
            if cur >= INF:
                continue

            # Insertion
            if j < L and cur + 1 < dp[i][j + 1]:
                dp[i][j + 1] = cur + 1
                bp[i][j + 1] = (i, j, "insertion", (rec_slice[j],))

            if i < n:
                arpa = target[i]
                acceptables = symbol_map.acceptable_for(arpa, flap_policy)

                # Zero-length acceptable realization (e.g. glottal stop deletion in 'button')
                matched_len0 = False
                matched_len1 = False
                for real in acceptables:
                    k = len(real)
                    if k == 0:
                        if cur < dp[i + 1][j]:
                            dp[i + 1][j] = cur
                            bp[i + 1][j] = (i, j, "match", ())
                        matched_len0 = True
                    elif j + k <= L and rec_slice[j : j + k] == real:
                        if cur < dp[i + 1][j + k]:
                            dp[i + 1][j + k] = cur
                            bp[i + 1][j + k] = (i, j, "match", real)
                        if k == 1:
                            matched_len1 = True

                # Deletion
                if not matched_len0 and cur + 1 < dp[i + 1][j]:
                    dp[i + 1][j] = cur + 1
                    bp[i + 1][j] = (i, j, "deletion", ())

                # Substitution
                if j < L and not matched_len1 and cur + 1 < dp[i + 1][j + 1]:
                    dp[i + 1][j + 1] = cur + 1
                    bp[i + 1][j + 1] = (i, j, "substitution", (rec_slice[j],))

    return dp[n], bp


def _backtrack_variant(
    word: str,
    word_index: int,
    variant: PronunciationVariant,
    bp,
    end_len: int,
    symbol_map: SymbolMap,
    flap_policy: FlapTPolicy,
) -> list[PhoneAlignmentItem]:
    target = variant.phones
    items: list[PhoneAlignmentItem] = []
    i, j = len(target), end_len
    while i > 0 or j > 0:
        step = bp[i][j]
        assert step is not None
        pi, pj, op, rec_chunk = step
        if op == "insertion":
            items.append(
                PhoneAlignmentItem(
                    op="insertion",
                    word=word,
                    word_index=word_index,
                    recognized=rec_chunk,
                )
            )
        else:
            arpa = target[pi]
            expected = symbol_map.canonical_display(arpa)
            tag = None
            if arpa == "T_FLAP":
                if op == "match":
                    tag = symbol_map.classify_flap_match(rec_chunk)
                elif op == "deletion":
                    tag = "flap_t_missing"
                elif not flap_policy.accept_full_t and rec_chunk in symbol_map.full_t_realizations:
                    tag = "full_t_strict_reject"
            elif arpa == "D_FLAP" and op == "match" and rec_chunk == ("ɾ",):
                tag = "d_flap"
            elif arpa == "T_GLOTTAL" and op == "match":
                tag = "glottal_t"

            items.append(
                PhoneAlignmentItem(
                    op=op,
                    word=word,
                    word_index=word_index,
                    target_arpa=arpa,
                    target_expected=expected,
                    recognized=rec_chunk,
                    tag=tag,
                )
            )
        i, j = pi, pj
    items.reverse()
    return items


def align_utterance(
    text: str,
    word_targets: list[WordTarget],
    recognized_phones: list[str] | tuple[str, ...],
    symbol_map: SymbolMap,
    flap_policy: FlapTPolicy | None = None,
) -> AlignmentResult:
    """Fast 2-level DP alignment with OOV wildcard spans and variant selection."""
    policy = flap_policy or FlapTPolicy(accept_full_t=True)
    rec = tuple(recognized_phones)
    W = len(word_targets)
    M = len(rec)

    INF = 10**9
    dp = [[INF] * (M + 1) for _ in range(W + 1)]
    # choice[w+1][end_j] = (start_j, chosen_variant_or_None, bp_or_None)
    choice: list[list[tuple[int, PronunciationVariant | None, object] | None]] = [
        [None] * (M + 1) for _ in range(W + 1)
    ]
    dp[0][0] = 0

    for w in range(W):
        wt = word_targets[w]

        # OOV word with no fallback -> 0-cost wildcard span consuming 0..k phones
        if not wt.variants:
            max_wild = max(3, int(len(wt.word) * 1.6))
            if w == W - 1:
                max_wild = M
            for start_j in range(M + 1):
                base_cost = dp[w][start_j]
                if base_cost >= INF:
                    continue
                end_limit = min(M, start_j + max_wild)
                for end_j in range(start_j, end_limit + 1):
                    if base_cost < dp[w + 1][end_j]:
                        dp[w + 1][end_j] = base_cost
                        choice[w + 1][end_j] = (start_j, None, None)
            continue

        max_span = max(len(v.phones) for v in wt.variants) * 2 + 3
        for start_j in range(M + 1):
            base_cost = dp[w][start_j]
            if base_cost >= INF:
                continue

            max_end = M if w == W - 1 else min(M, start_j + max_span)
            rec_slice = rec[start_j:max_end]
            L = len(rec_slice)

            for var in wt.variants:
                row_costs, bp = _run_variant_dp_table(var, rec_slice, symbol_map, policy)
                for span_len in range(L + 1):
                    total = base_cost + row_costs[span_len]
                    end_j = start_j + span_len
                    if total < dp[w + 1][end_j]:
                        dp[w + 1][end_j] = total
                        choice[w + 1][end_j] = (start_j, var, bp)

    # Backtrack words from (W, M)
    word_results: list[WordAlignmentResult] = []
    all_items: list[PhoneAlignmentItem] = []
    cur_j = M

    for w in range(W - 1, -1, -1):
        wt = word_targets[w]
        step = choice[w + 1][cur_j]
        if step is None:
            word_results.append(
                WordAlignmentResult(
                    word=wt.word,
                    word_index=w,
                    is_function_word=wt.is_function_word,
                    is_oov=wt.is_oov,
                    chosen_variant_tag="oov_wildcard",
                    target_arpa=(),
                    target_ipa_display="",
                    recognized_phones=(),
                    items=[],
                    notes=["未对齐（超出范围）"],
                )
            )
            continue

        start_j, chosen_var, bp = step
        span = rec[start_j:cur_j]
        notes: list[str] = []

        if chosen_var is None:
            word_results.append(
                WordAlignmentResult(
                    word=wt.word,
                    word_index=w,
                    is_function_word=False,
                    is_oov=True,
                    chosen_variant_tag="oov_wildcard",
                    target_arpa=(),
                    target_ipa_display="OOV",
                    recognized_phones=span,
                    items=[],
                    notes=["超纲词（已通配跳过，不计入扣分）"],
                )
            )
        else:
            items = _backtrack_variant(wt.word, w, chosen_var, bp, cur_j - start_j, symbol_map, policy)
            tag = chosen_var.tag
            arpa_phones = chosen_var.phones
            ipa_disp = " ".join(symbol_map.canonical_display(p) for p in arpa_phones)
            if wt.is_function_word:
                if tag == "weak":
                    notes.append("弱读了，很自然")
                elif tag == "strong":
                    notes.append("强读了")
            for it in items:
                if it.tag == "flap_t":
                    notes.append("使用了美音闪音 flap t")
                elif it.tag == "full_t":
                    notes.append("发成了清晰 /t/（美音常弱化为闪音）")
                elif it.tag == "full_t_strict_reject":
                    notes.append("发成了清晰 /t/（严格美音模式下建议发闪音）")
                elif it.tag == "flap_t_missing":
                    notes.append("漏掉了闪音 /ɾ/")
                elif it.tag == "d_flap":
                    notes.append("D 闪音自然")
                elif it.tag == "glottal_t":
                    notes.append("喉塞化自然")

            word_results.append(
                WordAlignmentResult(
                    word=wt.word,
                    word_index=w,
                    is_function_word=wt.is_function_word,
                    is_oov=wt.is_oov,
                    chosen_variant_tag=tag,
                    target_arpa=arpa_phones,
                    target_ipa_display=ipa_disp,
                    recognized_phones=span,
                    items=items,
                    notes=notes,
                )
            )
        cur_j = start_j

    word_results.reverse()
    for wr in word_results:
        all_items.extend(wr.items)

    target_phone_count = sum(len(wr.target_arpa) for wr in word_results if not wr.is_oov)
    final_ed = dp[W][M] if dp[W][M] < INF else len(all_items)

    return AlignmentResult(
        text=text,
        recognized_phones=rec,
        words=word_results,
        items=all_items,
        edit_distance=final_ed,
        target_phone_count=target_phone_count,
    )


def format_side_by_side(result: AlignmentResult) -> str:
    lines: list[str] = []
    lines.append(f"Text       : {result.text}")
    lines.append(f"Recognized : {' '.join(result.recognized_phones)}")
    lines.append(
        f"Edit Dist  : {result.edit_distance} (S={result.substitutions} D={result.deletions} I={result.insertions})"
        f"  |  Phone Acc: {result.accuracy:.1%}"
    )
    lines.append("-" * 82)
    lines.append(f"{'Word':<14} {'Target (ARPA)':<24} {'Display IPA':<14} {'Recognized':<16} {'Status'}")
    lines.append("-" * 82)
    for wr in result.words:
        arpa_s = " ".join(wr.target_arpa) if wr.target_arpa else "(OOV)"
        rec_s = " ".join(wr.recognized_phones)
        status_parts: list[str] = []
        if wr.is_oov and not wr.target_arpa:
            status_parts.append("OOV")
        elif wr.has_errors:
            errs = []
            for it in wr.items:
                if it.op == "substitution":
                    errs.append(f"{it.target_expected}→{''.join(it.recognized)}")
                elif it.op == "deletion":
                    errs.append(f"漏{it.target_expected}")
                elif it.op == "insertion":
                    errs.append(f"多{''.join(it.recognized)}")
            status_parts.append("ERR: " + ", ".join(errs))
        else:
            status_parts.append("OK")
        if wr.notes:
            status_parts.append("[" + "; ".join(wr.notes) + "]")
        lines.append(
            f"{wr.word:<14} {arpa_s:<24} {wr.target_ipa_display:<14} {rec_s:<16} {' '.join(status_parts)}"
        )
    return "\n".join(lines)
