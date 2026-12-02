"""Export vitouphy/wav2vec2-xls-r-300m-timit-phoneme to Apple Core ML (.mlpackage).

Run this script on macOS (or Linux x86_64) where prebuilt `coremltools` wheels
are available:
    pip install coremltools torch transformers
    python scripts/export_coreml.py --quantize int8   # or fp16 / int4 / all

Produces:
  - exports/Wav2Vec2Phoneme_fp16.mlpackage  (~603 MB, iOS 16+)
  - exports/Wav2Vec2Phoneme_int8.mlpackage  (~302 MB, iOS 16+, W8A16 per-channel)
  - exports/Wav2Vec2Phoneme_int4.mlpackage  (~156 MB, iOS 18+, W4A16 block=32)
  - exports/vocab.json                      (bundle alongside the .mlpackage in Xcode)
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

import torch
import torch.nn as nn
from huggingface_hub import hf_hub_download
from transformers import Wav2Vec2ForCTC

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / ".hf-cache"))
MODEL_ID = "vitouphy/wav2vec2-xls-r-300m-timit-phoneme"


class Wav2Vec2CTCWrapper(nn.Module):
    """Thin wrapper returning raw logits tensor (B, T, V) for clean tracing."""

    def __init__(self, model: Wav2Vec2ForCTC) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_values: torch.Tensor) -> torch.Tensor:
        return self.model(input_values=input_values).logits


def dir_size_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / (1024**2)


def export(quantize: str, out_dir: Path, max_seconds: int) -> None:
    import coremltools as ct
    import coremltools.optimize.coreml as cto

    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy vocab.json alongside the Core ML package for Swift CTC decoding
    vocab_src = Path(hf_hub_download(MODEL_ID, "vocab.json"))
    shutil.copy2(vocab_src, out_dir / "vocab.json")

    print(f"Loading {MODEL_ID} ...")
    base = Wav2Vec2ForCTC.from_pretrained(MODEL_ID)
    base.eval()
    wrapper = Wav2Vec2CTCWrapper(base).eval()

    # Trace with a 3-second 16kHz dummy input; dynamic range 0.5s .. max_seconds
    sample_len = 16000 * 3
    dummy_input = torch.randn(1, sample_len, dtype=torch.float32)
    print("Tracing PyTorch model...")
    with torch.no_grad():
        traced = torch.jit.trace(wrapper, dummy_input)

    input_shape = ct.Shape(
        shape=(1, ct.RangeDim(lower_bound=8000, upper_bound=16000 * max_seconds, default=sample_len))
    )

    print("Converting to Core ML MLProgram (FP16)...")
    mlmodel_fp16 = ct.convert(
        traced,
        inputs=[ct.TensorType(name="audio_16khz", shape=input_shape)],
        outputs=[ct.TensorType(name="logits")],
        convert_to="mlprogram",
        compute_precision=ct.precision.FLOAT16,
        minimum_deployment_target=ct.target.iOS16,
    )

    modes = ["fp16", "int8", "int4"] if quantize == "all" else [quantize]

    if "fp16" in modes:
        p = out_dir / "Wav2Vec2Phoneme_fp16.mlpackage"
        mlmodel_fp16.save(str(p))
        print(f"Saved {p}  ({dir_size_mb(p):.1f} MB)")

    if "int8" in modes:
        print("Applying W8A16 per-channel symmetric linear quantization (INT8)...")
        op_cfg = cto.OpLinearQuantizerConfig(
            mode="linear_symmetric",
            dtype="int8",
            granularity="per_channel",
            weight_threshold=2048,
        )
        cfg = cto.OptimizationConfig(global_config=op_cfg)
        mlmodel_int8 = cto.linear_quantize_weights(mlmodel_fp16, config=cfg)
        p = out_dir / "Wav2Vec2Phoneme_int8.mlpackage"
        mlmodel_int8.save(str(p))
        print(f"Saved {p}  ({dir_size_mb(p):.1f} MB)")

    if "int4" in modes:
        print("Applying W4A16 per-block=32 symmetric linear quantization (INT4, iOS 18+)...")
        # Re-convert with iOS18 target for native 4-bit block quantization
        mlmodel_ios18 = ct.convert(
            traced,
            inputs=[ct.TensorType(name="audio_16khz", shape=input_shape)],
            outputs=[ct.TensorType(name="logits")],
            convert_to="mlprogram",
            compute_precision=ct.precision.FLOAT16,
            minimum_deployment_target=ct.target.iOS18,
        )
        op_cfg = cto.OpLinearQuantizerConfig(
            mode="linear_symmetric",
            dtype="int4",
            granularity="per_block",
            block_size=32,
            weight_threshold=2048,
        )
        cfg = cto.OptimizationConfig(global_config=op_cfg)
        mlmodel_int4 = cto.linear_quantize_weights(mlmodel_ios18, config=cfg)
        p = out_dir / "Wav2Vec2Phoneme_int4.mlpackage"
        mlmodel_int4.save(str(p))
        print(f"Saved {p}  ({dir_size_mb(p):.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Wav2Vec2 phoneme model to Core ML")
    parser.add_argument("--quantize", choices=["fp16", "int8", "int4", "all"], default="int8")
    parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "exports"))
    parser.add_argument("--max-seconds", type=int, default=15, help="Max utterance length (sec)")
    args = parser.parse_args()
    export(args.quantize, Path(args.out_dir), args.max_seconds)


if __name__ == "__main__":
    main()
