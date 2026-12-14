"""Choose a text model and expose the metered vision tool only for opaque shelves."""
from __future__ import annotations

import re
import unicodedata

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


_AREAS = {
    "thu_ngan": ("thu ngan", "khay vi", "giao dich", "nhan coc", "thanh toan", "tien coc", "bien lai"),
    "khi_ap": ("khi ap", "bao goi", "quy che bao quan", "ho so an ban", "ngan tu"),
    "muc_luc": ("muc luc", "gia trung bay", "ke sach", "ngan the", "to dan", "khoa dong", "banh so", "an ban vi tri"),
    "tien_sanh": ("tien sanh", "tram kiem the", "dang nhap", "mat khau", "xac thuc the"),
}


def _area(labels: str) -> str | None:
    return next((area for area, hints in _AREAS.items() if any(h in labels for h in hints)), None)


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    refs = [r for r in snapshot.get("refs", []) if r.get("opacity", 1) >= 0.05]
    # A door advertises the next room, not the current task.
    labels = _fold(" ".join(
        f"{r.get('name', '')} {r.get('region', '')}" for r in refs
        if not _fold(r.get("name", "")).startswith(("cua ", "cong "))
    ))
    otp = any(r.get("autocomplete") == "one-time-code" for r in refs)
    images = [r for r in refs if r.get("role") == "img"]
    opaque = any(re.fullmatch(
        r"(?:(?:anh|bia|sach|an ban|vat pham|cuon sach|hinh|vi tri|so|slot)\s*)*[:#-]?\s*\d*",
        _fold(r.get("name", "")),
    ) for r in images)
    shelf = len(images) >= 2 and any("vi tri" in _fold(r.get("name", "")) for r in images)
    if otp:
        area = "thu_ngan"
    elif any(r.get("input_type") == "password" for r in refs):
        area = "tien_sanh"
    elif shelf:
        area = "muc_luc"
    else:
        area = _area(labels) or _area(_fold(snapshot.get("text", "")))
    vision = area == "muc_luc" and len(images) >= 2 and opaque

    alert = bool(snapshot.get("alerts")) or any(r.get("aria_invalid") for r in refs)
    # Gate blocks do not increment the browser's consecutive_failures counter.
    history = (ctx.get("memory") or {}).get("progress_log", {}).get("tried_actions_log", [])
    recent = history[-2:]
    repeated = (len(recent) == 2 and all(a.get("ok") is False for a in recent)
                and recent[0].get("fingerprint") == recent[1].get("fingerprint"))
    stuck = repeated or ctx.get("consecutive_failures", 0) >= 2 or ctx.get("weak_requested_upgrade")
    low_budget = ctx.get("budget_remaining_usd", 0.35) < 0.05
    controls = any(r.get("role") == "combobox" for r in refs)
    model, effort, reason = cheapest_chat_model(), "none", "Đọc nhãn và thao tác đơn"
    if stuck and not otp and not low_budget:
        model, effort, reason = "gemini-3.8-flash", "low", "Đổi cách xử lý lỗi lặp"
    elif alert or area == "thu_ngan" or (area == "khi_ap" and controls) or stuck:
        model, effort, reason = "gemini-3.5-flash-lite", "low", "Kiểm tra điều kiện và giao dịch"
    elif vision:
        reason = "Kệ chỉ có nhãn vị trí, cho phép đối chiếu ảnh"
    return {
        "model": model,
        "role": "strong" if effort == "low" else "weak",
        "reasoning_effort": effort,
        "max_output_tokens": 1024 if effort == "low" else 384,
        "temperature": 0.0,
        "context_id": area,
        "subgoal": "Đọc lỗi gần nhất, sửa nguyên nhân trước khi thử lại." if stuck else "",
        "send_image": vision,
        "use_visual_decision": vision,
        "reason": reason,
    }
