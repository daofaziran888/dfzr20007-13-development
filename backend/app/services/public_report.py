"""公众举报领域服务。

通用骨架负责登记与状态流转；举报人联系方式属于受控信息：
- 完整号码只允许当前生效授权单上的经办人查看（见 contact_authorization）；
- 其他人员只能看到脱敏后的联系方式，受理日期、处理结论照常可见；
- 导出同样脱敏，避免清单文件成为旁路泄露口。
"""
from __future__ import annotations

from typing import Any

from app.services import contact_authorization as contact
from app.services.base import BaseModuleService


class PublicReportService(BaseModuleService):
    MODULE = "public_report"
    ENTITY = "举报记录"
    OPERATION_TERM = "受理举报"
    LIST_FIELDS = ["举报内容", "举报人联系", "受理日期", "处理结论", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["举报内容", "举报人联系", "受理日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"受理举报": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        rows, total = super().list_entries(**kwargs)
        return [contact.masked_report_view(row) for row in rows], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is None:
            return None
        return contact.masked_report_view(entry)

    def mask_export_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """导出 CSV 始终只给脱敏号码，避免清单文件成为完整号码的旁路泄露口。"""
        exported: list[dict[str, Any]] = []
        for item in items:
            row = dict(item)
            row["举报人联系"] = contact.mask_contact(row.get("举报人联系", ""))
            row.pop("contact_access", None)
            exported.append(row)
        return exported
