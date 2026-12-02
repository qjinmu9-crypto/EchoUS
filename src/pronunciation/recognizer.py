"""Local Phoneme Recognizer abstraction + Allosaurus eng2102 & Wav2Vec2 backends.

Audio stays 100% on-device. Converts any input audio format (webm/mp3/m4a/wav)
to mono 16-bit PCM WAV via ffmpeg, then runs local inference.
Wav2Vec2PhonemeRecognizer also exposes frame-level log posteriors for GOP scoring.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np


class PhonemeRecognizer(Protocol):
    name: str

    def recognize(self, audio_path: str | Path) -> list[str]:
        ...


@dataclass
class PosteriorRecognition:
    tokens: list[str]
    log_probs: np.ndarray  # shape (T, V), float32
    duration_sec: float
    id_to_token: dict[int, str]
    token_to_id: dict[str, int]
    pad_id: int


def _ensure_mono_pcm_wav(audio_path: Path, sample_rate: int = 16000) -> tuple[Path, bool]:
    """Convert any audio format to standard 16-bit mono PCM WAV via ffmpeg."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("未检测到 ffmpeg，无法转码录音文件，请先安装 ffmpeg。")

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    out_path = Path(tmp.name)
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(audio_path),
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-sample_fmt",
        "s16",
        str(out_path),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError as exc:
        out_path.unlink(missing_ok=True)
        stderr = exc.stderr.decode("utf-8", errors="replace")[:200]
        raise RuntimeError(f"ffmpeg 音频转码失败：{stderr or exc}") from exc
    return out_path, True


class AllosaurusEng2102Recognizer:
    """Runs the local Allosaurus eng2102 model without touching the network."""

    name = "eng2102"

    def __init__(self, model_dir: str | Path) -> None:
        self.model_dir = Path(model_dir).resolve()
        if not (self.model_dir / "model.pt").exists():
            raise FileNotFoundError(f"model.pt not found in {self.model_dir}")

        from argparse import Namespace

        from allosaurus.am.factory import read_am
        from allosaurus.app import Recognizer
        from allosaurus.lm.factory import read_lm
        from allosaurus.pm.factory import read_pm

        config = Namespace(
            model=self.model_dir.name,
            device_id=-1,
            lang="eng",
            approximate=False,
            prior=None,
        )
        pm = read_pm(self.model_dir, config)
        am = read_am(self.model_dir, config)
        lm = read_lm(self.model_dir, config)
        self._recognizer = Recognizer(pm, am, lm, config)

    def recognize(self, audio_path: str | Path) -> list[str]:
        path = Path(audio_path)
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {path}")

        wav_path, is_temp = _ensure_mono_pcm_wav(path, sample_rate=8000)
        try:
            raw_out = self._recognizer.recognize(str(wav_path), lang_id="eng")
        finally:
            if is_temp and wav_path.exists():
                wav_path.unlink(missing_ok=True)

        return [tok for tok in raw_out.strip().split() if tok]


class Wav2Vec2PhonemeRecognizer:
    """Runs a Hugging Face Wav2Vec2ForCTC phoneme model locally (16 kHz).

    Tries local_files_only=True first so cached models never touch the network.
    """

    def __init__(self, model_id: str = "vitouphy/wav2vec2-xls-r-300m-timit-phoneme") -> None:
        import json

        import torch
        from huggingface_hub import hf_hub_download
        from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC

        self.name = model_id
        self.model_id = model_id
        self._torch = torch

        try:
            self._feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(model_id, local_files_only=True)
            self._model = Wav2Vec2ForCTC.from_pretrained(model_id, local_files_only=True)
            vocab_path = hf_hub_download(model_id, "vocab.json", local_files_only=True)
        except Exception:
            self._feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(model_id)
            self._model = Wav2Vec2ForCTC.from_pretrained(model_id)
            vocab_path = hf_hub_download(model_id, "vocab.json")

        self._model.eval()
        with open(vocab_path, encoding="utf-8") as f:
            vocab: dict[str, int] = json.load(f)
        self._token_to_id: dict[str, int] = vocab
        self._id_to_token: dict[int, str] = {v: k for k, v in vocab.items()}
        self._pad_id: int = (
            self._model.config.pad_token_id
            if self._model.config.pad_token_id is not None
            else vocab.get("[PAD]", vocab.get("<pad>", 0))
        )
        self._ignore_tokens = {"[PAD]", "<pad>", "[UNK]", "<unk>", "<s>", "</s>", "|", " ", ""}

    def recognize_with_posteriors(self, audio_path: str | Path) -> PosteriorRecognition:
        import soundfile as sf

        path = Path(audio_path)
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {path}")

        wav_path, is_temp = _ensure_mono_pcm_wav(path, sample_rate=16000)
        try:
            waveform, sr = sf.read(str(wav_path), dtype="float32")
        finally:
            if is_temp and wav_path.exists():
                wav_path.unlink(missing_ok=True)

        if waveform.ndim > 1:
            waveform = waveform.mean(axis=1)
        if len(waveform) < 400:
            raise ValueError("录音时间太短，请至少朗读 0.5 秒以上。")

        duration_sec = len(waveform) / float(sr)
        inputs = self._feature_extractor(
            waveform, sampling_rate=sr, return_tensors="pt", padding=True
        )
        with self._torch.no_grad():
            logits = self._model(inputs.input_values).logits[0]  # (T, V)
            log_probs_t = self._torch.log_softmax(logits, dim=-1)
            pred_ids = self._torch.argmax(logits, dim=-1).tolist()

        tokens: list[str] = []
        prev_id: int | None = None
        for idx in pred_ids:
            if idx == prev_id:
                continue
            prev_id = idx
            if idx == self._pad_id:
                continue
            tok = self._id_to_token.get(idx, "")
            if tok not in self._ignore_tokens:
                tokens.append(tok)

        return PosteriorRecognition(
            tokens=tokens,
            log_probs=log_probs_t.cpu().numpy().astype(np.float32),
            duration_sec=duration_sec,
            id_to_token=self._id_to_token,
            token_to_id=self._token_to_id,
            pad_id=self._pad_id,
        )

    def recognize(self, audio_path: str | Path) -> list[str]:
        return self.recognize_with_posteriors(audio_path).tokens
