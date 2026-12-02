"""Compact Diff Payload & Cloud LLM Explanation Prompt Builder.

Only a few dozen characters of structured diff text are sent to the cloud LLM.
The LLM does NOT judge correctness; it translates phoneme diffs into clear
articulatory coaching (tongue position, voicing, aspiration, lip rounding).
"""

from __future__ import annotations

from .aligner import AlignmentResult


def build_compact_diff(result: AlignmentResult) -> str:
    """Build a minimal text diff (typically 20–120 chars) for the cloud LLM."""
    parts: list[str] = []
    for wr in result.words:
        word_events: list[str] = []
        for it in wr.items:
            if it.op == "substitution":
                word_events.append(f"{it.target_expected}->{''.join(it.recognized)}")
            elif it.op == "deletion":
                word_events.append(f"漏{it.target_expected}")
            elif it.op == "insertion":
                word_events.append(f"多{''.join(it.recognized)}")

        # Include positive/stylistic tags (weak form, flap t)
        tags = []
        if wr.is_function_word and wr.chosen_variant_tag in ("weak", "strong"):
            tags.append("弱读" if wr.chosen_variant_tag == "weak" else "强读")
        for it in wr.items:
            if it.tag == "flap_t":
                tags.append("flap_t")
            elif it.tag == "full_t":
                tags.append("清晰t")

        if word_events or tags:
            tag_str = f"({','.join(tags)})" if tags else ""
            err_str = ";".join(word_events)
            if err_str and tag_str:
                parts.append(f"{wr.word}:{err_str}{tag_str}")
            elif err_str:
                parts.append(f"{wr.word}:{err_str}")
            else:
                parts.append(f"{wr.word}{tag_str}")

    return " | ".join(parts) if parts else "ALL_OK"


def build_llm_prompt(result: AlignmentResult) -> str:
    """Create the prompt sent to the cloud LLM (no audio, no judging)."""
    compact = build_compact_diff(result)
    return (
        "你是美式英语发音教练。下面是本地音素比对器已经判定好的差异摘要，"
        "请不要重新判断对错，只把这些差异翻译成通俗易懂的口腔动作讲解（舌位、唇形、清浊、送气），"
        "并对弱读/flap t 给予简短鼓励或提示。\n\n"
        f"原句：{result.text}\n"
        f"比对结果：{compact}\n"
    )
