"""Typed Tool Registry & Guarded Execution Pipeline (adapted from @deepseek-ai/dsh-tools).

Pipeline per tool call:
  1. Schema lookup & basic argument validation
  2. Monotonic pre-execute guards (any denial rejects the call)
  3. Execute tool body
  4. Return structured ToolCallOutcome (never crashes the turn on normal tool error)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema object properties
    required: tuple[str, ...]
    execute: Callable[[dict[str, Any], dict[str, Any]], Any]
    parallel_safe: bool = True


@dataclass
class ToolCallOutcome:
    call_id: str
    name: str
    args: dict[str, Any]
    ok: bool
    output: Any
    error: str | None = None

    def to_model_text(self) -> str:
        if not self.ok:
            return json.dumps({"error": self.error}, ensure_ascii=False)
        if isinstance(self.output, str):
            return self.output
        return json.dumps(self.output, ensure_ascii=False)


GuardFn = Callable[[ToolDefinition, dict[str, Any], dict[str, Any]], str | None]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._guards: list[GuardFn] = []

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def add_guard(self, guard: GuardFn) -> None:
        self._guards.append(guard)

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def list_names(self) -> list[str]:
        return list(self._tools.keys())

    def to_openai_schemas(self, allowed: set[str] | None = None) -> list[dict[str, Any]]:
        schemas = []
        for tool in self._tools.values():
            if allowed is not None and tool.name not in allowed:
                continue
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": {
                            "type": "object",
                            "properties": tool.parameters,
                            "required": list(tool.required),
                        },
                    },
                }
            )
        return schemas

    def to_gemini_declarations(self, allowed: set[str] | None = None) -> list[dict[str, Any]]:
        decls = []
        for tool in self._tools.values():
            if allowed is not None and tool.name not in allowed:
                continue
            decls.append(
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": {
                        "type": "object",
                        "properties": tool.parameters,
                        "required": list(tool.required),
                    },
                }
            )
        return decls

    def execute(
        self,
        call_id: str,
        name: str,
        args: dict[str, Any],
        app_ctx: dict[str, Any],
    ) -> ToolCallOutcome:
        tool = self._tools.get(name)
        if tool is None:
            return ToolCallOutcome(call_id, name, args, ok=False, output=None, error=f"Unknown tool: {name}")

        for req_key in tool.required:
            if req_key not in args:
                return ToolCallOutcome(
                    call_id, name, args, ok=False, output=None, error=f"Missing required argument: {req_key}"
                )

        # Monotonic pre-execute guards
        for guard in self._guards:
            denial = guard(tool, args, app_ctx)
            if denial:
                return ToolCallOutcome(call_id, name, args, ok=False, output=None, error=f"Denied: {denial}")

        try:
            result = tool.execute(args, app_ctx)
            return ToolCallOutcome(call_id, name, args, ok=True, output=result)
        except Exception as exc:
            return ToolCallOutcome(call_id, name, args, ok=False, output=None, error=str(exc))
