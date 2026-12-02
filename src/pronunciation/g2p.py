"""Text -> Target American English Phonemes (CMUdict + Weak Forms + Flap/Glottal-T + D-Flap).

Fixes applied from code review:
  - Preserves AH1/AH2 -> 'AH' (stressed /ʌ/) vs AH0 -> 'AX' (unstressed schwa /ə/)
  - Excludes word-final T + AH0 N (button, written, certain) from T_FLAP -> 'T_GLOTTAL'
  - Adds D_FLAP for intervocalic D before unstressed vowel (ladder, body, middle)
  - Respects punctuation phrase boundaries (no cross-word flap-T across . , ; ? !)
  - Phrase-final function words prefer strong form (e.g. "looking at", "I can.")
  - Overlapping strong/weak forms tagged 'neutral' instead of falsely praised as weak
  - Cross-word flap-T appends an optional variant rather than overwriting full /t/
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

import cmudict

from .weak_forms import get_function_word_forms

VOWEL_BASES = {
    "AA", "AE", "AH", "AO", "AW", "AX", "AY",
    "EH", "ER", "EY", "IH", "IY",
    "OW", "OY", "UH", "UW",
}

_CMU_DICT: dict[str, list[list[str]]] | None = None


def _get_cmudict() -> dict[str, list[list[str]]]:
    global _CMU_DICT
    if _CMU_DICT is None:
        _CMU_DICT = cmudict.dict()
    return _CMU_DICT


def strip_stress(phone: str) -> str:
    return re.sub(r"[012]$", "", phone)


def get_stress(phone: str) -> str | None:
    if phone and phone[-1] in "012":
        return phone[-1]
    return None


def is_vowel(phone: str) -> bool:
    return strip_stress(phone) in VOWEL_BASES


def normalize_phone_with_stress(raw: str) -> str:
    """Split unstressed AH0 -> AX (schwa /ə/) while keeping stressed AH1/AH2 -> AH (/ʌ/)."""
    if raw == "AH0":
        return "AX"
    return strip_stress(raw)


def annotate_allophones(raw_phones: list[str]) -> list[str]:
    """Detect American English word-internal allophones before discarding stress digits.

    1. T_GLOTTAL: T preceded by vowel/R and followed by word-final AH0 + N
       (e.g., button, written, certain, mountain -> [ʔn̩], NOT flap-T!).
    2. T_FLAP: T preceded by vowel/R and followed by an unstressed vowel (0 stress)
       (e.g., water, better, city, party, little, bottle, matter, literally).
    3. D_FLAP: D preceded by vowel/R and followed by an unstressed vowel (0 stress)
       (e.g., ladder, body, middle, wedding, ready).
    """
    result: list[str] = []
    n = len(raw_phones)
    for i, raw in enumerate(raw_phones):
        base = strip_stress(raw)
        if base in ("T", "D") and 0 < i < n - 1:
            prev_base = strip_stress(raw_phones[i - 1])
            next_raw = raw_phones[i + 1]
            prev_ok = (prev_base in VOWEL_BASES) or (prev_base == "R")
            next_unstressed_vowel = is_vowel(next_raw) and (get_stress(next_raw) == "0")

            if base == "T" and prev_ok and next_unstressed_vowel:
                # Exclude word-final T + AH0 + N (button, written, certain)
                if (
                    next_raw == "AH0"
                    and i + 2 == n - 1
                    and strip_stress(raw_phones[i + 2]) == "N"
                ):
                    result.append("T_GLOTTAL")
                    continue
                result.append("T_FLAP")
                continue

            if base == "D" and prev_ok and next_unstressed_vowel:
                result.append("D_FLAP")
                continue

        result.append(normalize_phone_with_stress(raw))
    return result


def _expand_syllabic_consonants(raw_phones: list[str], annotated: list[str]) -> list[tuple[str, ...]]:
    """Generate natural American syllabic-L/N variants (e.g. little -> L IH T_FLAP L, button -> B AH T_GLOTTAL N)."""
    out = [tuple(annotated)]
    n = len(raw_phones)
    if (
        n >= 3
        and raw_phones[-2] == "AH0"
        and strip_stress(raw_phones[-1]) in ("L", "N")
        and not is_vowel(raw_phones[-3])
    ):
        collapsed = tuple(annotated[:-2] + [annotated[-1]])
        if collapsed not in out:
            out.append(collapsed)
    return out


@dataclass(frozen=True)
class PronunciationVariant:
    phones: tuple[str, ...]
    tag: str = "standard"  # "standard" | "strong" | "weak" | "neutral" | "oov_fallback"


@dataclass
class WordTarget:
    word: str
    normalized: str
    variants: list[PronunciationVariant] = field(default_factory=list)
    is_oov: bool = False
    is_function_word: bool = False
    phrase_boundary_after: bool = False
    phrase_initial: bool = False

    @property
    def primary_phones(self) -> tuple[str, ...]:
        """Prefer strong/standard variant for teaching IPA display."""
        for v in self.variants:
            if v.tag in ("standard", "strong", "neutral"):
                return v.phones
        return self.variants[0].phones if self.variants else ()


_TOKEN_RE = re.compile(r"([A-Za-z]+(?:['’][A-Za-z]+)*)|([.,;?!]+)")


def tokenize_with_boundaries(text: str) -> list[tuple[str, bool, bool]]:
    """Return list of (word, phrase_initial, phrase_boundary_after)."""
    normalized = text.replace("’", "'").replace("‘", "'")
    items: list[tuple[str, bool, bool]] = []
    next_is_initial = True

    for m in _TOKEN_RE.finditer(normalized):
        word, punct = m.group(1), m.group(2)
        if word:
            items.append((word, next_is_initial, False))
            next_is_initial = False
        elif punct and items:
            w, init, _ = items[-1]
            items[-1] = (w, init, True)
            next_is_initial = True

    if items:
        w, init, _ = items[-1]
        items[-1] = (w, init, True)
    return items


def tokenize(text: str) -> list[str]:
    return [w for w, _, _ in tokenize_with_boundaries(text)]


def annotate_cross_word_flap_t(targets: list[WordTarget]) -> None:
    """Append connected-speech cross-word flap-T variants without crossing phrase boundaries."""
    for idx, wt in enumerate(targets):
        if not wt.variants:
            continue

        # Never cross punctuation / sentence boundary
        if not wt.phrase_boundary_after and idx + 1 < len(targets) and targets[idx + 1].variants:
            next_wt = targets[idx + 1]
            next_starts_vowel = any(
                v.phones and (v.phones[0] in VOWEL_BASES)
                for v in next_wt.variants
            )
            if next_starts_vowel:
                existing = {v.phones for v in wt.variants}
                extras: list[PronunciationVariant] = []
                for v in wt.variants:
                    if (
                        len(v.phones) >= 2
                        and v.phones[-1] == "T"
                        and (v.phones[-2] in VOWEL_BASES or v.phones[-2] == "R")
                    ):
                        cand = v.phones[:-1] + ("T_FLAP",)
                        if cand not in existing:
                            extras.append(PronunciationVariant(cand, tag=v.tag))
                            existing.add(cand)
                wt.variants.extend(extras)

        # Word-initial T in weak 'to' after vowel/R (only when previous word has no boundary)
        if (
            wt.normalized == "to"
            and idx > 0
            and not targets[idx - 1].phrase_boundary_after
            and targets[idx - 1].variants
        ):
            prev_ends_vocalic = any(
                v.phones and (v.phones[-1] in VOWEL_BASES or v.phones[-1] == "R")
                for v in targets[idx - 1].variants
            )
            if prev_ends_vocalic:
                existing = {v.phones for v in wt.variants}
                extras = []
                for v in wt.variants:
                    if v.tag == "weak" and v.phones and v.phones[0] == "T":
                        cand = ("T_FLAP",) + v.phones[1:]
                        if cand not in existing:
                            extras.append(PronunciationVariant(cand, tag=v.tag))
                            existing.add(cand)
                wt.variants.extend(extras)


def text_to_targets(
    text: str,
    oov_fallback: Callable[[str], list[str] | None] | None = None,
) -> list[WordTarget]:
    """Convert English text into structured WordTarget entries."""
    cmu = _get_cmudict()
    token_items = tokenize_with_boundaries(text)
    targets: list[WordTarget] = []

    for tok, is_initial, boundary_after in token_items:
        key = tok.lower()

        # 1. Fixed function-word table with phrase-boundary & overlap awareness
        fw = get_function_word_forms(key)
        if fw is not None:
            variants: list[PronunciationVariant] = []
            seen: set[tuple[str, ...]] = set()
            strong_set = set(fw.strong)
            weak_set = set(fw.weak)
            if not is_initial:
                weak_set |= set(fw.h_drop_weak)

            # Phrase-final function words (e.g. "looking at", "I can.") should use strong form
            if boundary_after:
                for seq in fw.strong:
                    if seq not in seen:
                        tag = "neutral" if seq in weak_set else "strong"
                        variants.append(PronunciationVariant(seq, tag=tag))
                        seen.add(seq)
            else:
                # Overlapping forms get 'neutral' so we don't falsely praise as weak
                for seq in fw.strong:
                    if seq not in seen:
                        tag = "neutral" if seq in weak_set else "strong"
                        variants.append(PronunciationVariant(seq, tag=tag))
                        seen.add(seq)
                for seq in list(fw.weak) + ([] if is_initial else list(fw.h_drop_weak)):
                    if seq not in seen:
                        variants.append(PronunciationVariant(seq, tag="weak"))
                        seen.add(seq)

            targets.append(
                WordTarget(
                    word=tok,
                    normalized=key,
                    variants=variants,
                    is_oov=False,
                    is_function_word=True,
                    phrase_boundary_after=boundary_after,
                    phrase_initial=is_initial,
                )
            )
            continue

        # 2. Local CMUdict lookup
        entries = cmu.get(key)
        if entries:
            variants = []
            seen = set()
            for raw_pron in entries:
                annotated = annotate_allophones(raw_pron)
                for phones in _expand_syllabic_consonants(raw_pron, annotated):
                    if phones not in seen:
                        variants.append(PronunciationVariant(phones, tag="standard"))
                        seen.add(phones)
            targets.append(
                WordTarget(
                    word=tok,
                    normalized=key,
                    variants=variants,
                    is_oov=False,
                    is_function_word=False,
                    phrase_boundary_after=boundary_after,
                    phrase_initial=is_initial,
                )
            )
            continue

        # 3. OOV fallback (or wildcard in aligner)
        fallback_phones = oov_fallback(key) if oov_fallback else None
        if fallback_phones:
            cleaned = tuple(normalize_phone_with_stress(p.upper()) for p in fallback_phones)
            targets.append(
                WordTarget(
                    word=tok,
                    normalized=key,
                    variants=[PronunciationVariant(cleaned, tag="oov_fallback")],
                    is_oov=True,
                    is_function_word=False,
                    phrase_boundary_after=boundary_after,
                    phrase_initial=is_initial,
                )
            )
        else:
            targets.append(
                WordTarget(
                    word=tok,
                    normalized=key,
                    variants=[],
                    is_oov=True,
                    is_function_word=False,
                    phrase_boundary_after=boundary_after,
                    phrase_initial=is_initial,
                )
            )

    annotate_cross_word_flap_t(targets)
    return targets
