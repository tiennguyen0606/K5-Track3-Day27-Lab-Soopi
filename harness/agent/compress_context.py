"""Compact the runtime's JSON blocks without rewriting page text or form values."""
from __future__ import annotations

import json
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_LIMIT = 60_000


def _compact(text: str, marker: str) -> str:
    before, sep, rest = text.partition(marker)
    if not sep:
        return text
    # The unverified block starts with a mandatory warning, not JSON.
    if marker == "<unverified_hypotheses>\n":
        warning, newline, rest = rest.partition("\n")
        sep += warning + newline
    try:
        data, end = json.JSONDecoder().raw_decode(rest)
    except ValueError:
        return text
    if marker == "<progress_log>\n" and isinstance(data, dict):
        history = data.get("tried_actions_log")
        if isinstance(history, list) and len(history) > 6 and all(isinstance(a, dict) for a in history):
            # Retain room transitions and two older errors in their original order.
            older = history[:-6]
            failures = [i for i, a in enumerate(older)
                        if a.get("ok") is False or a.get("gate_verdict") == "BLOCK"]
            data["tried_actions_log"] = [
                a for i, a in enumerate(older)
                if i in failures[-2:] or a.get("room") != history[i + 1].get("room")
            ] + history[-6:]
    packed = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return before + sep + packed + rest[end:]


def compress_context(
    snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext, default_prompt: str,
) -> str:
    text = default_prompt.strip() or "Chờ quan sát mới, chưa đủ dữ liệu."
    for tag in ("delegation", "progress_log", "verified_facts", "unverified_hypotheses", "route_and_tools"):
        text = _compact(text, f"<{tag}>\n")
    text = _compact(text, "\ninteractive_refs:\n")
    if len(text) <= _LIMIT:
        return text

    # Drop oversized page prose first. Preserve both the delegation and trailing refs.
    head, start, body = text.partition("\nvisible_text:\n")
    prose, stop, tail = body.rpartition("\ninteractive_refs:\n")
    notice = "\n[… thiếu dữ liệu, không đoán trường bị cắt …]\n"
    if start and stop:
        space = _LIMIT - len(head + start + notice + stop + tail)
        if space >= 0:
            return head + start + prose[:space] + notice + stop + tail
    space = _LIMIT - len(notice)
    return text[:space // 2] + notice + text[-(space - space // 2):]
