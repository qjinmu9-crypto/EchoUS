"""EchoUS Local Server: Real Wav2Vec2 Assessment (Edit-Distance + GOP) + Agent Harness.

Security & architecture upgrades from code review:
  - Origin + Content-Type checks on all POST routes
  - SSRF protection blocking private/loopback base_url targets
  - Strict session_id validation (blocks path traversal)
  - Singleton lazy-loaded Wav2Vec2PhonemeRecognizer
  - Dual scoring modes: `edit_distance` (sequence alignment) & `gop` (per-phoneme 0-100 GOP)
  - Server-side persisted mistakes.json & latest_result.json (source of truth)
"""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / ".hf-cache"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TEMP", str(PROJECT_ROOT / ".tmp"))
os.environ.setdefault("TMP", str(PROJECT_ROOT / ".tmp"))

WEB_DIR = PROJECT_ROOT / "web"
DATA_DIR = PROJECT_ROOT / "data"
SESSIONS_DIR = DATA_DIR / "sessions"
AUDIO_DIR = DATA_DIR / "test_audio"
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from agent_harness.app_tools import build_echous_prompt_registry, build_echous_tool_registry
from agent_harness.loop import ReactLoopAgent
from agent_harness.session import get_session, list_sessions, validate_session_id
from agent_harness.store import AppStateStore
from pronunciation.aligner import AlignmentResult, align_utterance
from pronunciation.g2p import text_to_targets
from pronunciation.gop import GOPResult, score_utterance_gop
from pronunciation.llm_prompt import build_compact_diff
from pronunciation.recognizer import Wav2Vec2PhonemeRecognizer
from pronunciation.symbol_map import WAV2VEC2_TIMIT_SYMBOL_MAP, FlapTPolicy, format_teaching_ipa

STORE = AppStateStore(DATA_DIR)
PROMPT_REGISTRY = build_echous_prompt_registry(STORE)
TOOL_REGISTRY = build_echous_tool_registry(STORE)
AGENT_LOOP = ReactLoopAgent(PROMPT_REGISTRY, TOOL_REGISTRY, max_steps=5)

_RECOGNIZER_LOCK = threading.Lock()
_RECOGNIZER: Wav2Vec2PhonemeRecognizer | None = None

ALLOWED_ORIGINS = {"http://127.0.0.1:8765", "http://localhost:8765"}

DEMO_AUDIO_MAP: dict[str, tuple[str, Path]] = {
    "sent_good": ("Can you write a better letter to him?", AUDIO_DIR / "sentences" / "sent_2.mp3"),
    "sent_party": ("She was able to get some water at the party.", AUDIO_DIR / "sentences" / "sent_1.mp3"),
    "err_think_sink": ("think", AUDIO_DIR / "errors" / "err_0_sink_en-US-AndrewNeural.mp3"),
    "err_uk_water": ("water", AUDIO_DIR / "errors" / "err_6_water_en-GB-SoniaNeural.mp3"),
}


def get_recognizer() -> Wav2Vec2PhonemeRecognizer:
    global _RECOGNIZER
    if _RECOGNIZER is None:
        with _RECOGNIZER_LOCK:
            if _RECOGNIZER is None:
                print("Loading singleton Wav2Vec2PhonemeRecognizer...", flush=True)
                _RECOGNIZER = Wav2Vec2PhonemeRecognizer("vitouphy/wav2vec2-xls-r-300m-timit-phoneme")
                print("Wav2Vec2PhonemeRecognizer ready.", flush=True)
    return _RECOGNIZER


def _ensure_default_session() -> str:
    sessions = list_sessions(SESSIONS_DIR)
    if sessions:
        return sessions[0]["id"]
    sid = "sess_default"
    s = get_session(sid, SESSIONS_DIR, title="本次跟读答疑")
    s.append(
        "assistant/message",
        {
            "text": (
                "你好！内置智能体已运行在 **DeepSeek Harness 架构**上（分段 SystemPrompt + 7 个 App 工具 + JSONL 持久化 + `/compact` 压缩）。\n\n"
                "现在支持 **真麦克风录音评估**，并可在「编辑距离对齐」和「GOP 逐音素打分」之间自由切换！"
            ),
            "meta": "EchoUS Harness 就绪",
        },
    )
    return sid


def _validate_external_url(raw_url: str) -> str:
    parsed = urllib.parse.urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Invalid API Base URL")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise ValueError("禁止请求本机内网地址 (SSRF 防护)")
    try:
        ip = ipaddress.ip_address(socket.gethostbyname(host))
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("禁止请求内网/保留 IP 地址 (SSRF 防护)")
    except ValueError:
        raise
    except Exception:
        pass  # DNS resolution errors handled later by urlopen
    return raw_url


def _fetch_models_list(provider: str, base_url: str, api_key: str) -> list[str]:
    if provider == "gemini":
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        req = urllib.request.Request(
            url,
            headers={"x-goog-api-key": api_key},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = []
        for item in data.get("models", []):
            methods = item.get("supportedGenerationMethods") or []
            if "generateContent" in methods:
                name = str(item.get("name", ""))
                if name.startswith("models/"):
                    name = name[len("models/"):]
                if name:
                    models.append(name)
        return sorted(set(models))

    _validate_external_url(base_url)
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    if not url.endswith("/models"):
        url += "/models"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    raw_list = data.get("data") if isinstance(data, dict) else data
    models = []
    if isinstance(raw_list, list):
        for item in raw_list:
            if isinstance(item, dict) and item.get("id"):
                models.append(str(item["id"]))
            elif isinstance(item, str):
                models.append(item)
    return sorted(set(models))


def _call_direct_llm(
    provider: str,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str = "",
    messages: list[dict] | None = None,
) -> str:
    msgs = messages or [{"role": "user", "text": "Reply with OK"}]
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        contents = [
            {"role": "model" if m.get("role") == "ai" else "user", "parts": [{"text": m.get("text") or m.get("content", "")}]}
            for m in msgs
        ]
        payload: dict = {"contents": contents}
        if system_prompt:
            payload["system_instruction"] = {"parts": [{"text": system_prompt}]}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])

    _validate_external_url(base_url)
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    wire = []
    if system_prompt:
        wire.append({"role": "system", "content": system_prompt})
    for m in msgs:
        role = "assistant" if m.get("role") == "ai" else m.get("role", "user")
        wire.append({"role": role, "content": m.get("text") or m.get("content", "")})
    body = json.dumps({"model": model, "messages": wire, "temperature": 0.5}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _serialize_alignment(res: AlignmentResult, strict_flap: bool) -> dict[str, Any]:
    score = int(round(res.accuracy * 100))
    words_out = []
    coach_out = []
    weak_cnt = 0
    flap_cnt = 0
    err_cnt = 0

    for wr in res.words:
        if wr.is_oov and not wr.target_arpa:
            words_out.append(
                {
                    "word": wr.word,
                    "status": "ok",
                    "sub": "OOV",
                    "target": "OOV",
                    "rec": " ".join(wr.recognized_phones),
                    "note": "超纲词（已通配跳过，不扣分）",
                }
            )
            continue

        errs = [it for it in wr.items if it.op != "match"]
        has_flap = any(it.tag == "flap_t" for it in wr.items)
        has_full_t = any(it.tag == "full_t" for it in wr.items)
        if has_flap:
            flap_cnt += 1
        if wr.is_function_word and wr.chosen_variant_tag == "weak":
            weak_cnt += 1

        if errs:
            err_cnt += 1
            first = errs[0]
            if first.op == "substitution":
                sub_lbl = f"{first.target_expected}→{''.join(first.recognized)}"
                pat = f"{first.target_expected} → {''.join(first.recognized)}"
                ptitle = f"/{first.target_expected}/ 读成了 /{''.join(first.recognized)}/"
            elif first.op == "deletion":
                sub_lbl = f"漏{first.target_expected}"
                pat = f"漏 {first.target_expected}"
                ptitle = f"漏读了 /{first.target_expected}/"
            else:
                sub_lbl = f"多{''.join(first.recognized)}"
                pat = None
                ptitle = None
            status = "err"
            note = "；".join([sub_lbl] + wr.notes)
            coach_out.append(
                {
                    "type": "err",
                    "title": f"{wr.word}：{sub_lbl}",
                    "body": f"目标音标 /{wr.target_ipa_display}/，本地模型识别为 /{' '.join(wr.recognized_phones)}/。"
                    + (f"（{'；'.join(wr.notes)}）" if wr.notes else ""),
                }
            )
        elif has_full_t:
            status = "warn"
            sub_lbl = "清晰 t"
            pat = "ɾ → t"
            ptitle = "元音间 Flap-T 发成清晰 /t/"
            note = "发成了清晰 /t/（算对；美音日常常弱化为轻弹舌 /ɾ/）"
        elif has_flap:
            status = "natural"
            sub_lbl = "ɾ 闪音"
            pat = None
            ptitle = None
            note = "；".join(wr.notes) or "美音闪音自然！"
        elif wr.is_function_word and wr.chosen_variant_tag == "weak":
            status = "natural"
            sub_lbl = "弱读"
            pat = None
            ptitle = None
            note = "弱读了，很自然。"
        else:
            status = "ok"
            sub_lbl = "准确"
            pat = None
            ptitle = None
            note = "；".join(wr.notes) or "发音准确。"

        words_out.append(
            {
                "word": wr.word,
                "status": status,
                "sub": sub_lbl,
                "pattern": pat,
                "pTitle": ptitle,
                "target": wr.target_ipa_display,
                "rec": " ".join(wr.recognized_phones),
                "note": note,
            }
        )

    if not coach_out:
        coach_out.append(
            {
                "type": "positive",
                "title": "🌟 本地音素比对全部通过！",
                "body": f"共识别到 {weak_cnt} 处自然弱读、{flap_cnt} 处美音闪音 /ɾ/，整句发音非常流畅。",
            }
        )

    compact = build_compact_diff(res)
    badges = [
        {"cls": "err" if err_cnt else "ok", "text": f"{err_cnt} 处错误" if err_cnt else "0 处错误"},
        {"cls": "natural", "text": f"{weak_cnt} 处弱读"},
        {"cls": "natural", "text": f"{flap_cnt} 处 Flap-T"},
    ]
    return {
        "mode": "edit_distance",
        "text": res.text,
        "score": score,
        "headline": f"编辑距离对齐：{score}%" + (f"（{err_cnt} 处待纠）" if err_cnt else " · 全部通过"),
        "summary": f"本地 Wav2Vec2 识别：/{' '.join(res.recognized_phones)}/（S={res.substitutions} D={res.deletions} I={res.insertions}）",
        "badges": badges,
        "payload": compact,
        "words": words_out,
        "coach": coach_out,
    }


def _serialize_gop(res: GOPResult) -> dict[str, Any]:
    words_out = []
    coach_out = []
    err_cnt = 0
    warn_cnt = 0

    for wr in res.words:
        if wr.status == "err":
            err_cnt += 1
        elif wr.status == "warn":
            warn_cnt += 1

        phones_json = [
            {
                "ipa": p.display_ipa,
                "score": p.score,
                "status": p.status,
                "competitor": p.top_competitor,
                "start": p.start_sec,
                "end": p.end_sec,
            }
            for p in wr.phones
        ]
        low_p = next((p for p in wr.phones if p.status == "err"), None)
        pat = None
        ptitle = None
        if low_p:
            if low_p.top_competitor != low_p.model_token:
                pat = f"{low_p.display_ipa} → {low_p.top_competitor}"
                ptitle = f"GOP 低分：/{low_p.display_ipa}/ 偏像 /{low_p.top_competitor}/"
            else:
                pat = f"{low_p.display_ipa} 清晰度弱"
                ptitle = f"GOP 低分：/{low_p.display_ipa}/ 饱满度不足"
            coach_out.append(
                {
                    "type": "err",
                    "title": f"{wr.word}（{wr.score}分）：{'；'.join(wr.notes)}",
                    "body": f"逐音素 GOP：" + " ".join(f"/{p.display_ipa}/({p.score})" for p in wr.phones),
                }
            )

        words_out.append(
            {
                "word": wr.word,
                "status": wr.status,
                "score": wr.score,
                "sub": f"{wr.score}分",
                "pattern": pat,
                "pTitle": ptitle,
                "target": wr.target_ipa,
                "rec": " ".join(f"{p.top_competitor}({p.score})" for p in wr.phones),
                "phones": phones_json,
                "note": "；".join(wr.notes) if wr.notes else f"GOP 均分 {wr.score} 分，各音素饱满清晰。",
            }
        )

    if not coach_out:
        coach_out.append(
            {
                "type": "positive",
                "title": f"🌟 GOP 逐音素综合 {res.overall_score} 分！",
                "body": "所有目标音素的声学后验概率均达标，点击任意单词可查看逐音素 0–100 得分条。",
            }
        )

    badges = [
        {"cls": "natural", "text": "GOP 逐音素打分"},
        {"cls": "err" if err_cnt else "ok", "text": f"{err_cnt} 词偏低" if err_cnt else "全部达标"},
        {"cls": "warn", "text": f"{warn_cnt} 词可更饱满"} if warn_cnt else {"cls": "ok", "text": f"时长 {res.duration_sec}s"},
    ]
    return {
        "mode": "gop",
        "text": res.text,
        "score": res.overall_score,
        "headline": f"GOP 逐音素打分：{res.overall_score} 分",
        "summary": "基于 CTC 强制对齐与逐帧后验概率比值（0–100），点任意词展开每个音素得分。",
        "badges": badges,
        "payload": res.compact_diff,
        "words": words_out,
        "coach": coach_out,
    }


class PreviewHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, data: dict, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _check_post_security(self) -> bool:
        origin = self.headers.get("Origin")
        if origin and origin not in ALLOWED_ORIGINS:
            self._send_json({"error": f"Forbidden Origin: {origin}"}, status=403)
            return False
        ctype = (self.headers.get("Content-Type") or "").lower()
        if "application/json" not in ctype:
            self._send_json({"error": "Content-Type must be application/json"}, status=415)
            return False
        return True

    def do_GET(self) -> None:
        try:
            if self.path in ("/", "/index.html"):
                html = (WEB_DIR / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if self.path == "/app.js":
                js = (WEB_DIR / "app.js").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(js)))
                self.end_headers()
                self.wfile.write(js)
                return

            if self.path == "/api/agent/sessions":
                self._send_json({"sessions": list_sessions(SESSIONS_DIR)})
                return

            if self.path == "/api/state":
                self._send_json(
                    {
                        "mistakes": STORE.get_mistakes(),
                        "latest_result": STORE.get_latest_result(),
                        "sessions": list_sessions(SESSIONS_DIR),
                    }
                )
                return

            self._send_json({"error": "Not found"}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_POST(self) -> None:
        if not self._check_post_security():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8") if length else "{}"
            body = json.loads(raw_body) if raw_body.strip() else {}
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON body: {exc}"}, status=400)
            return

        try:
            self._handle_post(body)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=400)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def _handle_post(self, body: dict[str, Any]) -> None:
        if self.path == "/api/parse":
            targets = text_to_targets(body.get("text", ""))
            words = []
            for wt in targets:
                phones = wt.primary_phones
                words.append(
                    {
                        "word": wt.word,
                        "ipa": format_teaching_ipa(phones) if phones else "OOV",
                        "is_function_word": wt.is_function_word,
                        "has_flap_t": any("T_FLAP" in v.phones or "D_FLAP" in v.phones for v in wt.variants),
                        "has_glottal_t": any("T_GLOTTAL" in v.phones for v in wt.variants),
                        "is_oov": wt.is_oov,
                    }
                )
            self._send_json({"words": words})
            return

        if self.path == "/api/assess":
            text = (body.get("text") or "").strip()
            demo_key = body.get("demo_audio")
            audio_b64 = body.get("audio_b64")
            audio_ext = (body.get("audio_ext") or "webm").strip(".")
            strict_flap = body.get("flap_policy") == "strict"
            scoring_mode = body.get("scoring_mode") or "edit_distance"

            tmp_file: Path | None = None
            try:
                if demo_key and demo_key in DEMO_AUDIO_MAP:
                    default_txt, audio_path = DEMO_AUDIO_MAP[demo_key]
                    if not text:
                        text = default_txt
                    if not audio_path.exists():
                        raise ValueError(f"内置测试音频不存在: {audio_path.name}")
                elif audio_b64:
                    if not text:
                        raise ValueError("缺少待评估的目标句子文本")
                    raw_bytes = base64.b64decode(audio_b64)
                    tf = tempfile.NamedTemporaryFile(suffix=f".{audio_ext}", delete=False)
                    tf.write(raw_bytes)
                    tf.close()
                    tmp_file = Path(tf.name)
                    audio_path = tmp_file
                else:
                    raise ValueError("请提供录音数据 (audio_b64) 或内置测试样本 (demo_audio)")

                rec = get_recognizer()
                posterior = rec.recognize_with_posteriors(audio_path)
                targets = text_to_targets(text)
                policy = FlapTPolicy(accept_full_t=not strict_flap)

                if scoring_mode == "gop":
                    gop_res = score_utterance_gop(text, targets, posterior, WAV2VEC2_TIMIT_SYMBOL_MAP, policy)
                    serialized = _serialize_gop(gop_res)
                else:
                    aln_res = align_utterance(text, targets, posterior.tokens, WAV2VEC2_TIMIT_SYMBOL_MAP, policy)
                    serialized = _serialize_alignment(aln_res, strict_flap)

                STORE.save_latest_result(serialized)
                self._send_json({"result": serialized, "mistakes": STORE.get_mistakes()})
            finally:
                if tmp_file and tmp_file.exists():
                    tmp_file.unlink(missing_ok=True)
            return

        if self.path == "/api/mistakes/add":
            res = STORE.add_or_update_mistake(
                pattern=str(body.get("pattern", "")).strip(),
                title=str(body.get("title", "")).strip() or "手动记录",
                example_word=body.get("example_word"),
                source="user",
            )
            self._send_json({"res": res, "mistakes": STORE.get_mistakes()})
            return

        if self.path == "/api/mistakes/master":
            res = STORE.mark_mastered(str(body.get("mistake_id", "")).strip())
            self._send_json({"res": res, "mistakes": STORE.get_mistakes()})
            return

        if self.path == "/api/models":
            api_key = (body.get("api_key") or "").strip()
            if not api_key:
                self._send_json({"error": "请先填入 API Key 再拉取模型"}, status=400)
                return
            try:
                models = _fetch_models_list(
                    body.get("provider", "openai"),
                    body.get("base_url", "https://api.openai.com/v1"),
                    api_key,
                )
                self._send_json({"models": models, "count": len(models)})
            except urllib.error.HTTPError as e:
                self._send_json({"error": f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:280]}"}, status=502)
            except Exception as e:
                self._send_json({"error": str(e)}, status=502)
            return

        if self.path == "/api/chat":
            api_key = (body.get("api_key") or "").strip()
            if not api_key:
                self._send_json({"error": "未配置 API Key"}, status=400)
                return
            model = (body.get("model") or "gpt-4o-mini").strip()
            try:
                reply = _call_direct_llm(
                    body.get("provider", "openai"),
                    body.get("base_url", "https://api.openai.com/v1"),
                    api_key,
                    model,
                    system_prompt=body.get("system_prompt", ""),
                    messages=body.get("messages"),
                )
                self._send_json({"reply": reply, "model": model})
            except urllib.error.HTTPError as e:
                self._send_json({"error": f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:300]}"}, status=502)
            except Exception as e:
                self._send_json({"error": str(e)}, status=502)
            return

        if self.path == "/api/agent/session/new":
            sid = f"sess_{uuid.uuid4().hex[:8]}"
            title = body.get("title") or f"新对话 {len(list_sessions(SESSIONS_DIR)) + 1}"
            s = get_session(sid, SESSIONS_DIR, title=title)
            s.append(
                "assistant/message",
                {
                    "text": "已开启全新的持久化 JSONL 会话窗口（独立上下文，挂载全部 7 个 App 工具）。想聊什么？",
                    "meta": "EchoUS Harness · 新会话",
                },
            )
            self._send_json({"session_id": sid, "sessions": list_sessions(SESSIONS_DIR), "messages": s.derive_ui_messages()})
            return

        if self.path == "/api/agent/session/load":
            sid = validate_session_id(body.get("session_id") or _ensure_default_session())
            s = get_session(sid, SESSIONS_DIR)
            self._send_json({"session_id": sid, "title": s.title, "messages": s.derive_ui_messages(), "sessions": list_sessions(SESSIONS_DIR)})
            return

        if self.path == "/api/agent/compact":
            sid = validate_session_id(body.get("session_id") or _ensure_default_session())
            s = get_session(sid, SESSIONS_DIR)
            res = s.compact_now(keep_recent_turns=2)
            self._send_json({"result": res, "messages": s.derive_ui_messages(), "sessions": list_sessions(SESSIONS_DIR)})
            return

        if self.path == "/api/agent/inspect":
            app_ctx = body.get("app_ctx") or {}
            prompt = PROMPT_REGISTRY.assemble(app_ctx)
            allowed = AGENT_LOOP._allowed_tools_for_ctx(app_ctx)
            tools = [t["function"]["name"] for t in TOOL_REGISTRY.to_openai_schemas(allowed)]
            self._send_json({"system_prompt": prompt, "tools": tools})
            return

        if self.path == "/api/agent/turn":
            sid = validate_session_id(body.get("session_id") or _ensure_default_session())
            user_text = (body.get("user_text") or "").strip()
            app_ctx = body.get("app_ctx") or {}
            api_cfg = body.get("api_cfg") or {}
            if api_cfg.get("provider", "openai") != "gemini" and api_cfg.get("api_key"):
                _validate_external_url(api_cfg.get("base_url", "https://api.openai.com/v1"))
            s = get_session(sid, SESSIONS_DIR)
            out = AGENT_LOOP.run_turn(s, user_text, app_ctx, api_cfg)
            self._send_json(
                {
                    "session_id": sid,
                    "reply": out["reply"],
                    "tools_used": out["tools_used"],
                    "messages": s.derive_ui_messages(),
                    "sessions": list_sessions(SESSIONS_DIR),
                    "mistakes": STORE.get_mistakes(),
                    "mistakes_mutated": bool(app_ctx.get("mistakes_mutated")),
                }
            )
            return

        self._send_json({"error": "Not found"}, status=404)


def main() -> None:
    _ensure_default_session()
    host, port = "127.0.0.1", 8765
    server = ThreadingHTTPServer((host, port), PreviewHandler)
    print(f"EchoUS Harness + GOP Server running at http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
