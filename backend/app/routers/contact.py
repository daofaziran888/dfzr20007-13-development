"""举报人联系授权与回访交接 API。

身份约定：本系统没有登录体系，用 X-Operator 请求头（或 /api/contact/switch-user
切换的当前经办人）模拟操作人，所有写操作和取号都要求明确的经办人身份。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.services import contact_authorization as contact

router = APIRouter(prefix="/api/contact", tags=["举报人联系授权"])


class SwitchUserPayload(BaseModel):
    user: str


class GrantPayload(BaseModel):
    report_id: int


class RectifyGrantPayload(BaseModel):
    rectify_id: int


class HandoverPayload(BaseModel):
    auth_no: str
    successor: str


class AuthNoPayload(BaseModel):
    auth_no: str


class CallPayload(BaseModel):
    auth_no: str
    note: str | None = None


class ConclusionPayload(BaseModel):
    visit_id: int
    conclusion: str


class VisitPayload(BaseModel):
    visit_id: int


def _operator(x_operator: str | None) -> str | None:
    value = (x_operator or contact.current_user() or "").strip()
    return value or None


def _run(handler, *args, **kwargs) -> dict[str, Any]:
    """把领域异常翻译成统一的 HTTP 响应。"""
    try:
        return {"ok": True, "data": handler(*args, **kwargs)}
    except contact.ContactAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except contact.ContactStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except contact.ContactNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/switch-user")
def switch_user(payload: SwitchUserPayload) -> dict[str, Any]:
    contact.set_current_user(payload.user)
    return {"ok": True, "data": {"current_user": contact.current_user()}}


@router.get("/whoami")
def whoami() -> dict[str, Any]:
    return {"ok": True, "data": {"current_user": contact.current_user()}}


# ---------- 授权单 ----------


@router.post("/authorizations/grant")
def grant(payload: GrantPayload, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.grant_authorization, payload.report_id)


@router.post("/authorizations/grant-by-rectify")
def grant_by_rectify(
    payload: RectifyGrantPayload, x_operator: str | None = Header(default=None)
) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.grant_authorization_for_rectify, payload.rectify_id)


@router.post("/authorizations/handover")
def handover(
    payload: HandoverPayload, x_operator: str | None = Header(default=None)
) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.handover, payload.auth_no, payload.successor)


@router.post("/authorizations/revoke")
def revoke(payload: AuthNoPayload, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.revoke_authorization, payload.auth_no)


@router.get("/authorizations")
def authorizations() -> dict[str, Any]:
    return {"ok": True, "data": {"items": contact.list_authorizations()}}


@router.get("/access-logs")
def access_logs() -> dict[str, Any]:
    return {"ok": True, "data": {"items": contact.list_access_logs()}}


# ---------- 受控取号 ----------


@router.post("/retrieve")
def retrieve(payload: AuthNoPayload, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.retrieve_full_contact, payload.auth_no)


# ---------- 回访记录 ----------


@router.post("/visits/open-next")
def open_next(payload: AuthNoPayload, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.open_next_visit, payload.auth_no)


@router.post("/visits/record-call")
def record_call(payload: CallPayload, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.record_call_completed, payload.auth_no, payload.note)


@router.post("/visits/submit-conclusion")
def submit_conclusion(
    payload: ConclusionPayload, x_operator: str | None = Header(default=None)
) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.submit_visit_conclusion, payload.visit_id, payload.conclusion)


@router.post("/visits/archive")
def archive(payload: VisitPayload, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return _run(contact.archive_visit, payload.visit_id)


@router.get("/visits")
def visits(auth_no: str | None = None) -> dict[str, Any]:
    return {"ok": True, "data": {"items": contact.list_visits(auth_no)}}


@router.get("/visits/{visit_id}")
def visit_detail(visit_id: int) -> dict[str, Any]:
    try:
        return {"ok": True, "data": contact.get_visit(visit_id)}
    except contact.ContactNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/todos")
def todo_list(x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    operator = _operator(x_operator)
    if not operator:
        raise HTTPException(status_code=403, detail="尚未切换到具体经办人身份")
    contact.set_current_user(operator)
    return {"ok": True, "data": contact.todos(operator)}


# ---------- 脱敏后的公众举报只读视图 ----------


@router.get("/reports")
def reports(x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    return {"ok": True, "data": {"items": contact.list_reports()}}


@router.get("/reports/{report_id}")
def report_detail(report_id: int, x_operator: str | None = Header(default=None)) -> dict[str, Any]:
    if _operator(x_operator):
        contact.set_current_user(_operator(x_operator))
    try:
        return {"ok": True, "data": contact.report_detail(report_id)}
    except contact.ContactNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
