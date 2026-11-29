"""举报人联系授权与回访交接领域服务。

领域对象（独立于通用 store 的 18 个业务模块，单独保存在模块级注册表中）：

- 回访授权单（contact_authorization）：经办人批准回访后生成，载明授权编号、
  当前获准回访的经办人、交接轨迹与撤销状态，是督办/回访取号的唯一凭据。
- 回访记录（contact_visit）：一次回访从"待联系"到"通话已完成待确认"再到
  "已归档/已退回"的全过程，归档后保留办理人、时点与原授权编号。
- 取号留痕（access_log）：每次取号成功或拒绝都记账，供回查。

访问控制总则：完整举报人联系只允许授权单上"当前获准回访的经办人"查看；
授权撤销后新的取号请求一律拒绝；已经形成但尚未入档的回访结论仍可由继任者
归档，不要求重新拨打电话。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

# ============================================================
# 内存注册表（测试重新导入 app.* 时会随之重置）
# ============================================================

_AUTHORIZATIONS: list[dict[str, Any]] = []
_VISITS: list[dict[str, Any]] = []
_ACCESS_LOGS: list[dict[str, Any]] = []

# 当前操作身份。系统没有登录体系，由 /api/contact/switch-user 切换模拟。
_CURRENT_USER: str | None = None

CONTACT_FIELD = "举报人联系"
FULL_CONTACT_FIELD = "_full_contact"

VISIT_PENDING = "待联系"
VISIT_IN_FLIGHT = "通话已完成待确认"
VISIT_ARCHIVED = "已归档"
VISIT_RETURNED = "已退回"
FINAL_VISIT_STATUS = (VISIT_ARCHIVED, VISIT_RETURNED)


class ContactAccessError(PermissionError):
    """无权查看完整联系内容或无权办理该回访。"""


class ContactStateError(RuntimeError):
    """授权单/回访记录当前状态不允许该操作。"""


class ContactNotFoundError(LookupError):
    """授权单、回访记录或举报记录不存在。"""


# ============================================================
# 身份上下文
# ============================================================


def set_current_user(user: str | None) -> None:
    global _CURRENT_USER
    _CURRENT_USER = user.strip() if user and user.strip() else None


def current_user() -> str | None:
    return _CURRENT_USER


def _require_user() -> str:
    if not _CURRENT_USER:
        raise ContactAccessError("尚未切换到具体经办人身份，无法办理举报人联系业务")
    return _CURRENT_USER


# ============================================================
# 脱敏工具
# ============================================================


def mask_contact(text: Any) -> str:
    """把联系方式中的连续号码脱敏，例如 13800015678 → 138****5678。

    已经脱敏过的文本（含 *）不会被二次处理；不足 7 位的数字片段保持原样。
    """
    if text is None:
        return ""

    def _replace(match: re.Match[str]) -> str:
        digits = match.group(0)
        if len(digits) < 7:
            return digits
        return f"{digits[:3]}****{digits[-4:]}"

    return re.sub(r"\d+", _replace, str(text))


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


# ============================================================
# 授权单查询
# ============================================================


def _find_report(report_id: int) -> dict[str, Any]:
    report = store.find("public_report", report_id)
    if report is None:
        raise ContactNotFoundError(f"举报记录 {report_id} 不存在")
    return report


def find_authorization(auth_no: str) -> dict[str, Any] | None:
    for auth in _AUTHORIZATIONS:
        if auth["auth_no"] == auth_no:
            return auth
    return None


def _require_authorization(auth_no: str) -> dict[str, Any]:
    auth = find_authorization(auth_no)
    if auth is None:
        raise ContactNotFoundError(f"回访授权单 {auth_no} 不存在")
    return auth


def active_authorization_for_report(report_id: int) -> dict[str, Any] | None:
    """返回该举报当前生效中的授权单（已撤销的不算）。"""
    for auth in _AUTHORIZATIONS:
        if auth["report_id"] == report_id and not auth["revoked"]:
            return auth
    return None


def list_authorizations() -> list[dict[str, Any]]:
    return [dict(auth) for auth in _AUTHORIZATIONS]


def list_access_logs() -> list[dict[str, Any]]:
    return [dict(log) for log in _ACCESS_LOGS]


def list_visits(auth_no: str | None = None) -> list[dict[str, Any]]:
    rows = _VISITS if auth_no is None else [v for v in _VISITS if v["auth_no"] == auth_no]
    return [dict(visit) for visit in rows]


# ============================================================
# 授权单：批准、交接、撤销
# ============================================================


def _grant(report_id: int, *, source: str, rectify_id: int | None, handler: str) -> dict[str, Any]:
    _find_report(report_id)
    existing = active_authorization_for_report(report_id)
    if existing is not None:
        raise ContactStateError(
            f"举报记录 {report_id} 已存在生效授权单 {existing['auth_no']}，"
            "请先交接或撤销后再重新授权"
        )

    auth_id = _next_id(_AUTHORIZATIONS)
    auth_no = f"HF-{datetime.now().year}-{auth_id:04d}"
    auth = {
        "id": auth_id,
        "auth_no": auth_no,
        "report_id": report_id,
        "rectify_id": rectify_id,
        "source": source,
        "granted_by": handler,
        "granted_at": _now(),
        "revoked": False,
        "revoked_at": None,
        "revoked_by": None,
        "status": "生效中",
        "current_handler": handler,
        "history": [
            {"at": _now(), "type": "授权", "from": None, "to": handler, "operator": handler}
        ],
    }
    _AUTHORIZATIONS.append(auth)

    # 授权即生成一笔"尚未联系"的回访，作为当前经办人待办里的下一笔。
    _create_visit(auth, handler)
    return dict(auth)


def grant_authorization(report_id: int) -> dict[str, Any]:
    """经办人批准回访，得到可供督办办理的回访授权单。"""
    handler = _require_user()
    return _grant(report_id, source="公众举报", rectify_id=None, handler=handler)


def grant_authorization_for_rectify(rectify_id: int) -> dict[str, Any]:
    """督办整改凭回访授权单发起联系：由督办单回溯到公众举报后授权。"""
    handler = _require_user()
    order = store.find("rectify_order", rectify_id)
    if order is None:
        raise ContactNotFoundError(f"督办单 {rectify_id} 不存在")
    report_id = order.get("_source_report_id")
    if not report_id:
        raise ContactStateError(f"督办单 {rectify_id} 未关联公众举报，无法据此发起回访授权")
    return _grant(int(report_id), source="督办整改", rectify_id=rectify_id, handler=handler)


def handover(auth_no: str, successor: str) -> dict[str, Any]:
    """原专员把授权单交接给继任者；在途回访的办理人不变，待办转给继任者。"""
    operator = _require_user()
    auth = _require_authorization(auth_no)
    successor = (successor or "").strip()
    if not successor:
        raise ContactStateError("交接必须指定继任经办人")
    if auth["revoked"]:
        raise ContactStateError(f"授权单 {auth_no} 已撤销，不能再办理交接")
    if auth["current_handler"] != operator:
        raise ContactAccessError(
            f"只有当前经办人 {auth['current_handler']} 能交接该授权单"
        )
    if successor == operator:
        raise ContactStateError("继任经办人不能与当前经办人相同")

    previous = auth["current_handler"]
    auth["current_handler"] = successor
    auth["history"].append(
        {"at": _now(), "type": "交接", "from": previous, "to": successor, "operator": operator}
    )
    return dict(auth)


def revoke_authorization(auth_no: str) -> dict[str, Any]:
    """撤销授权。

    - 撤销后新的取号请求一律拒绝，原授权编号保留备查；
    - 尚未联系的回访直接退回关闭，给它一个可办理的去向，不要求再拨一次；
    - 已经通话并形成在途结论的回访不受影响，仍可由继任者归档。
    """
    operator = _require_user()
    auth = _require_authorization(auth_no)
    if auth["revoked"]:
        raise ContactStateError(f"授权单 {auth_no} 已经处于撤销状态")
    if operator not in (auth["granted_by"], auth["current_handler"]):
        raise ContactAccessError("只有授权批准人或当前经办人可以撤销授权")

    auth["revoked"] = True
    auth["status"] = "已撤销"
    auth["revoked_at"] = _now()
    auth["revoked_by"] = operator
    auth["history"].append(
        {"at": _now(), "type": "撤销", "from": auth["current_handler"], "to": None,
         "operator": operator}
    )

    for visit in _VISITS:
        if visit["auth_no"] == auth_no and visit["status"] == VISIT_PENDING:
            visit["status"] = VISIT_RETURNED
            visit["closed_at"] = _now()
            visit["close_reason"] = "授权撤销，尚未联系的回访退回关闭，无需再次拨打电话"
    return dict(auth)


# ============================================================
# 取号（受控访问完整举报人联系）
# ============================================================


def _log_access(auth_no: str, operator: str, granted: bool, reason: str) -> None:
    _ACCESS_LOGS.append({
        "id": _next_id(_ACCESS_LOGS),
        "auth_no": auth_no,
        "operator": operator,
        "at": _now(),
        "granted": granted,
        "reason": reason,
    })


def retrieve_full_contact(auth_no: str) -> dict[str, Any]:
    """凭有效授权单取完整举报人联系，非当前经办人或授权已撤销一律拒绝。"""
    operator = _require_user()
    auth = _require_authorization(auth_no)

    if auth["revoked"]:
        reason = "授权已撤销，无法获取完整举报人联系"
        _log_access(auth_no, operator, False, reason)
        raise ContactAccessError(reason)
    if auth["current_handler"] != operator:
        reason = f"完整举报人联系仅向当前经办人 {auth['current_handler']} 开放"
        _log_access(auth_no, operator, False, reason)
        raise ContactAccessError(reason)

    report = _find_report(auth["report_id"])
    full_contact = report.get(FULL_CONTACT_FIELD) or report.get(CONTACT_FIELD, "")
    _log_access(auth_no, operator, True, "已提供完整举报人联系")
    return {
        "auth_no": auth_no,
        "report_id": auth["report_id"],
        "operator": operator,
        "full_contact": full_contact,
        "retrieved_at": _now(),
    }


# ============================================================
# 回访记录：通话、在途结论、归档
# ============================================================


def _create_visit(auth: dict[str, Any], handler: str) -> dict[str, Any]:
    visit = {
        "id": _next_id(_VISITS),
        "auth_no": auth["auth_no"],
        "report_id": auth["report_id"],
        "rectify_id": auth.get("rectify_id"),
        "handler": handler,
        "called_at": None,
        "call_note": None,
        "conclusion": None,
        "submitted_at": None,
        "status": VISIT_PENDING,
        "confirmed_by": None,
        "confirmed_at": None,
        "archive": None,
        "closed_at": None,
        "close_reason": None,
    }
    _VISITS.append(visit)
    return visit


def open_next_visit(auth_no: str) -> dict[str, Any]:
    """上一轮回访办结后，开启下一笔"尚未联系"的回访。"""
    operator = _require_user()
    auth = _require_authorization(auth_no)
    if auth["revoked"]:
        raise ContactStateError("授权已撤销，不能再开启新的回访")
    if auth["current_handler"] != operator:
        raise ContactAccessError("只有当前经办人能开启新的回访")
    open_visits = [
        v for v in _VISITS
        if v["auth_no"] == auth_no and v["status"] not in FINAL_VISIT_STATUS
    ]
    if open_visits:
        raise ContactStateError("该授权单尚有未办结的回访，不能重复开启")
    return dict(_create_visit(auth, operator))


def _open_visit_for_calling(auth: dict[str, Any], operator: str) -> dict[str, Any]:
    for visit in _VISITS:
        if visit["auth_no"] == auth["auth_no"] and visit["status"] == VISIT_PENDING:
            return visit
    raise ContactStateError("该授权单没有待联系的回访，请先开启下一笔回访")


def record_call_completed(auth_no: str, note: str | None = None) -> dict[str, Any]:
    """记录电话已经实际拨通。撤销后不能再通话，因为已无法取得完整号码。"""
    operator = _require_user()
    auth = _require_authorization(auth_no)
    if auth["revoked"]:
        raise ContactStateError("授权已撤销，不能再凭该授权单拨打电话")
    if auth["current_handler"] != operator:
        raise ContactAccessError("只有当前经办人能登记通话情况")
    visit = _open_visit_for_calling(auth, operator)
    visit["handler"] = operator
    visit["called_at"] = _now()
    visit["call_note"] = note
    visit["status"] = VISIT_IN_FLIGHT
    return dict(visit)


def _require_visit(visit_id: int) -> dict[str, Any]:
    for visit in _VISITS:
        if int(visit["id"]) == visit_id:
            return visit
    raise ContactNotFoundError(f"回访记录 {visit_id} 不存在")


def submit_visit_conclusion(visit_id: int, conclusion: str) -> dict[str, Any]:
    """提交回访结论。结论处于在途状态，等待确认归档；撤销授权不会抹掉它。"""
    operator = _require_user()
    visit = _require_visit(visit_id)
    auth = _require_authorization(visit["auth_no"])
    if auth["current_handler"] != operator:
        raise ContactAccessError("只有当前经办人能提交该笔回访的结论")
    if visit["status"] != VISIT_IN_FLIGHT:
        raise ContactStateError(f"回访当前状态为{visit['status']}，不能提交结论")
    conclusion = (conclusion or "").strip()
    if not conclusion:
        raise ContactStateError("回访结论不能为空")
    visit["conclusion"] = conclusion
    visit["submitted_at"] = _now()
    return dict(visit)


def archive_visit(visit_id: int) -> dict[str, Any]:
    """确认并归档回访结论。

    授权撤销与在途结论冲突时，本操作仍然放行：已经拨通并形成的结论必须有
    可办理的去向，不能要求再拨一次电话才承认。归档快照只保留办理人、时点、
    原授权编号与结论，不额外披露联系内容。
    """
    operator = _require_user()
    visit = _require_visit(visit_id)
    auth = _require_authorization(visit["auth_no"])
    if auth["current_handler"] != operator:
        raise ContactAccessError("只有当前经办人（含交接后的继任者）能归档该回访")
    if visit["status"] != VISIT_IN_FLIGHT:
        raise ContactStateError(f"回访当前状态为{visit['status']}，无需归档")
    if not visit.get("conclusion"):
        raise ContactStateError("该回访尚未形成结论，不能归档")

    snapshot = {
        "auth_no": visit["auth_no"],
        "report_id": visit["report_id"],
        "handler": visit["handler"],
        "called_at": visit["called_at"],
        "submitted_at": visit["submitted_at"],
        "archived_at": _now(),
        "archived_by": operator,
        "conclusion": visit["conclusion"],
        "source": auth["source"],
    }
    visit["status"] = VISIT_ARCHIVED
    visit["confirmed_by"] = operator
    visit["confirmed_at"] = _now()
    visit["archive"] = snapshot
    visit["closed_at"] = snapshot["archived_at"]
    return dict(visit)


def get_visit(visit_id: int) -> dict[str, Any]:
    """回查回访：返回内容不含任何举报人联系方式。"""
    visit = _require_visit(visit_id)
    view = dict(visit)
    return view


# ============================================================
# 待办：继任者区分"在途结论"与"尚未联系的下一笔"
# ============================================================


def todos(operator: str | None = None) -> dict[str, Any]:
    operator = operator or _require_user()
    inflight: list[dict[str, Any]] = []
    uncontacted: list[dict[str, Any]] = []
    for visit in _VISITS:
        auth = find_authorization(visit["auth_no"])
        if auth is None or auth["current_handler"] != operator:
            continue
        if visit["status"] in FINAL_VISIT_STATUS:
            continue
        item = dict(visit)
        item["auth_status"] = auth["status"]
        if visit["status"] == VISIT_IN_FLIGHT:
            item["todo_type"] = "在途结论待归档"
            inflight.append(item)
        else:
            item["todo_type"] = "尚未联系"
            uncontacted.append(item)
    return {
        "operator": operator,
        "inflight": inflight,
        "uncontacted": uncontacted,
        "total": len(inflight) + len(uncontacted),
    }


# ============================================================
# 公众举报列表/详情：联系方式按授权脱敏
# ============================================================


def _can_view_full_contact(report_id: int) -> bool:
    if not _CURRENT_USER:
        return False
    auth = active_authorization_for_report(report_id)
    return bool(auth and auth["current_handler"] == _CURRENT_USER)


def masked_report_view(report: dict[str, Any]) -> dict[str, Any]:
    """举报记录对外视图：无有效授权时联系方式脱敏，且不暴露内部全号字段。"""
    view = {key: value for key, value in report.items() if not key.startswith("_")}
    if _can_view_full_contact(int(report["id"])):
        view[CONTACT_FIELD] = report.get(FULL_CONTACT_FIELD) or report.get(CONTACT_FIELD, "")
        view["contact_access"] = "完整号码（当前授权经办人）"
    else:
        view[CONTACT_FIELD] = mask_contact(report.get(CONTACT_FIELD, ""))
        view["contact_access"] = "脱敏（无有效回访授权）"
    return view


def list_reports() -> list[dict[str, Any]]:
    return [masked_report_view(row) for row in store.rows("public_report")]


def report_detail(report_id: int) -> dict[str, Any]:
    report = _find_report(report_id)
    view = masked_report_view(report)
    auth = active_authorization_for_report(report_id)
    view["active_auth_no"] = auth["auth_no"] if auth else None
    return view
