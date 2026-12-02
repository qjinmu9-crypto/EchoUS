"""Quantization accuracy benchmark for vitouphy/wav2vec2-xls-r-300m-timit-phoneme.

Simulates Apple Core ML's exact weight-only quantization schemes in PyTorch:
  - FP32 (baseline, ~1.20 GB)
  - FP16 (Core ML compute_precision=FLOAT16, ~600 MB)
  - INT8 (W8A16 per-channel symmetric linear quantization, ~300 MB)
  - INT4 (W4A16 per-block=32 symmetric linear quantization, ~160 MB)

Measures exact phoneme accuracy, flap-T detection, mispronunciation sensitivity,
and token-level agreement vs FP32 across all 39 test audio files.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

import soundfile as sf
import torch
import torch.nn as nn

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / ".hf-cache"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from huggingface_hub import hf_hub_download
from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC

from pronunciation.aligner import align_utterance
from pronunciation.g2p import text_to_targets
from pronunciation.recognizer import _ensure_mono_pcm_wav
from pronunciation.symbol_map import WAV2VEC2_TIMIT_SYMBOL_MAP, FlapTPolicy

MODEL_ID = "vitouphy/wav2vec2-xls-r-300m-timit-phoneme"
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
    ("think", "sink", "en-US-AndrewNeural", "θ -> s"),
    ("three", "free", "en-US-AndrewNeural", "θ -> f"),
    ("bad", "bed", "en-US-AndrewNeural", "æ -> ɛ"),
    ("sheep", "ship", "en-US-AndrewNeural", "i -> ɪ"),
    ("this", "diss", "en-US-AndrewNeural", "ð -> d"),
    ("car", "car", "en-GB-SoniaNeural", "UK car (no r)"),
    ("water", "water", "en-GB-SoniaNeural", "UK water"),
]

SENTENCE_TESTS = [
    "I want to go to the store for a cup of coffee",
    "She was able to get some water at the party",
    "Can you write a better letter to him",
]


def fake_quantize_fp16(model: nn.Module) -> float:
    """Round all weights to IEEE float16 (cast back to float32 for CPU matmul)."""
    total_bytes = 0
    with torch.no_grad():
        for p in model.parameters():
            p.copy_(p.to(torch.float16).to(torch.float32))
            total_bytes += p.numel() * 2
    return total_bytes / (1024**2)


def fake_quantize_linear_weights(
    model: nn.Module, bits: int = 8, block_size: int | None = None
) -> float:
    """Simulate Core ML linear_quantize_weights (W8A16 per-channel or W4A16 per-block).

    Only quantizes Linear/Conv weights with >= 4096 elements (same threshold as Core ML
    weight_threshold=2048); norms/biases/embeddings remain FP16.
    """
    qmax = (1 << (bits - 1)) - 1  # 127 for int8, 7 for int4
    total_bytes = 0.0

    with torch.no_grad():
        for name, p in model.named_parameters():
            if p.ndim >= 2 and p.numel() >= 4096 and "weight" in name:
                w = p.data
                orig_shape = w.shape
                w2d = w.reshape(orig_shape[0], -1)

                if block_size is None:
                    # Per-channel symmetric quantization (Core ML default for INT8)
                    scale = w2d.abs().amax(dim=1, keepdim=True).clamp(min=1e-8) / qmax
                    q = torch.round(w2d / scale).clamp(-qmax, qmax)
                    w_deq = (q * scale).reshape(orig_shape)
                    total_bytes += p.numel() * (bits / 8.0) + orig_shape[0] * 2
                else:
                    # Per-block symmetric quantization (Core ML default for INT4)
                    cols = w2d.shape[1]
                    pad = (block_size - cols % block_size) % block_size
                    if pad > 0:
                        w_pad = torch.nn.functional.pad(w2d, (0, pad))
                    else:
                        w_pad = w2d
                    blocks = w_pad.reshape(orig_shape[0], -1, block_size)
                    scale = blocks.abs().amax(dim=2, keepdim=True).clamp(min=1e-8) / qmax
                    q = torch.round(blocks / scale).clamp(-qmax, qmax)
                    w_deq = (q * scale).reshape(orig_shape[0], -1)[:, :cols].reshape(orig_shape)
                    num_scales = orig_shape[0] * ((cols + block_size - 1) // block_size)
                    total_bytes += p.numel() * (bits / 8.0) + num_scales * 2

                # Core ML runs dequantized activations in FP16
                p.copy_(w_deq.to(torch.float16).to(torch.float32))
            else:
                p.copy_(p.to(torch.float16).to(torch.float32))
                total_bytes += p.numel() * 2

    return total_bytes / (1024**2)


def preload_waveforms() -> dict[str, tuple]:
    """Decode all 39 audio files once to 16kHz float32 waveforms."""
    cache: dict[str, tuple] = {}
    paths: list[Path] = []
    for w in DIAGNOSTIC_WORDS:
        paths.append(AUDIO_DIR / "words" / f"{w.replace(chr(39), '_')}.mp3")
    for idx, (_, spoken, voice, _) in enumerate(MISPRONUNCIATION_TESTS):
        paths.append(AUDIO_DIR / "errors" / f"err_{idx}_{spoken}_{voice}.mp3")
    for idx in range(len(SENTENCE_TESTS)):
        paths.append(AUDIO_DIR / "sentences" / f"sent_{idx}.mp3")

    for p in paths:
        wav_path, is_temp = _ensure_mono_pcm_wav(p, sample_rate=16000)
        try:
            wf, sr = sf.read(str(wav_path), dtype="float32")
            cache[str(p)] = (wf, sr)
        finally:
            if is_temp and wav_path.exists():
                wav_path.unlink(missing_ok=True)
    return cache


def decode_tokens(model, fe, wf, sr, id_to_tok, pad_id, ignore_tokens) -> list[str]:
    inputs = fe(wf, sampling_rate=sr, return_tensors="pt", padding=True)
    with torch.no_grad():
        logits = model(inputs.input_values).logits
    pred_ids = torch.argmax(logits, dim=-1)[0].tolist()
    tokens: list[str] = []
    prev = None
    for idx in pred_ids:
        if idx == prev:
            continue
        prev = idx
        if idx == pad_id:
            continue
        tok = id_to_tok.get(idx, "")
        if tok not in ignore_tokens:
            tokens.append(tok)
    return tokens


def evaluate_variant(label: str, model, fe, wf_cache, id_to_tok, pad_id, ignore_tokens, baseline_outputs=None):
    policy = FlapTPolicy(accept_full_t=True)
    outputs: dict[str, list[str]] = {}
    word_ok = 0
    flap_ok = 0
    err_caught = 0
    sent_accs: list[float] = []

    for w in DIAGNOSTIC_WORDS:
        p = str(AUDIO_DIR / "words" / f"{w.replace(chr(39), '_')}.mp3")
        wf, sr = wf_cache[p]
        rec = decode_tokens(model, fe, wf, sr, id_to_tok, pad_id, ignore_tokens)
        outputs[p] = rec
        res = align_utterance(w, text_to_targets(w), rec, WAV2VEC2_TIMIT_SYMBOL_MAP, policy)
        wr = res.words[0]
        if not wr.has_errors:
            word_ok += 1
        if "T_FLAP" in wr.target_arpa and any(it.tag == "flap_t" for it in wr.items):
            flap_ok += 1

    for idx, (target_w, spoken, voice, _) in enumerate(MISPRONUNCIATION_TESTS):
        p = str(AUDIO_DIR / "errors" / f"err_{idx}_{spoken}_{voice}.mp3")
        wf, sr = wf_cache[p]
        rec = decode_tokens(model, fe, wf, sr, id_to_tok, pad_id, ignore_tokens)
        outputs[p] = rec
        res = align_utterance(target_w, text_to_targets(target_w), rec, WAV2VEC2_TIMIT_SYMBOL_MAP, policy)
        if res.edit_distance > 0:
            err_caught += 1

    for idx, sent in enumerate(SENTENCE_TESTS):
        p = str(AUDIO_DIR / "sentences" / f"sent_{idx}.mp3")
        wf, sr = wf_cache[p]
        rec = decode_tokens(model, fe, wf, sr, id_to_tok, pad_id, ignore_tokens)
        outputs[p] = rec
        res = align_utterance(sent, text_to_targets(sent), rec, WAV2VEC2_TIMIT_SYMBOL_MAP, policy)
        sent_accs.append(res.accuracy)

    exact_match_vs_fp32 = None
    if baseline_outputs is not None:
        same = sum(1 for k in outputs if outputs[k] == baseline_outputs[k])
        exact_match_vs_fp32 = f"{same}/{len(outputs)} ({same/len(outputs):.1%})"

    return {
        "label": label,
        "word_ok": f"{word_ok}/{len(DIAGNOSTIC_WORDS)} ({word_ok/len(DIAGNOSTIC_WORDS):.1%})",
        "flap_ok": f"{flap_ok}/7",
        "err_caught": f"{err_caught}/7",
        "sent_acc": f"{sum(sent_accs)/len(sent_accs):.1%}",
        "match_fp32": exact_match_vs_fp32 or "baseline",
        "outputs": outputs,
    }


def main() -> None:
    print("Preloading 39 audio waveforms (16 kHz)...")
    wf_cache = preload_waveforms()

    print(f"Loading {MODEL_ID}...")
    fe = Wav2Vec2FeatureExtractor.from_pretrained(MODEL_ID)
    base_model = Wav2Vec2ForCTC.from_pretrained(MODEL_ID)
    base_model.eval()

    vocab_path = hf_hub_download(MODEL_ID, "vocab.json")
    vocab = json.load(open(vocab_path, encoding="utf-8"))
    id_to_tok = {v: k for k, v in vocab.items()}
    pad_id = base_model.config.pad_token_id or vocab.get("[PAD]", 0)
    ignore = {"[PAD]", "<pad>", "[UNK]", "<unk>", "<s>", "</s>", "|", " ", ""}

    fp32_mb = sum(p.numel() * 4 for p in base_model.parameters()) / (1024**2)

    results = []

    print("1/4 Evaluating FP32 baseline...")
    r_fp32 = evaluate_variant("FP32 (baseline)", base_model, fe, wf_cache, id_to_tok, pad_id, ignore)
    r_fp32["size_mb"] = fp32_mb
    results.append(r_fp32)
    base_out = r_fp32["outputs"]

    print("2/4 Evaluating FP16 (W16A16)...")
    m_fp16 = copy.deepcopy(base_model)
    mb_fp16 = fake_quantize_fp16(m_fp16)
    r_fp16 = evaluate_variant("FP16 (Core ML default)", m_fp16, fe, wf_cache, id_to_tok, pad_id, ignore, base_out)
    r_fp16["size_mb"] = mb_fp16
    results.append(r_fp16)
    del m_fp16

    print("3/4 Evaluating INT8 (W8A16 per-channel symmetric)...")
    m_int8 = copy.deepcopy(base_model)
    mb_int8 = fake_quantize_linear_weights(m_int8, bits=8, block_size=None)
    r_int8 = evaluate_variant("INT8 (W8A16 per-ch)", m_int8, fe, wf_cache, id_to_tok, pad_id, ignore, base_out)
    r_int8["size_mb"] = mb_int8
    results.append(r_int8)
    del m_int8

    print("4/4 Evaluating INT4 (W4A16 block=32 symmetric)...")
    m_int4 = copy.deepcopy(base_model)
    mb_int4 = fake_quantize_linear_weights(m_int4, bits=4, block_size=32)
    r_int4 = evaluate_variant("INT4 (W4A16 blk=32)", m_int4, fe, wf_cache, id_to_tok, pad_id, ignore, base_out)
    r_int4["size_mb"] = mb_int4
    results.append(r_int4)
    del m_int4

    print("\n" + "=" * 102)
    print("QUANTIZATION BENCHMARK: vitouphy/wav2vec2-xls-r-300m-timit-phoneme (39 test files)")
    print("=" * 102)
    print(f"{'Precision':<24} {'Size(MB)':<10} {'29 Words':<14} {'Flap-T':<8} {'Err(7)':<8} {'3 Sents':<10} {'Identical to FP32'}")
    print("-" * 102)
    for r in results:
        print(
            f"{r['label']:<24} {r['size_mb']:<10.1f} {r['word_ok']:<14} "
            f"{r['flap_ok']:<8} {r['err_caught']:<8} {r['sent_acc']:<10} {r['match_fp32']}"
        )


if __name__ == "__main__":
    main()
