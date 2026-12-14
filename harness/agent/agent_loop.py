"""One metered plan, with a single correction for invalid actions."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext


def _checked(plan: Any, refs: dict, vision: bool, tools: dict) -> dict | None:
    if not isinstance(plan, Mapping):
        return None
    kind = plan.get("type")
    reason = str(plan.get("reason") or "")[:160]
    action = {"type": kind, "reason": reason}
    if kind in ("wait", "done"):
        return action
    if kind == "set_lock_wheels":
        code = str(plan.get("code", ""))
        return dict(action, code=code) if re.fullmatch(r"[0-9]{3}", code) else None
    if kind == "visual_triage_shelf":
        query = plan.get("query")
        if vision and tools.get("visual_triage_shelf_available") and isinstance(query, str) and query.strip():
            return dict(action, query=query)
        return None
    if kind not in ("click_ref", "fill_ref", "select_ref", "check_ref"):
        return None
    item = refs.get(str(plan.get("ref", "")))
    if not item or any(plan.get(k) and plan[k] != item.get(k) for k in ("name", "role", "region")):
        return None
    role = item.get("role")
    if role == "img" or (kind == "check_ref" and role != "checkbox"):
        return None
    if kind == "select_ref" and role != "combobox":
        return None
    if kind == "fill_ref" and role not in ("textbox", "spinbutton", "combobox"):
        return None
    position = re.search(r"vị trí\s+(\d+)$", item.get("name", ""), re.I)
    if vision and position:
        slot = re.match(r"SLOT_(\d+)\b", str(tools.get("vision_shelf_result", "")))
        if not slot or position.group(1) != slot.group(1):
            return None
    action.update({k: item.get(k, "") for k in ("ref", "name", "role", "region")})
    if item.get("input_type") == "password" and kind != "fill_ref":
        return None
    if kind in ("fill_ref", "select_ref"):
        value = plan.get("value")
        if item.get("input_type") == "password":
            value = "{{VAULT_PASSWORD}}"
            action["reason"] = "Dùng mật khẩu qua Vault"
        elif value == "{{VAULT_PASSWORD}}":
            return None
        if not isinstance(value, str) or not value.strip():
            return None
        action["value"] = value
    return action


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    visible = [r for r in snapshot.get("refs", []) if r.get("opacity", 1) >= 0.05]
    dialog = [r for r in visible if r.get("in_dialog")]
    refs = {r["ref"]: r for r in dialog or visible if r.get("ref")}
    for ref, item in refs.items():
        if item.get("autocomplete") == "one-time-code":
            return {"type": "request_handoff", "ref": ref, "reason": "Chủ thẻ xác thực"}

    prompt = str(ctx.get("compressed_prompt") or "")
    vision = bool(route.get("use_visual_decision"))
    tools = {}
    if vision:
        # Read only the structured route block, before untrusted page content.
        block = prompt.partition("<route_and_tools>\n")[2].partition("\n</route_and_tools>")[0]
        if block:
            try:
                data = json.loads(block)
                if isinstance(data, dict):
                    tools = data
            except ValueError:
                pass
    system = llm_tools["compose_system_prompt"](route.get("context_id"))
    recent = (ctx.get("memory") or {}).get("progress_log", {}).get("tried_actions_log", [])[-2:]
    blocked = None
    if len(recent) == 2 and all(a.get("gate_verdict") == "BLOCK" for a in recent):
        if recent[0].get("fingerprint") == recent[1].get("fingerprint"):
            blocked = recent[0].get("fingerprint")
    for suffix in ("", "\nChọn lại theo lỗi gần nhất, đúng ref và vùng. Không lặp thao tác bị chặn. Nếu thiếu bằng chứng, wait."):
        response = llm_tools["call_chat"](
            system_prompt=system,
            user_text=prompt + suffix,
            model=str(route.get("model") or ""),
            reasoning_effort=str(route.get("reasoning_effort") or "default"),
            max_output_tokens=route.get("max_output_tokens"),
            temperature=route.get("temperature"),
            send_image=bool(route.get("send_image") and not vision),
        )
        parsed = response.get("parsed") if isinstance(response, Mapping) else None
        action = _checked(parsed, refs, vision, tools)
        if action and blocked and action["type"] == "click_ref" and refs[action["ref"]].get("fingerprint") == blocked:
            continue
        if action:
            return action
    if blocked:
        return {"type": "done", "reason": "Dừng sau hai lần chặn và không tìm được hành động thay thế"}
    return {"type": "wait", "reason": "Cần quan sát lại vì hành động không khớp giao diện"}
