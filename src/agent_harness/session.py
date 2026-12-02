"""Append-Only JSONL Session Log & Incremental Compaction Engine
(adapted from @deepseek-ai/dsh-session & @deepseek-ai/dsh-compaction).

Security & concurrency fixes from code review:
  - Strict session_id whitelist regex (blocks ../../ path traversal!)
  - Per-session threading.Lock + process-level cache (no duplicate seq or torn writes)
  - Incremental compaction (preserves prior summary instead of dropping it)
  - Excludes error assistant messages (meta_error=True) from model surface
  - Sanitizes orphan tool_calls without matching tool/result before sending to LLM
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,48}$")
_CACHE_LOCK = threading.Lock()
_SESSION_CACHE: dict[tuple[str, str], "SessionLog"] = {}


def validate_session_id(session_id: str) -> str:
    sid = (session_id or "").strip()
    if not _SESSION_ID_RE.match(sid):
        raise ValueError(f"Invalid session_id: {sid!r}")
    return sid


class SessionLog:
    def __init__(self, session_id: str, sessions_dir: Path, title: str | None = None) -> None:
        self.session_id = validate_session_id(session_id)
        self.sessions_dir = sessions_dir.resolve()
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self.path = (self.sessions_dir / f"{self.session_id}.jsonl").resolve()
        if self.path.parent != self.sessions_dir:
            raise ValueError("Path traversal blocked")

        self._lock = threading.Lock()
        self._events: list[dict[str, Any]] = []

        if self.path.exists():
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        self._events.append(json.loads(line))
        else:
            self.append(
                "session/created",
                {"session_id": self.session_id, "title": title or f"对话 {self.session_id[-4:]}"},
            )

    @property
    def events(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events)

    @property
    def title(self) -> str:
        with self._lock:
            t = self.session_id
            for ev in self._events:
                if ev["type"] == "session/created" and ev["data"].get("title"):
                    t = ev["data"]["title"]
                elif ev["type"] == "session/renamed" and ev["data"].get("title"):
                    t = ev["data"]["title"]
            return t

    def append(self, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            ev = {
                "seq": len(self._events) + 1,
                "ts": round(time.time(), 3),
                "type": event_type,
                "data": data,
            }
            self._events.append(ev)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
            return ev

    def derive_surface_messages(self) -> list[dict[str, Any]]:
        """Project log into clean model-ready messages (excludes error bubbles & orphan tool_calls)."""
        with self._lock:
            events = list(self._events)

        last_compact_idx = -1
        compact_summary = ""
        keep_from_seq = 0
        for idx, ev in enumerate(events):
            if ev["type"] == "compaction/summary":
                last_compact_idx = idx
                compact_summary = ev["data"].get("summary", "")
                keep_from_seq = ev["data"].get("keep_from_seq", ev["seq"])

        raw_msgs: list[dict[str, Any]] = []
        if last_compact_idx >= 0 and compact_summary:
            raw_msgs.append(
                {
                    "role": "user",
                    "content": f"[历史对话压缩摘要]\n{compact_summary}",
                    "compacted": True,
                }
            )

        # Track which tool_call IDs have a matching tool/result
        answered_call_ids = {
            ev["data"]["call_id"]
            for ev in events
            if ev["seq"] >= keep_from_seq and ev["type"] == "tool/result" and ev["data"].get("call_id")
        }

        for ev in events:
            if ev["seq"] < keep_from_seq:
                continue
            t = ev["type"]
            d = ev["data"]
            if t == "user/message":
                raw_msgs.append({"role": "user", "content": d["text"], "seq": ev["seq"]})
            elif t == "assistant/message":
                if d.get("is_error"):
                    continue  # never pollute LLM context with API failure banners
                msg: dict[str, Any] = {"role": "assistant", "content": d.get("text", ""), "seq": ev["seq"]}
                if d.get("tool_calls"):
                    valid_tcs = [tc for tc in d["tool_calls"] if tc.get("id") in answered_call_ids]
                    if valid_tcs:
                        msg["tool_calls"] = valid_tcs
                    elif not msg["content"]:
                        continue  # drop completely orphaned tool_call anchor
                if d.get("gemini_parts"):
                    msg["gemini_parts"] = d["gemini_parts"]
                raw_msgs.append(msg)
            elif t == "tool/result":
                raw_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": d["call_id"],
                        "name": d["name"],
                        "content": d["content"],
                        "ok": d.get("ok", True),
                        "seq": ev["seq"],
                    }
                )
        return raw_msgs

    def derive_ui_messages(self) -> list[dict[str, Any]]:
        with self._lock:
            events = list(self._events)

        ui: list[dict[str, Any]] = []
        pending_tools: list[dict[str, Any]] = []
        for ev in events:
            t = ev["type"]
            d = ev["data"]
            if t == "compaction/summary":
                ui.append(
                    {
                        "role": "system_notice",
                        "text": f"🗜️ 已压缩早期 {d.get('compacted_count', 0)} 条消息：\n{d.get('summary', '')}",
                    }
                )
            elif t == "user/message":
                pending_tools = []
                ui.append({"role": "user", "text": d["text"]})
            elif t == "tool/result":
                pending_tools.append(
                    {
                        "name": d["name"],
                        "args": d.get("args", {}),
                        "ok": d.get("ok", True),
                        "preview": str(d.get("content", ""))[:120],
                    }
                )
            elif t == "assistant/message" and d.get("text"):
                ui.append(
                    {
                        "role": "ai",
                        "text": d["text"],
                        "tools": list(pending_tools),
                        "meta": d.get("meta", ""),
                    }
                )
                pending_tools = []
        return ui

    def compact_now(self, keep_recent_turns: int = 2) -> dict[str, Any]:
        """Incremental compaction: preserves prior summary + newly compacted turns."""
        with self._lock:
            events = list(self._events)

        prev_summary = ""
        prev_keep_seq = 0
        for ev in events:
            if ev["type"] == "compaction/summary":
                prev_summary = ev["data"].get("summary", "")
                prev_keep_seq = ev["data"].get("keep_from_seq", 0)

        user_seqs = [
            ev["seq"]
            for ev in events
            if ev["seq"] >= prev_keep_seq and ev["type"] == "user/message"
        ]
        if len(user_seqs) <= keep_recent_turns:
            return {"compacted": False, "reason": "当前未压缩对话轮数较少，无需压缩"}

        keep_from_seq = user_seqs[-keep_recent_turns]
        newly_older = [
            ev
            for ev in events
            if prev_keep_seq <= ev["seq"] < keep_from_seq
            and ev["type"] in ("user/message", "assistant/message")
            and not ev["data"].get("is_error")
        ]
        if not newly_older:
            return {"compacted": False, "reason": "没有可压缩的早期消息"}

        self.append("compaction/start", {"keep_from_seq": keep_from_seq})

        bullets: list[str] = []
        if prev_summary:
            bullets.append(prev_summary)
        for ev in newly_older:
            txt = (ev["data"].get("text") or "").strip().replace("\n", " ")
            if not txt:
                continue
            prefix = "用户问" if ev["type"] == "user/message" else "教练答"
            bullets.append(f"- {prefix}：{txt[:70]}{'…' if len(txt) > 70 else ''}")

        summary = "\n".join(bullets[-10:])
        self.append(
            "compaction/summary",
            {
                "summary": summary,
                "keep_from_seq": keep_from_seq,
                "compacted_count": len(newly_older),
            },
        )
        self.append("compaction/end", {"ok": True, "compacted_count": len(newly_older)})
        return {"compacted": True, "compacted_count": len(newly_older), "summary": summary}


def get_session(session_id: str, sessions_dir: Path, title: str | None = None) -> SessionLog:
    sid = validate_session_id(session_id)
    key = (str(sessions_dir.resolve()), sid)
    with _CACHE_LOCK:
        inst = _SESSION_CACHE.get(key)
        if inst is None:
            inst = SessionLog(sid, sessions_dir, title=title)
            _SESSION_CACHE[key] = inst
        return inst


def list_sessions(sessions_dir: Path) -> list[dict[str, Any]]:
    sessions_dir.mkdir(parents=True, exist_ok=True)
    items = []
    for p in sorted(sessions_dir.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            s = get_session(p.stem, sessions_dir)
        except ValueError:
            continue
        msg_count = sum(
            1
            for ev in s.events
            if ev["type"] in ("user/message", "assistant/message") and ev["data"].get("text")
        )
        items.append({"id": s.session_id, "title": s.title, "message_count": msg_count})
    return items
