"""ReAct Agent Loop (adapted from @deepseek-ai/dsh-agent-loop).

Fixes applied from code review:
  - Safe JSON parsing for tool call arguments (never leaves orphan tool_calls on bad JSON)
  - Gemini uses x-goog-api-key header (never leaks key in URL query), preserves raw
    parts including `thoughtSignature`, and skips leading assistant welcome bubbles
  - API errors flagged with `is_error=True` so they never pollute LLM context
  - ToolRegistry guard enforces disabled tools at execution time (not just schema hiding)
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import uuid
from typing import Any

from .session import SessionLog
from .system_prompt import SystemPromptRegistry
from .tools import ToolRegistry


def _call_openai_step(
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> dict[str, Any]:
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"

    wire_msgs: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for m in messages:
        role = m["role"]
        if role == "tool":
            wire_msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": m["tool_call_id"],
                    "content": m["content"],
                }
            )
        elif role == "assistant" and m.get("tool_calls"):
            wire_msgs.append(
                {
                    "role": "assistant",
                    "content": m.get("content") or "",
                    "tool_calls": m["tool_calls"],
                }
            )
        else:
            wire_msgs.append({"role": role, "content": m.get("content", "")})

    payload: dict[str, Any] = {
        "model": model,
        "messages": wire_msgs,
        "temperature": 0.4,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    msg = data["choices"][0]["message"]
    return {
        "text": msg.get("content") or "",
        "tool_calls": msg.get("tool_calls") or [],
        "gemini_parts": None,
    }


def _call_gemini_step(
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    tool_decls: list[dict[str, Any]],
) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    # Gemini requires contents to start with a 'user' turn (drop leading assistant welcome)
    contents: list[dict[str, Any]] = []
    started = False
    for m in messages:
        role = m["role"]
        if not started and role != "user":
            continue
        started = True
        if role == "user":
            contents.append({"role": "user", "parts": [{"text": m.get("content", "")}]})
        elif role == "assistant":
            if m.get("gemini_parts"):
                contents.append({"role": "model", "parts": m["gemini_parts"]})
            else:
                parts: list[dict[str, Any]] = []
                if m.get("content"):
                    parts.append({"text": m["content"]})
                for tc in m.get("tool_calls", []):
                    fn = tc["function"]
                    try:
                        args = json.loads(fn["arguments"]) if isinstance(fn["arguments"], str) else fn["arguments"]
                    except Exception:
                        args = {}
                    parts.append({"functionCall": {"name": fn["name"], "args": args}})
                if parts:
                    contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            try:
                parsed = json.loads(m["content"])
                resp_obj = parsed if isinstance(parsed, dict) else {"result": parsed}
            except Exception:
                resp_obj = {"result": m["content"]}
            contents.append(
                {
                    "role": "user",
                    "parts": [{"functionResponse": {"name": m["name"], "response": resp_obj}}],
                }
            )

    payload: dict[str, Any] = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.4},
    }
    if tool_decls:
        payload["tools"] = [{"functionDeclarations": tool_decls}]

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    raw_parts = data["candidates"][0]["content"].get("parts", [])
    text_chunks: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for p in raw_parts:
        if "text" in p and not p.get("thought"):
            text_chunks.append(p["text"])
        elif "functionCall" in p:
            fc = p["functionCall"]
            tool_calls.append(
                {
                    "id": f"call_{uuid.uuid4().hex[:8]}",
                    "type": "function",
                    "function": {
                        "name": fc["name"],
                        "arguments": json.dumps(fc.get("args", {}), ensure_ascii=False),
                    },
                }
            )
    return {
        "text": "".join(text_chunks),
        "tool_calls": tool_calls,
        "gemini_parts": raw_parts,  # preserves thoughtSignature!
    }


class ReactLoopAgent:
    def __init__(
        self,
        prompt_registry: SystemPromptRegistry,
        tool_registry: ToolRegistry,
        max_steps: int = 5,
    ) -> None:
        self.prompt_registry = prompt_registry
        self.tool_registry = tool_registry
        self.max_steps = max_steps

        # Register real monotonic guard enforcing ctx_enabled permissions
        self.tool_registry.add_guard(self._permission_guard)

    @staticmethod
    def _allowed_tools_for_ctx(app_ctx: dict[str, Any]) -> set[str]:
        ctx_flags = app_ctx.get("ctx_enabled") or {}
        allowed = {"lookup_word_phonemes", "add_or_update_mistake", "mark_mistake_mastered"}
        if ctx_flags.get("draft", True):
            allowed.add("read_draft")
        if ctx_flags.get("result", True):
            allowed.add("read_latest_result")
        if ctx_flags.get("mistakes", True):
            allowed.add("read_mistakes")
        if ctx_flags.get("settings", True):
            allowed.add("get_app_settings")
        return allowed

    def _permission_guard(self, tool, args: dict[str, Any], app_ctx: dict[str, Any]) -> str | None:
        allowed = self._allowed_tools_for_ctx(app_ctx)
        if tool.name not in allowed:
            return f"用户已在界面上暂停授权工具 {tool.name}"
        return None

    def run_turn(
        self,
        session: SessionLog,
        user_text: str,
        app_ctx: dict[str, Any],
        api_cfg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if user_text.strip().lower() == "/compact":
            res = session.compact_now(keep_recent_turns=2)
            reply = (
                f"🗜️ 已完成增量会话压缩：合并了早期 {res['compacted_count']} 条消息，保留最近 2 轮完整上下文。"
                if res.get("compacted")
                else f"ℹ️ {res.get('reason', '暂无需压缩')}"
            )
            return {
                "reply": reply,
                "tools_used": [],
                "system_prompt": self.prompt_registry.assemble(app_ctx),
                "compacted": res.get("compacted", False),
            }

        session.append("turn/start", {"session_id": session.session_id})
        session.append("user/message", {"text": user_text})

        user_msg_count = sum(1 for ev in session.events if ev["type"] == "user/message")
        if user_msg_count == 1 and session.title.startswith("新对话"):
            session.append("session/renamed", {"title": user_text.strip()[:14]})

        system_prompt = self.prompt_registry.assemble(app_ctx)
        cfg = api_cfg or {}
        api_key = (cfg.get("api_key") or "").strip()

        if not api_key:
            return self._run_offline_demo_turn(session, user_text, app_ctx, system_prompt)

        provider = cfg.get("provider", "openai")
        model = (cfg.get("model") or ("gemini-2.5-flash" if provider == "gemini" else "gpt-4o-mini")).strip()
        base_url = (cfg.get("base_url") or "https://api.openai.com/v1").strip()

        allowed_tools = self._allowed_tools_for_ctx(app_ctx)
        tools_used: list[dict[str, Any]] = []

        for step in range(self.max_steps):
            surface = session.derive_surface_messages()
            try:
                if provider == "gemini":
                    decls = self.tool_registry.to_gemini_declarations(allowed_tools)
                    step_res = _call_gemini_step(api_key, model, system_prompt, surface, decls)
                else:
                    schemas = self.tool_registry.to_openai_schemas(allowed_tools)
                    step_res = _call_openai_step(base_url, api_key, model, system_prompt, surface, schemas)
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")[:320]
                reply = f"⚠️ API 请求失败 (HTTP {e.code})：{err_body}"
                session.append("assistant/message", {"text": reply, "meta": "API 错误", "is_error": True})
                session.append("turn/end", {"ok": False})
                return {"reply": reply, "tools_used": tools_used, "system_prompt": system_prompt}
            except Exception as e:
                reply = f"⚠️ API 调用异常：{e}"
                session.append("assistant/message", {"text": reply, "meta": "API 异常", "is_error": True})
                session.append("turn/end", {"ok": False})
                return {"reply": reply, "tools_used": tools_used, "system_prompt": system_prompt}

            tool_calls = step_res.get("tool_calls") or []
            if tool_calls:
                ev_data: dict[str, Any] = {"text": step_res.get("text", ""), "tool_calls": tool_calls}
                if step_res.get("gemini_parts"):
                    ev_data["gemini_parts"] = step_res["gemini_parts"]
                session.append("assistant/message", ev_data)

                for tc in tool_calls:
                    fn = tc["function"]
                    name = fn["name"]
                    raw_args = fn.get("arguments", "{}")
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                        if not isinstance(args, dict):
                            raise ValueError("Tool arguments must be a JSON object")
                    except Exception as parse_err:
                        err_json = json.dumps({"error": f"Invalid JSON arguments: {parse_err}"}, ensure_ascii=False)
                        session.append(
                            "tool/result",
                            {"call_id": tc["id"], "name": name, "args": {}, "ok": False, "content": err_json},
                        )
                        tools_used.append({"name": name, "args": {}, "ok": False, "preview": err_json[:120]})
                        continue

                    outcome = self.tool_registry.execute(tc["id"], name, args, app_ctx)
                    model_text = outcome.to_model_text()
                    session.append(
                        "tool/result",
                        {
                            "call_id": tc["id"],
                            "name": name,
                            "args": args,
                            "ok": outcome.ok,
                            "content": model_text,
                        },
                    )
                    tools_used.append(
                        {"name": name, "args": args, "ok": outcome.ok, "preview": model_text[:120]}
                    )
                continue

            final_text = step_res.get("text") or "（模型未返回内容）"
            meta = f"🟢 {model} · Harness {step + 1} 步 · 调用 {len(tools_used)} 个工具"
            session.append("assistant/message", {"text": final_text, "meta": meta})
            session.append("turn/end", {"ok": True})
            return {"reply": final_text, "tools_used": tools_used, "system_prompt": system_prompt}

        fallback = "已达到单轮最大工具调用步数上限，请细化你的问题。"
        session.append("assistant/message", {"text": fallback, "meta": "max_steps", "is_error": True})
        session.append("turn/end", {"ok": False})
        return {"reply": fallback, "tools_used": tools_used, "system_prompt": system_prompt}

    def _run_offline_demo_turn(
        self,
        session: SessionLog,
        user_text: str,
        app_ctx: dict[str, Any],
        system_prompt: str,
    ) -> dict[str, Any]:
        """Offline demonstration mode executing real App tools when no API key is configured."""
        tools_used: list[dict[str, Any]] = []

        def _invoke(name: str, args: dict[str, Any]) -> Any:
            cid = f"local_{uuid.uuid4().hex[:6]}"
            outcome = self.tool_registry.execute(cid, name, args, app_ctx)
            txt = outcome.to_model_text()
            session.append(
                "tool/result",
                {"call_id": cid, "name": name, "args": args, "ok": outcome.ok, "content": txt},
            )
            tools_used.append({"name": name, "args": args, "ok": outcome.ok, "preview": txt[:120]})
            return outcome.output if outcome.ok else None

        eng_words = re.findall(r"\b[A-Za-z]{2,}(?:'[A-Za-z]+)?\b", user_text)
        lookup_res = _invoke("lookup_word_phonemes", {"word": eng_words[0]}) if (eng_words and re.search(r"怎么读|音标|发音|读音|查", user_text)) else None
        mistakes_res = _invoke("read_mistakes", {"top_k": 5}) if re.search(r"错|练|顺口溜|薄弱|总结|θ|ɹ|ɾ", user_text) else None
        draft_res = _invoke("read_draft", {}) if re.search(r"定稿|难点|预测|文章|句子", user_text) else None
        latest_res = _invoke("read_latest_result", {}) if re.search(r"刚才|这次|纠音|结果|错音", user_text) else None

        if not tools_used:
            mistakes_res = _invoke("read_mistakes", {"top_k": 3})
            latest_res = _invoke("read_latest_result", {})

        lines: list[str] = []
        if lookup_res:
            lines.append(
                f"📖 本地 CMUdict 查词结果：**{lookup_res['word']}**\n"
                f"• 教学美音 IPA：/{lookup_res['ipa']}/\n"
                f"• ARPAbet：{lookup_res['arpa']}\n"
                f"• Flap-T 闪音：{'有' if lookup_res['has_flap_t'] else '无'} | 弱读功能词：{'是' if lookup_res['is_function_word'] else '否'}"
            )
        if draft_res:
            sents = draft_res.get("sentences", [])
            lines.append(f"📄 已读取当前定稿（共 {len(sents)} 句，正在练第 {draft_res.get('current_index', 0)+1} 句）。")
        if latest_res and latest_res.get("has_result"):
            lines.append(f"✨ 最近一次实测结果（{latest_res.get('mode')}，{latest_res.get('score')}分）：`{latest_res.get('payload')}`。")
        if mistakes_res and mistakes_res.get("mistakes"):
            top_list = mistakes_res["mistakes"]
            top_str = "、".join(f"{m['pattern']}({m['count']}次)" for m in top_list[:3])
            lines.append(f"📌 错题本高频项：{top_str}（例词：{', '.join(top_list[0].get('examples', [])[:3])}）。")

        if not lines:
            lines.append("当前为离线演示模式。去「设置」填入 API Key 后即可启用真实大模型多步推理。")

        reply = "\n\n".join(lines)
        meta = f"⚙️ 离线演示模式（已执行 {len(tools_used)} 个真实工具）"
        session.append("assistant/message", {"text": reply, "meta": meta})
        session.append("turn/end", {"ok": True})
        return {"reply": reply, "tools_used": tools_used, "system_prompt": system_prompt}
