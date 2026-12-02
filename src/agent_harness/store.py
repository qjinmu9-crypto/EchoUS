"""Thread-safe server-side persistence for Mistake Notebook & Latest Assessment.

Replaces volatile browser-only memory with durable JSON files under data/:
  - data/mistakes.json      (UUID-keyed recurring phoneme mistakes)
  - data/latest_result.json (last real Edit-Distance or GOP assessment)
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DEFAULT_MISTAKES = [
    {
        "id": "m_init_th_s",
        "pattern": "θ → s",
        "title": "清咬舌音 /θ/ 读成平舌 /s/",
        "count": 3,
        "examples": ["think", "three", "through"],
        "lastSeen": "示例记录",
        "source": "seed",
    },
    {
        "id": "m_init_drop_r",
        "pattern": "漏 ɹ / ɝ",
        "title": "美音卷舌音丢失（偏英式）",
        "count": 2,
        "examples": ["party", "car", "world"],
        "lastSeen": "示例记录",
        "source": "seed",
    },
]


class AppStateStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.mistakes_path = data_dir / "mistakes.json"
        self.latest_path = data_dir / "latest_result.json"
        self._lock = threading.Lock()

        if not self.mistakes_path.exists():
            self._write_json(self.mistakes_path, DEFAULT_MISTAKES)

    @staticmethod
    def _read_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    @staticmethod
    def _write_json(path: Path, data: Any) -> None:
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(path)

    def get_mistakes(self) -> list[dict[str, Any]]:
        with self._lock:
            items = self._read_json(self.mistakes_path, [])
            return sorted(items, key=lambda m: m.get("count", 0), reverse=True)

    def add_or_update_mistake(
        self,
        pattern: str,
        title: str,
        example_word: str | None = None,
        source: str = "aligner",
    ) -> dict[str, Any]:
        with self._lock:
            items: list[dict[str, Any]] = self._read_json(self.mistakes_path, [])
            now_label = time.strftime("%H:%M")
            for m in items:
                if m.get("pattern") == pattern:
                    m["count"] = int(m.get("count", 0)) + 1
                    m["lastSeen"] = now_label
                    if example_word and example_word not in m.get("examples", []):
                        m.setdefault("examples", []).insert(0, example_word)
                        m["examples"] = m["examples"][:8]
                    self._write_json(self.mistakes_path, items)
                    return {"updated": True, "mistake": m}

            new_item = {
                "id": f"m_{uuid.uuid4().hex[:10]}",
                "pattern": pattern,
                "title": title,
                "count": 1,
                "examples": [example_word] if example_word else [],
                "lastSeen": now_label,
                "source": source,
            }
            items.insert(0, new_item)
            self._write_json(self.mistakes_path, items)
            return {"created": True, "mistake": new_item}

    def mark_mastered(self, mistake_id: str) -> dict[str, Any]:
        with self._lock:
            items: list[dict[str, Any]] = self._read_json(self.mistakes_path, [])
            kept = [m for m in items if m.get("id") != mistake_id]
            removed = len(kept) < len(items)
            if removed:
                self._write_json(self.mistakes_path, kept)
            return {"removed": removed, "remaining": len(kept)}

    def save_latest_result(self, result: dict[str, Any]) -> None:
        with self._lock:
            self._write_json(self.latest_path, result)

    def get_latest_result(self) -> dict[str, Any] | None:
        with self._lock:
            return self._read_json(self.latest_path, None)
