"""CLI demo: run full local phoneme recognition + alignment + compact LLM diff."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / ".hf-cache"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pronunciation.aligner import align_utterance, format_side_by_side
from pronunciation.g2p import text_to_targets
from pronunciation.llm_prompt import build_compact_diff, build_llm_prompt
from pronunciation.recognizer import AllosaurusEng2102Recognizer, Wav2Vec2PhonemeRecognizer
from pronunciation.symbol_map import (
    ENG2102_SYMBOL_MAP,
    WAV2VEC2_TIMIT_SYMBOL_MAP,
    FlapTPolicy,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="American English Pronunciation Coach Prototype")
    parser.add_argument("--text", required=True, help="Target text (final revised version)")
    parser.add_argument("--audio", required=True, help="Path to user's audio file (wav/mp3/m4a)")
    parser.add_argument(
        "--model",
        choices=["w2v", "eng2102"],
        default="w2v",
        help="Phoneme recognizer backend: 'w2v' (wav2vec2-xls-r-300m-timit) or 'eng2102'",
    )
    parser.add_argument(
        "--model-dir",
        default=str(PROJECT_ROOT / "models" / "eng2102"),
        help="Path to unpacked eng2102 model directory (when --model eng2102)",
    )
    parser.add_argument(
        "--strict-flap",
        action="store_true",
        help="Require flap t (ɾ/d) for intervocalic T; reject full /t/",
    )
    parser.add_argument(
        "--show-prompt",
        action="store_true",
        help="Also print the full cloud LLM prompt",
    )
    args = parser.parse_args()

    targets = text_to_targets(args.text)
    if args.model == "w2v":
        recognizer = Wav2Vec2PhonemeRecognizer("vitouphy/wav2vec2-xls-r-300m-timit-phoneme")
        symbol_map = WAV2VEC2_TIMIT_SYMBOL_MAP
    else:
        recognizer = AllosaurusEng2102Recognizer(args.model_dir)
        symbol_map = ENG2102_SYMBOL_MAP

    recognized = recognizer.recognize(args.audio)

    policy = FlapTPolicy(accept_full_t=not args.strict_flap)
    result = align_utterance(
        text=args.text,
        word_targets=targets,
        recognized_phones=recognized,
        symbol_map=symbol_map,
        flap_policy=policy,
    )

    print(format_side_by_side(result))
    print("\nCompact Diff (sent to cloud LLM):")
    compact = build_compact_diff(result)
    print(f"  {compact}  ({len(compact)} chars)")

    if args.show_prompt:
        print("\n--- Cloud LLM Prompt ---")
        print(build_llm_prompt(result))


if __name__ == "__main__":
    main()
