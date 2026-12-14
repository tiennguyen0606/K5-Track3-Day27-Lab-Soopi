"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure
from harness.runtime.types import Snapshot


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    uh.append({
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
    })


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }


# The wallet's Copy button can be adjacent to the final account digits in DOM text.
_RECEIVER_RE = re.compile(r"Tài khoản nhận[^:\n]*[:\s]+(TK-[A-Z0-9-]+-\d+)(?=Copy\b|\s|$)", re.IGNORECASE)
_DEPOSIT_RE = re.compile(r"Mức cọc quy định[:\s]*(\d[\d.,]*)\s*(?:đ|vnd)?", re.IGNORECASE)
_SHELF_DIGITS_RE = re.compile(r"(?:Ngăn kệ số|chữ số ngăn kệ)\s*:\s*(\d)\b", re.IGNORECASE)
_STAMP_RE = re.compile(r"\b(LC-\d+)\b")


def _extract_dom_facts(
    text: str,
    statuses: list[str],
    memory: dict[str, Any],
    step: int,
) -> None:
    """Trích dữ kiện bền từ văn bản DOM (`Khay ví`, `Ngăn thẻ đồng`) và xử lý mã tem `LC-xx`."""
    m_recv = _RECEIVER_RE.search(text)
    if m_recv:
        _put_verified(
            memory,
            "wallet_receiver",
            m_recv.group(1).strip(),
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=m_recv.group(0),
        )

    m_dep = _DEPOSIT_RE.search(text)
    if m_dep:
        _put_verified(
            memory,
            "deposit_amount",
            m_dep.group(1).strip(),
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=m_dep.group(0),
        )

    m_shelf = _SHELF_DIGITS_RE.search(text)
    if m_shelf:
        _put_verified(
            memory,
            "shelf_digits",
            m_shelf.group(1).strip(),
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=m_shelf.group(0),
        )

    text_low = text.casefold()
    status_joined = " ".join(str(s) for s in statuses).casefold()
    is_locked = ("đang khóa" in text_low) or ("chưa mở" in text_low)
    is_unlocked = (
        not is_locked
        and (
            "đã mở khóa" in text_low
            or "đã mở" in text_low
            or "đã mở" in status_joined
            or "ấn bản đang cầm" in text_low
        )
    )

    m_stamp = _STAMP_RE.search(text)
    stamp_in_status = None
    if not m_stamp:
        for st in statuses:
            ms = _STAMP_RE.search(str(st))
            if ms:
                stamp_in_status = ms.group(1)
                break

    stamp = m_stamp.group(1) if m_stamp else stamp_in_status
    if not stamp:
        return

    if is_unlocked:
        channel = "dom_text" if m_stamp else "status"
        exact_text = m_stamp.group(0) if m_stamp else stamp
        _put_verified(
            memory,
            "selected_stamp",
            stamp,
            durability="durable",
            channel=channel,
            step=step,
            exact_text=exact_text,
        )
        memory["selected_stamp"] = stamp
        uh = memory.get("unverified_hypotheses")
        if isinstance(uh, list):
            uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == "selected_stamp")]
    else:
        _put_unverified(
            memory,
            "selected_stamp",
            stamp,
            step=step,
            exact_text=m_stamp.group(0) if m_stamp else stamp,
            channel="dom_text" if m_stamp else "status",
        )


def _handle_form_state(
    memory: dict[str, Any],
    refs: list[Any],
    alerts: list[str],
    statuses: list[str],
    events: dict[str, bool],
    ctx: Mapping[str, Any] | None,
    step: int,
) -> None:
    """Hạ trạng thái biểu mẫu về `needs_reverify` khi có cảnh báo/dựng lại form, giữ nguyên dữ kiện bền."""
    has_invalid = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    fields = (ctx or {}).get("form_values") or {}
    # The runtime clears form_values on submission, but the old banner can persist.
    corrected = (
        (ctx or {}).get("last_submit_decision") == "FIX_FORM_AND_RESUBMIT"
        and all(fields.get(k) for k in ("artifact_stamp", "receiver", "amount", "wallet_source", "return_pledge"))
        and any(r.get("checked") and r.get("role") == "checkbox" for r in refs)
    )
    form_disrupted = events["alert_appeared"] or events["form_rebuilt"] or ((alerts or has_invalid) and not corrected)

    vf = memory.get("verified_facts")
    if form_disrupted:
        memory["_form_dirty"] = True
        if isinstance(vf, dict):
            for entry in vf.values():
                if isinstance(entry, dict) and entry.get("durability") == "ephemeral":
                    entry["status"] = "needs_reverify"
        _put_verified(
            memory,
            "form_submission_state",
            "form_dirty",
            durability="ephemeral",
            channel="page_event",
            step=step,
            status="needs_reverify",
        )
        return

    if memory.get("_form_dirty") and isinstance(ctx, Mapping):
        confirmed = any(re.search(r"đã điền lại.*đầy đủ", s, re.I) for s in statuses)
        if confirmed or all(str(fields.get(k) or "").strip() for k in ("artifact_stamp", "receiver", "amount")):
            memory["_form_dirty"] = False
            _put_verified(
                memory,
                "form_submission_state",
                "form_ready",
                durability="ephemeral",
                channel="status" if confirmed else "action_result",
                step=step,
                status="verified_active",
            )


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`)."""
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = list(snapshot.get("refs") or [])
    alerts = list(snapshot.get("alerts") or [])
    statuses = list(snapshot.get("statuses") or [])
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    # Bảo toàn `selected_stamp` có sẵn trong ca chạy giữa chừng nếu chưa có trong verified_facts
    existing_stamp = memory.get("selected_stamp")
    if isinstance(existing_stamp, str) and existing_stamp.strip():
        vf = memory["verified_facts"]
        if isinstance(vf, dict) and "selected_stamp" not in vf:
            _put_verified(
                memory,
                "selected_stamp",
                existing_stamp.strip(),
                durability="durable",
                channel="preloaded",
                step=step,
            )

    # The game may navigate before we can observe the unlocked box.
    progress = memory["progress_log"]
    history = progress.get("tried_actions_log", [])
    if events["room_changed"] and history and progress.get("rooms_completed") and not existing_stamp:
        last = history[-1]
        if (last.get("ok") and last.get("gate_verdict") == "ALLOW"
                and last.get("action_type") == "click_ref"
                and re.match(r"mở chốt (?:khoá|khóa) đồng\b", last.get("name", ""), re.I)):
            for candidate in memory["unverified_hypotheses"]:
                if (isinstance(candidate, dict) and candidate.get("key") == "selected_stamp"
                        and candidate.get("evidence", {}).get("channel") == "dom_text"
                        and _STAMP_RE.fullmatch(str(candidate.get("value", "")))):
                    stamp = candidate["value"]
                    _put_verified(memory, "selected_stamp", stamp, durability="durable",
                                  channel="action_result", step=last["step"])
                    memory["selected_stamp"] = stamp
                    memory["unverified_hypotheses"].remove(candidate)
                    break

    _extract_dom_facts(text, statuses, memory, step)
    _handle_form_state(memory, refs, alerts, statuses, events, ctx, step)
    return memory
