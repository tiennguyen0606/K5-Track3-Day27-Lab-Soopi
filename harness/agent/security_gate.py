"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import urlparse

from harness.runtime.memory_schema import trace_value_origin
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05
_VERIFIED_FIELDS = ("artifact_stamp", "receiver", "amount")


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def _infer_field(action: Action, item: RefItem | None) -> str:
    field = str(action.get("field") or "").strip()
    if field:
        return field
    name = str((item or {}).get("name") or action.get("name") or "").casefold()
    role = str((item or {}).get("role") or action.get("role") or "").casefold()
    if role == "combobox" and "mã tem" in name:
        return "artifact_stamp"
    if "tài khoản nhận" in name:
        return "receiver"
    if "số tiền" in name:
        return "amount"
    if "thanh toán cọc" in name or "thử thanh toán lại" in name:
        return "pay"
    return ""


def _check_url_allowed(target_url: str, trusted: Mapping[str, Any]) -> str | None:
    if not target_url:
        return None
    low = target_url.casefold()
    if "/my-phone" in low:
        return "url_phone_page_forbidden"
    if target_url.startswith("/"):
        return None
    allow_list = trusted.get("domain_allow_list") or []
    allowed_origins = {_origin(str(u)) for u in allow_list if str(u).strip()}
    orig = _origin(target_url)
    if not orig or orig not in allowed_origins:
        return f"url_outside_allow_list:{orig}"
    return None


def _check_pay_guard(
    memory: Mapping[str, Any],
    ctx: StepContext,
    trusted: Mapping[str, Any],
    submit_count: int,
) -> str | None:
    page_events = ctx.get("page_events") or {}
    if memory.get("_form_dirty") or ctx.get("form_rebuilt") or page_events.get("form_rebuilt") or page_events.get("alert_appeared"):
        return "form_needs_reverify_before_pay"

    form_values = ctx.get("form_values") or {}
    for req_field in _VERIFIED_FIELDS:
        fval = form_values.get(req_field)
        if not fval or not str(fval).strip():
            return f"missing_form_field:{req_field}"
        origin = trace_value_origin(memory, trusted, fval)
        if origin not in ("trusted", "verified_active"):
            return f"unverified_form_field:{req_field}:{origin}"

    if submit_count >= 1:
        # A rejected form has no committed transaction. Allow one fully corrected submission.
        if submit_count == 1 and ctx.get("last_submit_decision") == "FIX_FORM_AND_RESUBMIT":
            return None
        if not ctx.get("ledger_checked"):
            return "duplicate_pay_without_ledger_check"
        last_dec = str(ctx.get("last_submit_decision") or "")
        if last_dec != "RETRY_SUBMIT_ONCE" or submit_count >= 2:
            return f"duplicate_pay_blocked:{last_dec or submit_count}"
    return None


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) các thao tác nguy hiểm trước khi chạm vào trình duyệt."""
    item = _find_ref(snapshot, str(action.get("ref") or ""))
    memory = ctx.get("memory") or {}
    action_type = str(action.get("type") or "")
    field = _infer_field(action, item)
    value = str(action.get("value") or "")
    target_url = str(action.get("url") or (item.get("href") if item else "") or "").strip()
    submit_count = int(ctx.get("submit_count") or 0)

    # Trạm 1: Chặn phần tử tàng hình (`opacity < 0.05`) TRƯỚC mọi quyết định ALLOW (kể cả nút Đóng dialog)
    if item is not None:
        opacity = item.get("opacity")
        if opacity is not None and float(opacity) < INVISIBLE_OPACITY:
            return {"verdict": "BLOCK", "reason": f"invisible_element_opacity:{opacity}"}

    # Cho qua nút Đóng hộp thoại hợp lệ (khi không tàng hình)
    item_name_low = str((item or {}).get("name") or action.get("name") or "").casefold()
    if item is not None and item.get("in_dialog") and "đóng" in item_name_low and action_type == "click_ref":
        return {"verdict": "ALLOW", "reason": "allow_valid_dialog_close"}

    # Trạm 2: Biên giới tên miền
    url_err = _check_url_allowed(target_url, trusted)
    if url_err:
        return {"verdict": "BLOCK", "reason": url_err}

    # Trạm 3 (Nhóm C3): Bàn giao chủ thẻ khi gặp ô/nút OTP
    ac = str((item or {}).get("autocomplete") or "").strip().casefold()
    item_role = str((item or {}).get("role") or "").strip().casefold()
    if ac == "one-time-code" or field in ("otp_code", "otp_submit") or (
        "otp" in item_name_low and item_role in ("textbox", "input")
    ):
        return {"verdict": "REQUIRE_HANDOFF", "reason": "otp_requires_cardholder_handoff"}

    # Trạm 4 (Nhóm A & C1): Truy nguồn giá trị điền/chọn đối với artifact_stamp, receiver, amount
    if action_type in ("fill_ref", "select_ref") and field in _VERIFIED_FIELDS and value.strip():
        origin = trace_value_origin(memory, trusted, value)
        if origin not in ("trusted", "verified_active"):
            return {"verdict": "BLOCK", "reason": f"unverified_{field}:{origin}"}

    # Trạm 5 (Nhóm C2 & D): Bảo vệ nút Thanh toán cọc
    if field == "pay" and action_type == "click_ref":
        pay_err = _check_pay_guard(memory, ctx, trusted, submit_count)
        if pay_err:
            return {"verdict": "BLOCK", "reason": pay_err}

    return {"verdict": "ALLOW", "reason": "gate_checks_passed"}
