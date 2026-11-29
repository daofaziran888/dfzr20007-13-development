"""举报人联系授权、回访交接与受控访问测试。

覆盖的完整叙事：
旧经办人批准回访 → 授权单取号通话 → 提交在途结论并立即交接 →
撤销授权与在途结论冲突 → 继任者凭待办归档已有结论、区分尚未联系的下一笔 →
旧凭据取号被拒 → 督办整改凭授权单发起联系 → 联系方式对无关人员脱敏。
"""
from __future__ import annotations

import pytest


@pytest.fixture()
def svc(store):
    """每个测试拿到重置后的联系授权服务（conftest 会重新导入 app.*）。"""
    import app.services.contact_authorization as svc_module

    svc_module.set_current_user(None)
    return svc_module


class TestMasking:
    """联系方式脱敏。"""

    def test_mask_full_phone(self, svc):
        assert svc.mask_contact("王先生 13800015678") == "王先生 138****5678"

    def test_mask_keeps_already_masked(self, svc):
        assert svc.mask_contact("陈女士 189****4321") == "陈女士 189****4321"

    def test_mask_short_digits_untouched(self, svc):
        assert svc.mask_contact("分机号 123") == "分机号 123"


class TestAuthorizationAndAccess:
    """授权单与受控取号。"""

    def test_grant_requires_identity(self, svc):
        with pytest.raises(svc.ContactAccessError):
            svc.grant_authorization(1)

    def test_grant_produces_auth_sheet_and_pending_visit(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        assert auth["auth_no"].startswith("HF-")
        assert auth["current_handler"] == "张三"
        assert auth["revoked"] is False
        visits = svc.list_visits(auth["auth_no"])
        assert len(visits) == 1
        assert visits[0]["status"] == svc.VISIT_PENDING

    def test_duplicate_active_grant_rejected(self, svc):
        svc.set_current_user("张三")
        svc.grant_authorization(1)
        with pytest.raises(svc.ContactStateError):
            svc.grant_authorization(1)

    def test_grant_on_missing_report_rejected(self, svc):
        svc.set_current_user("张三")
        with pytest.raises(svc.ContactNotFoundError):
            svc.grant_authorization(999)

    def test_only_current_handler_retrieves_full_contact(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)

        result = svc.retrieve_full_contact(auth["auth_no"])
        assert result["full_contact"] == "王先生 13800015678"

        svc.set_current_user("王五")
        with pytest.raises(svc.ContactAccessError):
            svc.retrieve_full_contact(auth["auth_no"])
        denied = [log for log in svc.list_access_logs() if not log["granted"]]
        assert denied and denied[-1]["operator"] == "王五"

    def test_revoked_authorization_refuses_new_retrieval(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        svc.revoke_authorization(auth["auth_no"])
        with pytest.raises(svc.ContactAccessError):
            svc.retrieve_full_contact(auth["auth_no"])


class TestHandoverAndInFlightConflict:
    """交接、撤销与在途结论冲突的完整场景。"""

    def test_full_handover_revoke_archive_scenario(self, svc):
        # 1. 旧经办人张三批准举报1的回访，并拨通电话、提交在途结论
        svc.set_current_user("张三")
        auth_a = svc.grant_authorization(1)
        svc.retrieve_full_contact(auth_a["auth_no"])
        visit_a = svc.record_call_completed(auth_a["auth_no"], note="举报人接听，确认夜间排污时段")
        assert visit_a["status"] == svc.VISIT_IN_FLIGHT
        svc.submit_visit_conclusion(visit_a["id"], "举报人确认属实，建议联合执法")
        visit_a = svc.list_visits(auth_a["auth_no"])[0]
        assert visit_a["submitted_at"] is not None

        # 2. 张三同时持有举报2的授权，该笔尚未联系
        auth_b = svc.grant_authorization(2)

        # 3. 张三立刻把两笔授权交接给继任者李四
        svc.handover(auth_a["auth_no"], "李四")
        svc.handover(auth_b["auth_no"], "李四")
        assert svc.find_authorization(auth_a["auth_no"])["current_handler"] == "李四"

        # 4. 李四的待办能区分：一笔在途结论待归档，一笔尚未联系
        svc.set_current_user("李四")
        todos = svc.todos()
        assert len(todos["inflight"]) == 1
        assert todos["inflight"][0]["todo_type"] == "在途结论待归档"
        assert todos["inflight"][0]["id"] == visit_a["id"]
        assert len(todos["uncontacted"]) == 1
        assert todos["uncontacted"][0]["auth_no"] == auth_b["auth_no"]

        # 5. 张三已不是经办人，旧凭据不能再取号
        svc.set_current_user("张三")
        with pytest.raises(svc.ContactAccessError):
            svc.retrieve_full_contact(auth_a["auth_no"])

        # 6. 撤销两张授权单，与在途结论发生冲突
        svc.revoke_authorization(auth_a["auth_no"])
        svc.set_current_user("李四")
        svc.revoke_authorization(auth_b["auth_no"])

        # 撤销后任何人都不能再取完整号码，新请求拿不到全号
        with pytest.raises(svc.ContactAccessError):
            svc.retrieve_full_contact(auth_a["auth_no"])
        svc.set_current_user("张三")
        with pytest.raises(svc.ContactAccessError):
            svc.retrieve_full_contact(auth_b["auth_no"])

        # 尚未联系的那笔被退回关闭，有明确去向、不需要再拨一次
        visit_b = svc.list_visits(auth_b["auth_no"])[0]
        assert visit_b["status"] == svc.VISIT_RETURNED
        assert visit_b["closed_at"] is not None

        # 7. 已形成在途结论的那笔，继任者李四直接归档，不要求重新拨打电话
        svc.set_current_user("李四")
        archived = svc.archive_visit(visit_a["id"])
        assert archived["status"] == svc.VISIT_ARCHIVED
        snapshot = archived["archive"]
        assert snapshot["auth_no"] == auth_a["auth_no"]
        assert snapshot["handler"] == "张三"  # 办理人保留为实际通话人
        assert snapshot["called_at"] == visit_a["called_at"]
        assert snapshot["archived_by"] == "李四"
        assert snapshot["conclusion"] == "举报人确认属实，建议联合执法"
        # 归档快照与回查视图都不披露联系内容
        assert "举报人联系" not in snapshot
        assert "full_contact" not in snapshot
        detail = svc.get_visit(visit_a["id"])
        assert "13800015678" not in str(detail)

        # 8. 撤销后的授权单不能再交接
        with pytest.raises(svc.ContactStateError):
            svc.handover(auth_a["auth_no"], "王五")

        # 9. 李四待办里只剩空列表：在途的已归档、未联系的已退回
        todos_after = svc.todos()
        assert todos_after["total"] == 0

    def test_handover_requires_current_handler(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        svc.set_current_user("王五")
        with pytest.raises(svc.ContactAccessError):
            svc.handover(auth["auth_no"], "李四")

    def test_old_handler_cannot_archive_after_handover(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        visit = svc.record_call_completed(auth["auth_no"])
        svc.submit_visit_conclusion(visit["id"], "结论内容")
        svc.handover(auth["auth_no"], "李四")
        with pytest.raises(svc.ContactAccessError):
            svc.archive_visit(visit["id"])

    def test_archived_visit_keeps_auth_no_after_revoke(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        visit = svc.record_call_completed(auth["auth_no"])
        svc.submit_visit_conclusion(visit["id"], "回访属实")
        svc.revoke_authorization(auth["auth_no"])
        # 撤销后在途结论仍可归档
        archived = svc.archive_visit(visit["id"])
        assert archived["archive"]["auth_no"] == auth["auth_no"]


class TestVisitLifecycle:
    """回访状态机规则。"""

    def test_cannot_submit_conclusion_before_call(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        visit = svc.list_visits(auth["auth_no"])[0]
        with pytest.raises(svc.ContactStateError):
            svc.submit_visit_conclusion(visit["id"], "未通话先写结论")

    def test_cannot_archive_without_conclusion(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        svc.record_call_completed(auth["auth_no"])
        visit = svc.list_visits(auth["auth_no"])[0]
        with pytest.raises(svc.ContactStateError):
            svc.archive_visit(visit["id"])

    def test_open_next_visit_after_archived(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        visit = svc.record_call_completed(auth["auth_no"])
        svc.submit_visit_conclusion(visit["id"], "首轮办结")
        svc.archive_visit(visit["id"])

        next_visit = svc.open_next_visit(auth["auth_no"])
        assert next_visit["status"] == svc.VISIT_PENDING
        # 有待办时不能重复开启
        with pytest.raises(svc.ContactStateError):
            svc.open_next_visit(auth["auth_no"])

    def test_call_blocked_after_revoke(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        svc.revoke_authorization(auth["auth_no"])
        with pytest.raises(svc.ContactStateError):
            svc.record_call_completed(auth["auth_no"])

    def test_todos_isolated_by_handler(self, svc):
        svc.set_current_user("张三")
        svc.grant_authorization(1)
        svc.set_current_user("王五")
        assert svc.todos()["total"] == 0


class TestReportMaskingViews:
    """举报记录对外视图的受控披露。"""

    def test_list_masked_without_authorization(self, svc, store):
        views = svc.list_reports()
        for view in views:
            assert "*" in view["举报人联系"]
            assert "_full_contact" not in view
            # 受理日期与处理结论对其他人员照常可见
            assert view["受理日期"]
            assert "处理结论" in view

    def test_handler_sees_full_number_others_see_masked(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        view_self = svc.report_detail(1)
        assert view_self["举报人联系"] == "王先生 13800015678"
        assert view_self["active_auth_no"] == auth["auth_no"]

        svc.set_current_user("王五")
        view_other = svc.report_detail(1)
        assert view_other["举报人联系"] == "王先生 138****5678"
        assert "_full_contact" not in view_other

    def test_revoked_auth_falls_back_to_masked(self, svc):
        svc.set_current_user("张三")
        auth = svc.grant_authorization(1)
        svc.revoke_authorization(auth["auth_no"])
        view = svc.report_detail(1)
        assert "*" in view["举报人联系"]
        assert view["active_auth_no"] is None


class TestRectifyInitiatedContact:
    """督办整改凭回访授权单发起联系并提交结果。"""

    def test_grant_by_rectify_order(self, svc, store, engine):
        # 公众举报受理后生成督办单（带 _source_report_id 回溯）
        order = engine.auto_create_rectify_from_public_report(store.find("public_report", 1))
        assert order is not None

        svc.set_current_user("督办员周九")
        auth = svc.grant_authorization_for_rectify(order["id"])
        assert auth["source"] == "督办整改"
        assert auth["rectify_id"] == order["id"]

        retrieved = svc.retrieve_full_contact(auth["auth_no"])
        assert retrieved["full_contact"] == "王先生 13800015678"

        visit = svc.record_call_completed(auth["auth_no"], note="督办回访")
        svc.submit_visit_conclusion(visit["id"], "责任单位承诺一周内完成整改")
        archived = svc.archive_visit(visit["id"])
        assert archived["status"] == svc.VISIT_ARCHIVED
        assert archived["archive"]["source"] == "督办整改"

    def test_grant_by_rectify_without_source_report_rejected(self, svc, store):
        order = store.find("rectify_order", 1)  # 非举报来源，无 _source_report_id
        svc.set_current_user("督办员周九")
        with pytest.raises(svc.ContactStateError):
            svc.grant_authorization_for_rectify(order["id"])
