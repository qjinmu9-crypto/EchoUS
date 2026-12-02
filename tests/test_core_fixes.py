"""Deterministic unit tests covering every code-review fix & GOP scoring."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from agent_harness.session import validate_session_id
from agent_harness.store import AppStateStore
from pronunciation.aligner import align_utterance
from pronunciation.g2p import text_to_targets
from pronunciation.gop import score_utterance_gop
from pronunciation.recognizer import PosteriorRecognition
from pronunciation.symbol_map import WAV2VEC2_TIMIT_SYMBOL_MAP, FlapTPolicy, format_teaching_ipa


def test_glottal_t_and_d_flap():
    btn = text_to_targets("button")[0]
    assert any("T_GLOTTAL" in v.phones for v in btn.variants), btn.variants
    assert not any("T_FLAP" in v.phones for v in btn.variants), btn.variants

    lad = text_to_targets("ladder")[0]
    assert any("D_FLAP" in v.phones for v in lad.variants), lad.variants
    res = align_utterance("ladder", [lad], ["l", "æ", "ɾ", "ɝ"], WAV2VEC2_TIMIT_SYMBOL_MAP)
    assert res.edit_distance == 0, res


def test_stress_distinction_and_teaching_ipa():
    cup = text_to_targets("cup")[0]
    assert format_teaching_ipa(cup.primary_phones) == "kʌp"
    # Reading cup as cop (k ɑ p) must now be caught!
    res = align_utterance("cup", [cup], ["k", "ɑ", "p"], WAV2VEC2_TIMIT_SYMBOL_MAP)
    assert res.edit_distance == 1

    meas = text_to_targets("measure")[0]
    assert format_teaching_ipa(meas.primary_phones) == "mɛʒɝ"


def test_oov_wildcard_no_spillover():
    targets = text_to_targets("Xinrun is here")
    assert targets[0].is_oov
    rec = ["ʃ", "ɪ", "n", "ɹ", "ə", "n", "ɪ", "z", "h", "i", "ɹ"]
    res = align_utterance("Xinrun is here", targets, rec, WAV2VEC2_TIMIT_SYMBOL_MAP)
    assert res.edit_distance == 0, f"Expected 0, got {res.edit_distance}"
    assert res.words[2].word == "here" and not res.words[2].has_errors


def test_phrase_boundary_blocks_cross_word_flap_and_final_weak():
    targets = text_to_targets("Get it. And go")
    it_wt = targets[1]
    assert it_wt.phrase_boundary_after is True
    assert not any("T_FLAP" in v.phones for v in it_wt.variants)

    look_at = text_to_targets("looking at")
    at_wt = look_at[1]
    assert all(v.tag != "weak" for v in at_wt.variants), at_wt.variants


def test_session_id_path_traversal_blocked():
    for bad in ("../../etc/passwd", "sess/1", "a b", ""):
        try:
            validate_session_id(bad)
            raise AssertionError(f"Should have rejected {bad!r}")
        except ValueError:
            pass
    assert validate_session_id("sess_a1b2c3d4") == "sess_a1b2c3d4"


def test_store_uuid_no_collision():
    with tempfile.TemporaryDirectory() as td:
        store = AppStateStore(Path(td))
        r1 = store.add_or_update_mistake("p1", "t1")
        r2 = store.add_or_update_mistake("p2", "t2")
        store.mark_mastered(r1["mistake"]["id"])
        r3 = store.add_or_update_mistake("p3", "t3")
        assert r3["mistake"]["id"] != r2["mistake"]["id"]


def test_gop_forced_alignment_and_scoring():
    vocab = {"[PAD]": 0, "θ": 1, "s": 2, "ɪ": 3, "ŋ": 4, "k": 5}
    id2tok = {v: k for k, v in vocab.items()}
    # Simulate 20 frames where user read "sink" (s ɪ ŋ k) against target "think" (θ ɪ ŋ k)
    T, V = 20, len(vocab)
    lp = np.full((T, V), -6.0, dtype=np.float32)
    lp[0:5, vocab["s"]] = -0.05   # user spoke 's' instead of 'θ'!
    lp[5:10, vocab["ɪ"]] = -0.05
    lp[10:15, vocab["ŋ"]] = -0.05
    lp[15:20, vocab["k"]] = -0.05
    post = PosteriorRecognition(
        tokens=["s", "ɪ", "ŋ", "k"],
        log_probs=lp,
        duration_sec=0.4,
        id_to_token=id2tok,
        token_to_id=vocab,
        pad_id=0,
    )
    targets = text_to_targets("think")
    gop = score_utterance_gop("think", targets, post, WAV2VEC2_TIMIT_SYMBOL_MAP, FlapTPolicy())
    phones = gop.words[0].phones
    assert phones[0].display_ipa == "θ"
    assert phones[0].score < 30 and phones[0].top_competitor == "s"
    assert phones[1].score >= 95 and phones[2].score >= 95 and phones[3].score >= 95


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS  {name}")
    print("\nALL 7 TEST SUITES PASSED!")
