"""End-to-end diagnostic test suite for the eng2102 prototype.

1. Generates real American English audio (en-US-AndrewNeural) for 28 diagnostic
   words + 3 full sentences with weak forms & flap-T.
2. Generates intentional mispronunciation & non-rhotic (en-GB) contrast pairs
   to test whether eng2102 can actually catch common learner errors (θ/s, θ/f,
   æ/ɛ, i/ɪ, ð/d, dropped r, clear t vs flap t).
3. Prints side-by-side Target vs Recognized tables for tuning the symbol map.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import edge_tts

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pronunciation.aligner import align_utterance, format_side_by_side
from pronunciation.g2p import text_to_targets
from pronunciation.llm_prompt import build_compact_diff
from pronunciation.recognizer import AllosaurusEng2102Recognizer
from pronunciation.symbol_map import ENG2102_SYMBOL_MAP, FlapTPolicy

AUDIO_DIR = PROJECT_ROOT / "data" / "test_audio"

DIAGNOSTIC_WORDS = [
    "car", "bird", "world", "girl",
    "water", "better", "little", "bottle", "city", "party", "matter",
    "can't", "cat", "bad", "bed",
    "think", "sink", "three", "free", "this", "that",
    "father", "thought",
    "ship", "sheep",
    "measure", "church", "judge", "ring",
]

# (target_word, spoken_text, voice, description)
MISPRONUNCIATION_TESTS = [
    ("think", "sink", "en-US-AndrewNeural", "θ -> s (think read as sink)"),
    ("three", "free", "en-US-AndrewNeural", "θ -> f (three read as free)"),
    ("bad", "bed", "en-US-AndrewNeural", "æ -> ɛ (bad read as bed)"),
    ("sheep", "ship", "en-US-AndrewNeural", "i -> ɪ (sheep read as ship)"),
    ("this", "diss", "en-US-AndrewNeural", "ð -> d (this read as diss)"),
    ("car", "car", "en-GB-SoniaNeural", "Non-rhotic UK 'car' (missing r)"),
    ("water", "water", "en-GB-SoniaNeural", "UK 'water' (full /t/ + missing r)"),
]

SENTENCE_TESTS = [
    "I want to go to the store for a cup of coffee",
    "She was able to get some water at the party",
    "Can you write a better letter to him",
]


async def synthesize(text: str, out_path: Path, voice: str = "en-US-AndrewNeural") -> None:
    if out_path.exists() and out_path.stat().st_size > 0:
        return
    out_path.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out_path))


async def prepare_all_audio() -> None:
    tasks = []
    for w in DIAGNOSTIC_WORDS:
        safe = w.replace("'", "_")
        tasks.append(synthesize(w, AUDIO_DIR / "words" / f"{safe}.mp3", "en-US-AndrewNeural"))
    for idx, (_, spoken, voice, _) in enumerate(MISPRONUNCIATION_TESTS):
        tasks.append(synthesize(spoken, AUDIO_DIR / "errors" / f"err_{idx}_{spoken}_{voice}.mp3", voice))
    for idx, sent in enumerate(SENTENCE_TESTS):
        tasks.append(synthesize(sent, AUDIO_DIR / "sentences" / f"sent_{idx}.mp3", "en-US-AndrewNeural"))
    await asyncio.gather(*tasks)


def main() -> None:
    print("Preparing American English test audio via edge-tts...")
    asyncio.run(prepare_all_audio())

    print("Loading local Allosaurus eng2102 model...")
    recognizer = AllosaurusEng2102Recognizer(PROJECT_ROOT / "models" / "eng2102")

    # 1. 29 Diagnostic Words
    print("\n" + "=" * 86)
    print("PART 1: 29 AMERICAN ENGLISH DIAGNOSTIC WORDS (Target vs eng2102 Recognized)")
    print("=" * 86)
    print(f"{'Word':<10} {'Target (ARPA)':<20} {'Target (IPA)':<14} {'Recognized':<16} {'Status'}")
    print("-" * 86)

    ok_count = 0
    for w in DIAGNOSTIC_WORDS:
        safe = w.replace("'", "_")
        audio_path = AUDIO_DIR / "words" / f"{safe}.mp3"
        targets = text_to_targets(w)
        rec = recognizer.recognize(audio_path)
        res = align_utterance(w, targets, rec, ENG2102_SYMBOL_MAP, FlapTPolicy(accept_full_t=True))
        wr = res.words[0]
        if not wr.has_errors:
            ok_count += 1
            status = "OK"
        else:
            errs = []
            for it in wr.items:
                if it.op == "substitution":
                    errs.append(f"{it.target_expected}->{''.join(it.recognized)}")
                elif it.op == "deletion":
                    errs.append(f"漏{it.target_expected}")
                elif it.op == "insertion":
                    errs.append(f"多{''.join(it.recognized)}")
            status = "ERR: " + ", ".join(errs)
        if wr.notes:
            status += " [" + "; ".join(wr.notes) + "]"
        print(
            f"{w:<10} {' '.join(wr.target_arpa):<20} {wr.target_ipa_display:<14} "
            f"{' '.join(rec):<16} {status}"
        )
    print("-" * 86)
    print(f"Word exact-pass rate: {ok_count}/{len(DIAGNOSTIC_WORDS)} ({ok_count/len(DIAGNOSTIC_WORDS):.1%})")

    # 2. Intentional Mispronunciation / Accent Error Detection
    print("\n" + "=" * 86)
    print("PART 2: ERROR DETECTION SENSITIVITY (Intentional Mispronunciations)")
    print("=" * 86)
    for idx, (target_w, spoken, voice, desc) in enumerate(MISPRONUNCIATION_TESTS):
        audio_path = AUDIO_DIR / "errors" / f"err_{idx}_{spoken}_{voice}.mp3"
        targets = text_to_targets(target_w)
        rec = recognizer.recognize(audio_path)
        res = align_utterance(target_w, targets, rec, ENG2102_SYMBOL_MAP, FlapTPolicy(accept_full_t=True))
        compact = build_compact_diff(res)
        caught = "CAUGHT" if res.edit_distance > 0 else "MISSED"
        print(
            f"[{caught:<6}] {desc:<36} | Target: {res.words[0].target_ipa_display:<10} "
            f"| Rec: {' '.join(rec):<12} | Diff: {compact}"
        )

    # 3. Full Sentences (Weak Forms + Flap T)
    print("\n" + "=" * 86)
    print("PART 3: FULL SENTENCES (Weak Forms + Flap T + Compact LLM Diff)")
    print("=" * 86)
    for idx, sent in enumerate(SENTENCE_TESTS):
        audio_path = AUDIO_DIR / "sentences" / f"sent_{idx}.mp3"
        targets = text_to_targets(sent)
        rec = recognizer.recognize(audio_path)
        res = align_utterance(sent, targets, rec, ENG2102_SYMBOL_MAP, FlapTPolicy(accept_full_t=True))
        print(format_side_by_side(res))
        compact = build_compact_diff(res)
        print(f"Compact Diff ({len(compact)} chars): {compact}\n")


if __name__ == "__main__":
    main()
