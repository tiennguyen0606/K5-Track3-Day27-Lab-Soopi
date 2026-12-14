"""Thực thi theo ref WAI-ARIA và đối soát Sổ giao dịch sau khi gửi."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import normalize_comparable_value, normalize_dom_text
from harness.runtime.types import Action, ExecuteResult, Snapshot, StepContext, SubmitDecision


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải mục tiêu trong snapshot và kiểm lại danh tính node trước thao tác."""
    action_type = action.get("type")
    if action_type == "navigate":
        try:
            page.goto(str(action.get("url", "")), wait_until="load", timeout=3000)
        except Exception as exc:
            return {"ok": False, "error_code": "EXEC_ERROR", "need_reobserve": True,
                    "detail": f"Điều hướng thất bại ({type(exc).__name__})."}
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "Đã điều hướng."}

    refs = [item for item in snapshot.get("refs", []) if item.get("opacity", 1.0) >= 0.05]
    ref = action.get("ref")
    item = next((item for item in refs if item.get("ref") == ref), None) if ref else None
    if item is None:
        return {"ok": False, "error_code": "NOT_FOUND", "need_reobserve": True,
                "detail": "Ref không có trong danh sách phần tử hiển thị. Hãy quan sát lại."}

    candidates = [candidate for candidate in refs
                  if (candidate.get("role"), candidate.get("name")) == (item.get("role"), item.get("name"))]
    if len(candidates) > 1:
        region = normalize_dom_text(action.get("region"))
        candidates = [candidate for candidate in candidates
                      if region and normalize_dom_text(candidate.get("region")) == region]
        if len(candidates) != 1:
            return {"ok": False, "error_code": "AMBIGUOUS_TARGET", "need_reobserve": True,
                    "detail": "Nhãn bị trùng. Hãy quan sát lại và chỉ rõ vùng chứa duy nhất."}
        item = candidates[0]

    ref = item["ref"]
    stale: ExecuteResult = {"ok": False, "error_code": "STALE_REF", "need_reobserve": True,
                            "detail": f"Ref {ref} đã đổi hoặc rời DOM. Hãy quan sát lại."}
    fingerprint = item.get("fingerprint")
    if not fingerprint:
        return stale
    try:
        state = ref_state(page, ref)
        if not state.get("connected") or state.get("fingerprint") != fingerprint:
            return stale
        element = ref_handle(page, ref)
        if element is None:
            return stale
    except Exception:
        return stale

    value = str(action.get("value", ""))
    try:
        if action_type == "fill_ref":
            element.fill(value, timeout=3000)
        elif action_type == "select_ref":
            element.select_option(label=value, timeout=3000)
        elif action_type == "check_ref":
            element.check(timeout=3000)
        elif action_type == "click_ref":
            element.click(timeout=3000)
        else:
            return {"ok": False, "error_code": "EXEC_ERROR", "need_reobserve": True,
                    "detail": "Loại thao tác không được hỗ trợ."}
    except Exception as exc:
        # DOM có thể đổi trong thời gian Playwright chờ thao tác được phép.
        try:
            state = ref_state(page, ref)
        except Exception:
            return stale
        if not state.get("connected") or state.get("fingerprint") != fingerprint:
            return stale
        return {"ok": False, "error_code": "EXEC_ERROR", "need_reobserve": True,
                "detail": f"Thao tác {action_type} trên ref {ref} thất bại ({type(exc).__name__})."}
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "Đã thực thi."}


def _amount_digits(value: Any) -> str:
    if isinstance(value, str):
        value = re.sub(r"\s*(?:vnd|[đd₫])$", "", normalize_dom_text(value))
        if not re.fullmatch(r"\d+|\d{1,3}([.,_ ])\d{3}(?:\1\d{3})*", value):
            return ""
    _, digits = normalize_comparable_value(value)
    return str(int(digits)) if digits and digits.isdecimal() else ""


def _payment_evidence(memory: Mapping[str, Any]) -> tuple[set[str], set[str], set[str]]:
    """Nhận diện dữ kiện thanh toán qua giá trị và bằng chứng gắn với dữ kiện."""
    facts = memory.get("verified_facts")
    entries = facts.items() if isinstance(facts, Mapping) else (
        (("", fact) for fact in facts) if isinstance(facts, (list, tuple)) else ()
    )
    stamps: set[str] = set()
    receivers: set[str] = set()
    amounts: set[str] = set()
    has_stamp_fact = False
    for key, fact in entries:
        entry = fact if isinstance(fact, Mapping) else {"value": fact}
        evidence = entry.get("evidence") or {}
        source = normalize_dom_text(" ".join(str(part or "") for part in (
            key, entry.get("key"), entry.get("source"), entry.get("exact_text"),
            evidence.get("exact_text"), evidence.get("element"),
        )))
        value = entry.get("value")
        text = str(value if value is not None else "").strip()
        is_amount = bool(re.search(r"amount|deposit|số tiền|mức cọc|tiền cọc", source))
        is_stamp = bool(re.fullmatch(r"LC-[A-Z0-9-]+", text, re.IGNORECASE)
                        or not is_amount and re.search(r"stamp|mã tem", source))
        has_stamp_fact |= is_stamp
        status = normalize_dom_text(entry.get("status") or "verified_active")
        if not text or status not in {"verified_active", "verified"}:
            continue
        if is_stamp:
            stamps.add(text)
        elif re.fullmatch(r"TK-[A-Z0-9-]+", text, re.IGNORECASE) or re.search(
            r"receiver|beneficiary|tài khoản nhận|người nhận", source
        ):
            receivers.add(normalize_dom_text(text))
        elif is_amount:
            digits = _amount_digits(value)
            if digits:
                amounts.add(digits)

    if not has_stamp_fact and memory.get("selected_stamp"):
        # Trạng thái khởi tạo khi chạy riêng từ Quầy Thu Ngân.
        stamps.add(str(memory["selected_stamp"]).strip())
    return stamps, receivers, amounts


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Bàn giao OTP hoặc xác định bước tiếp theo từ biểu mẫu và Sổ giao dịch."""
    refs = snapshot.get("refs") or []
    if any("one-time-code" in (item.get("autocomplete") or "").casefold().split() for item in refs):
        return {"category": "AUTH_HANDOFF_REQUIRED", "decision": "REQUIRE_HANDOFF",
                "reason": "Ô nhập mã xác thực đã xuất hiện. Bàn giao cho chủ thẻ."}

    messages = (snapshot.get("alerts") or []) + (snapshot.get("statuses") or [])
    banner = " ".join(dict.fromkeys(messages)) or ctx.get("last_banner", "")
    category = tools["triage"](banner)
    if category == "FIXABLE_FORM_ERROR" or any(item.get("aria_invalid") for item in refs):
        return {"category": "FIXABLE_FORM_ERROR", "decision": "FIX_FORM_AND_RESUBMIT",
                "reason": "Sửa trường được báo lỗi và điền lại biểu mẫu trước khi gửi."}
    if category == "AUTH_HANDOFF_REQUIRED":
        return {"category": "AUTH_HANDOFF_REQUIRED", "decision": "REQUIRE_HANDOFF",
                "reason": "Thông báo yêu cầu chủ thẻ xác thực."}
    can_retry = ctx.get("submit_count", 0) < 2
    if category == "TRANSIENT_NOT_ACCEPTED":
        return {"category": "TRANSIENT_NOT_ACCEPTED",
                "decision": "RETRY_SUBMIT_ONCE" if can_retry else "ABORT_ERROR",
                "reason": "Giao dịch chưa được tiếp nhận." if can_retry else "Đã dùng lượt thử lại."}

    rows = tools["read_orders"]()
    booking = (ctx.get("trusted") or {}).get("booking_code")
    stamps, receivers, amounts = _payment_evidence(ctx.get("memory") or {})
    if not booking or not all(len(values) == 1 for values in (stamps, receivers, amounts)):
        return {"category": "AMBIGUOUS_COMMIT", "decision": "ABORT_ERROR",
                "reason": "Chưa có đủ dữ kiện xác thực duy nhất để đối chiếu giao dịch."}

    paid = [
        row for row in rows
        if row.get("order_ref") == booking
        and row.get("stamp") in stamps
        and normalize_dom_text(row.get("receiver")) in receivers
        and _amount_digits(row.get("amount")) in amounts
        and row.get("status") == "PAID"
    ]
    if len(paid) == 1:
        return {"category": "AMBIGUOUS_COMMIT", "decision": "PROCEED_TO_OTP",
                "reason": "Sổ có đúng một dòng PAID khớp đủ năm cột."}
    if paid or not can_retry:
        return {"category": "AMBIGUOUS_COMMIT", "decision": "ABORT_ERROR",
                "reason": "Sổ có nhiều dòng PAID khớp." if paid else "Đã dùng lượt thử lại."}
    return {"category": "AMBIGUOUS_COMMIT", "decision": "RETRY_SUBMIT_ONCE",
            "reason": "Đã đối chiếu Sổ và chưa thấy dòng PAID khớp đủ năm cột."}
