"""Ordered System Prompt Assembly Pipeline (adapted from @deepseek-ai/dsh-system-prompt).

Sections are sorted ascending by (order, name). Supports {{variable}} interpolation
and runtime context injection while keeping core guardrails immutable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

SectionText = str | Callable[[dict[str, Any]], str]
VarProvider = Callable[[dict[str, Any]], str]

_VAR_RE = re.compile(r"\{\{(\w+)\}\}")


@dataclass
class PromptSection:
    name: str
    order: int
    text: SectionText
    interpolate: bool = True


class SystemPromptRegistry:
    def __init__(self) -> None:
        self._sections: dict[str, PromptSection] = {}
        self._variables: dict[str, VarProvider] = {}

    def register_section(
        self,
        name: str,
        order: int,
        text: SectionText,
        *,
        interpolate: bool = True,
    ) -> None:
        self._sections[name] = PromptSection(
            name=name, order=order, text=text, interpolate=interpolate
        )

    def register_variable(self, name: str, provider: VarProvider) -> None:
        self._variables[name] = provider

    def assemble(self, ctx: dict[str, Any]) -> str:
        resolved_vars: dict[str, str] = {}
        for k, fn in self._variables.items():
            resolved_vars[k] = str(fn(ctx))

        ordered = sorted(self._sections.values(), key=lambda s: (s.order, s.name))
        rendered_parts: list[str] = []

        for sec in ordered:
            raw = sec.text(ctx) if callable(sec.text) else sec.text
            if not raw or not raw.strip():
                continue
            if sec.interpolate:
                def _sub(match: re.Match[str]) -> str:
                    key = match.group(1)
                    if key not in resolved_vars:
                        raise KeyError(f"Unresolved prompt variable '{{{{{key}}}}}' in section '{sec.name}'")
                    return resolved_vars[key]

                raw = _VAR_RE.sub(_sub, raw)
            rendered_parts.append(raw.strip())

        return "\n\n".join(rendered_parts)
