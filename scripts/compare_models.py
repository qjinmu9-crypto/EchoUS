"""Side-by-side benchmark: Allosaurus eng2102 (8 kHz, 43 MB) vs
Wav2Vec2 XLS-R 300M TIMIT Phoneme (16 kHz, ~300M params).

Uses the exact same test audio:
  - 29 American English diagnostic words
  - 7 intentional mispronunciation / UK accent contrast pairs
  - 3 full sentences with weak forms & flap-T
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / ".hf-cache"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pronunciation.aligner import align_utterance
from pronunciation.g2p import text_to_targets
from pronunciation.llm_prompt import build_compact_diff
from pronunciation.recognizer import AllosaurusEng2102Recognizer, Wav2Vec2PhonemeRecognizer
from pronunciation.symbol_map import (
    ENG2102_SYMBOL_MAP,
    WAV2VEC2_TIMIT_SYMBOL_MAP,
    FlapTPolicy,
    SymbolMap,
)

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


def eval_model(recognizer, sym_map: SymbolMap):
    policy = FlapTPolicy(accept_full_t=True)
    word_rows = []
    word_ok = 0
    flap_detected_words = 0
    flap_total_words = 0
    t0 = time.perf_counter()

    for w in DIAGNOSTIC_WORDS:
        safe = w.replace("'", "_")
        audio_path = AUDIO_DIR / "words" / f"{safe}.mp3"
        targets = text_to_targets(w)
        rec = recognizer.recognize(audio_path)
        res = align_utterance(w, targets, rec, sym_map, policy)
        wr = res.words[0]
        if not wr.has_errors:
            word_ok += 1
        if "T_FLAP" in wr.target_arpa:
            flap_total_words += 1
            if any(it.tag == "flap_t" for it in wr.items):
                flap_detected_words += 1
        word_rows.append((w, wr.target_ipa_display, " ".join(rec), not wr.has_errors, wr.notes))

    err_rows = []
    err_caught = 0
    for idx, (target_w, spoken, voice, desc) in enumerate(MISPRONUNCIATION_TESTS):
        audio_path = AUDIO_DIR / "errors" / f"err_{idx}_{spoken}_{voice}.mp3"
        targets = text_to_targets(target_w)
        rec = recognizer.recognize(audio_path)
        res = align_utterance(target_w, targets, rec, sym_map, policy)
        caught = res.edit_distance > 0
        if caught:
            err_caught += 1
        err_rows.append((desc, res.words[0].target_ipa_display, " ".join(rec), caught, build_compact_diff(res)))

    sent_rows = []
    for idx, sent in enumerate(SENTENCE_TESTS):
        audio_path = AUDIO_DIR / "sentences" / f"sent_{idx}.mp3"
        targets = text_to_targets(sent)
        rec = recognizer.recognize(audio_path)
        res = align_utterance(sent, targets, rec, sym_map, policy)
        sent_rows.append((sent, res.accuracy, res.edit_distance, " ".join(rec), build_compact_diff(res)))

    elapsed = time.perf_counter() - t0
    return {
        "name": sym_map.model_name,
        "word_ok": word_ok,
        "word_total": len(DIAGNOSTIC_WORDS),
        "flap_detected": flap_detected_words,
        "flap_total": flap_total_words,
        "err_caught": err_caught,
        "err_total": len(MISPRONUNCIATION_TESTS),
        "word_rows": word_rows,
        "err_rows": err_rows,
        "sent_rows": sent_rows,
        "elapsed_s": elapsed,
    }


def main() -> None:
    print("Loading eng2102...")
    r_eng = AllosaurusEng2102Recognizer(PROJECT_ROOT / "models" / "eng2102")
    print("Loading vitouphy/wav2vec2-xls-r-300m-timit-phoneme (downloading once to E:/.hf-cache)...")
    r_w2v = Wav2Vec2PhonemeRecognizer("vitouphy/wav2vec2-xls-r-300m-timit-phoneme")

    print("Evaluating eng2102...")
    m1 = eval_model(r_eng, ENG2102_SYMBOL_MAP)
    print("Evaluating wav2vec2-xls-r-300m-timit...")
    m2 = eval_model(r_w2v, WAV2VEC2_TIMIT_SYMBOL_MAP)

    print("\n" + "=" * 96)
    print("SUMMARY: eng2102 (43 MB, 8 kHz)  vs  wav2vec2-xls-r-300m-timit (300M, 16 kHz)")
    print("=" * 96)
    print(f"{'Metric':<34} {'eng2102':<26} {'wav2vec2-xls-r-timit'}")
    print("-" * 96)
    print(f"{'29 Isolated Words Exact Pass':<34} {m1['word_ok']}/{m1['word_total']} ({m1['word_ok']/m1['word_total']:.1%})"
          f"{'':<12} {m2['word_ok']}/{m2['word_total']} ({m2['word_ok']/m2['word_total']:.1%})")
    print(f"{'Flap-T Detected (7 words)':<34} {m1['flap_detected']}/{m1['flap_total']}"
          f"{'':<23} {m2['flap_detected']}/{m2['flap_total']}")
    print(f"{'Mispronunciations Caught (7)':<34} {m1['err_caught']}/{m1['err_total']}"
          f"{'':<23} {m2['err_caught']}/{m2['err_total']}")
    avg1 = sum(r[1] for r in m1["sent_rows"]) / len(m1["sent_rows"])
    avg2 = sum(r[1] for r in m2["sent_rows"]) / len(m2["sent_rows"])
    print(f"{'3 Sentences Avg Phone Acc':<34} {avg1:.1%}{'':<21} {avg2:.1%}")
    print(f"{'Total CPU Inference Time (39 files)':<34} {m1['elapsed_s']:.1f}s{'':<22} {m2['elapsed_s']:.1f}s")

    print("\n" + "=" * 96)
    print("DETAIL 1: 29 DIAGNOSTIC WORDS (eng2102 vs wav2vec2-xls-r-timit)")
    print("=" * 96)
    print(f"{'Word':<9} {'eng2102 Rec':<16} {'eng':<5} {'w2v-timit Rec':<16} {'w2v':<5} {'w2v Notes'}")
    print("-" * 96)
    for r1, r2 in zip(m1["word_rows"], m2["word_rows"]):
        w = r1[0]
        ok1 = "OK" if r1[3] else "ERR"
        ok2 = "OK" if r2[3] else "ERR"
        notes2 = "; ".join(r2[4])
        print(f"{w:<9} {r1[2]:<16} {ok1:<5} {r2[2]:<16} {ok2:<5} {notes2}")

    print("\n" + "=" * 96)
    print("DETAIL 2: ERROR DETECTION SENSITIVITY")
    print("=" * 96)
    for r1, r2 in zip(m1["err_rows"], m2["err_rows"]):
        c1 = "CAUGHT" if r1[3] else "MISSED"
        c2 = "CAUGHT" if r2[3] else "MISSED"
        print(f"{r1[0]:<36} | eng2102: [{c1}] {r1[2]:<10} | w2v: [{c2}] {r2[2]:<10} ({r2[4]})")

    print("\n" + "=" * 96)
    print("DETAIL 3: FULL SENTENCES")
    print("=" * 96)
    for r1, r2 in zip(m1["sent_rows"], m2["sent_rows"]):
        print(f"Sent   : {r1[0]}")
        print(f"  eng  : {r1[1]:.1%} (ED={r1[2]}) | {r1[3]}")
        print(f"         diff: {r1[4]}")
        print(f"  w2v  : {r2[1]:.1%} (ED={r2[2]}) | {r2[3]}")
        print(f"         diff: {r2[4]}\n")


if __name__ == "__main__":
    main()
