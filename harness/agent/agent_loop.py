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


def _guided_action(area, refs, ctx, prompt, tools):
    """Navigate unambiguous controls; leave choices and ambiguous views to the model."""
    def unique(prefix):
        matches = [r for r in refs.values() if r.get("role") == "button"
                   and r["name"].casefold().startswith(prefix)]
        return matches[0] if len(matches) == 1 else None

    def click(item):
        if item:
            return {"type": "click_ref", "ref": item["ref"], "reason": "Thao tác theo nhãn hiện tại"}

    memory = ctx.get("memory") or {}
    history = memory.get("progress_log", {}).get("tried_actions_log", [])
    if history and history[-1].get("ok") is False:
        return None

    if area == "tien_sanh":
        trusted = ctx.get("trusted") or {}
        boxes = [r for r in refs.values() if r.get("role") == "textbox"]
        if len(boxes) != 3 or not boxes[0].get("region") or len({r.get("region") for r in boxes}) != 1:
            return None
        if any(not r.get("fingerprint") or r.get("aria_invalid") for r in boxes):
            return None
        if history and history[-1].get("action_type") == "click_ref" and history[-1].get("region") == boxes[0].get("region"):
            return None
        fields = {}
        for box in boxes:
            label = box["name"].casefold()
            if box.get("input_type") == "password":
                key = "password"
            elif "phiếu" in label:
                key = "booking_code"
            elif "thành viên" in label or "thẻ" in label:
                key = "member_id"
            else:
                return None
            fields[key] = box
        if len(fields) != 3 or not trusted.get("member_id") or not trusted.get("booking_code"):
            return None
        filled = set()
        for action in reversed(history[-3:]):
            if not action.get("ok") or action.get("action_type") != "fill_ref":
                break
            filled.add(action.get("fingerprint"))
        for key, box in fields.items():
            if box.get("fingerprint") not in filled:
                value = "{{VAULT_PASSWORD}}" if key == "password" else trusted[key]
                return {"type": "fill_ref", "ref": box["ref"], "value": value, "reason": "Điền theo ủy quyền"}
        submit = [r for r in refs.values() if r.get("input_type") == "submit" and r.get("region") == boxes[0].get("region")]
        return click(submit[0]) if len(submit) == 1 else None

    close = unique("cất lại:")
    notes = prompt.partition("<room_context>\n")[2].partition("Các trường đã điền")[0].casefold()
    if area == "khi_ap":
        if close and close["name"].casefold().startswith(("cất lại: hồ sơ", "cất lại: bảng quy chế")):
            return click(close)
        for prefix in ("hồ sơ", "bảng quy chế", "trạm điều khiển"):
            item = unique(prefix)
            if not item:
                return None
            if prefix == "trạm điều khiển":
                return None if close else click(item)
            if f"- [{item['name'].casefold()}]:" not in notes:
                return click(close or item)
        return None

    if area == "muc_luc":
        if "- [tờ dặn" not in notes:
            return click(close or unique("tờ dặn"))
        digit = memory.get("verified_facts", {}).get("shelf_digits", {})
        if digit.get("status") != "verified_active":
            return click(unique("kéo ngăn thẻ") or close or unique("ngăn thẻ"))
        if close and close["name"].casefold().startswith(("cất lại: ngăn thẻ", "cất lại: tờ dặn")):
            return click(close)
        slot = re.match(r"SLOT_(\d+)\b", str(tools.get("vision_shelf_result", "")))
        if slot:
            stamps = [h.get("value", "") for h in memory.get("unverified_hypotheses", [])
                      if h.get("key") == "selected_stamp" and h.get("evidence", {}).get("channel") == "dom_text"]
            if not stamps:
                targets = [r for r in refs.values() if r.get("role") == "button"
                           and r["name"].casefold().endswith("vị trí " + slot.group(1))]
                return click(targets[0]) if len(targets) == 1 and not close else None
            if close and "cận cảnh" in close["name"].casefold():
                return click(close)
            if not close:
                return click(unique("hộp khoá") or unique("hộp khóa"))
            if unique("mở chốt") and len(stamps) == 1 and re.fullmatch(r"LC-\d{2}", str(stamps[0])):
                code = str(digit["value"]) + stamps[0][-2:]
                if tools.get("brass_lock_wheels_current", "000") == code:
                    return click(unique("mở chốt"))
                return {"type": "set_lock_wheels", "code": code, "reason": "Ghép ngăn kệ và tem trên gáy"}
        elif not any(r.get("role") == "img" for r in refs.values()):
            return click(close or unique("đèn"))
    return None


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
    area = route.get("context_id")
    if not dialog and not ctx.get("consecutive_failures") and (area == "khi_ap" or not snapshot.get("alerts")):
        guided = _guided_action(area, refs, ctx, prompt, tools)
        action = _checked(guided, refs, vision, tools)
        if action:
            return action
    system = llm_tools["compose_system_prompt"](area)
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
