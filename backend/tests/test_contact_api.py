"""举报人联系授权 API 端到端测试。

用 X-Operator 请求头模拟经办人身份，串起完整业务叙事：
授权 → 取号 → 通话 → 在途结论 → 交接 → 撤销冲突 → 继任者归档 → 旧凭据取号被拒。
"""
from __future__ import annotations


def _post(client, path: str, payload: dict, operator: str | None = None):
    headers = {"X-Operator": operator} if operator else {}
    return client.post(path, json=payload, headers=headers)


class TestContactApiEndToEnd:
    def test_full_scenario_over_http(self, client):
        # 旧经办人张三批准举报1回访
        resp = _post(client, "/api/contact/authorizations/grant", {"report_id": 1}, "zhang.san")
        assert resp.status_code == 200
        auth_a = resp.json()["data"]
        auth_no_a = auth_a["auth_no"]

        # 张三凭授权单取到完整号码
        resp = _post(client, "/api/contact/retrieve", {"auth_no": auth_no_a}, "zhang.san")
        assert resp.status_code == 200
        assert resp.json()["data"]["full_contact"] == "王先生 13800015678"

        # 其他人取号被拒（403）
        resp = _post(client, "/api/contact/retrieve", {"auth_no": auth_no_a}, "wang.wu")
        assert resp.status_code == 403

        # 张三完成通话并提交在途结论
        resp = _post(client, "/api/contact/visits/record-call",
                     {"auth_no": auth_no_a, "note": "已拨通"}, "zhang.san")
        assert resp.status_code == 200
        visit_id = resp.json()["data"]["id"]
        resp = _post(client, "/api/contact/visits/submit-conclusion",
                     {"visit_id": visit_id, "conclusion": "回访属实，建议联合执法"}, "zhang.san")
        assert resp.status_code == 200

        # 张三立即交接给李四
        resp = _post(client, "/api/contact/authorizations/handover",
                     {"auth_no": auth_no_a, "successor": "li.si"}, "zhang.san")
        assert resp.status_code == 200
        assert resp.json()["data"]["current_handler"] == "li.si"

        # 张三的旧凭据取号被拒
        assert _post(client, "/api/contact/retrieve", {"auth_no": auth_no_a}, "zhang.san").status_code == 403

        # 撤销授权
        resp = _post(client, "/api/contact/authorizations/revoke",
                     {"auth_no": auth_no_a}, "li.si")
        assert resp.status_code == 200

        # 撤销后李四取号同样被拒
        assert _post(client, "/api/contact/retrieve", {"auth_no": auth_no_a}, "li.si").status_code == 403

        # 但在途结论仍可由继任者李四归档，不要求重新拨打
        resp = _post(client, "/api/contact/visits/archive", {"visit_id": visit_id}, "li.si")
        assert resp.status_code == 200
        archived = resp.json()["data"]
        assert archived["status"] == "已归档"
        assert archived["archive"]["auth_no"] == auth_no_a
        assert archived["archive"]["handler"] == "zhang.san"
        assert archived["archive"]["archived_by"] == "li.si"

        # 李四待办已清空
        resp = client.get("/api/contact/todos", headers={"X-Operator": "li.si"})
        assert resp.status_code == 200
        assert resp.json()["data"]["total"] == 0

    def test_todos_distinguish_inflight_and_uncontacted(self, client):
        auth_a = _post(client, "/api/contact/authorizations/grant",
                       {"report_id": 1}, "zhang.san").json()["data"]
        auth_b = _post(client, "/api/contact/authorizations/grant",
                       {"report_id": 2}, "zhang.san").json()["data"]
        visit = _post(client, "/api/contact/visits/record-call",
                      {"auth_no": auth_a["auth_no"]}, "zhang.san").json()["data"]
        _post(client, "/api/contact/visits/submit-conclusion",
              {"visit_id": visit["id"], "conclusion": "结论"}, "zhang.san")
        _post(client, "/api/contact/authorizations/handover",
              {"auth_no": auth_a["auth_no"], "successor": "li.si"}, "zhang.san")
        _post(client, "/api/contact/authorizations/handover",
              {"auth_no": auth_b["auth_no"], "successor": "li.si"}, "zhang.san")

        resp = client.get("/api/contact/todos", headers={"X-Operator": "li.si"})
        data = resp.json()["data"]
        assert len(data["inflight"]) == 1
        assert data["inflight"][0]["todo_type"] == "在途结论待归档"
        assert len(data["uncontacted"]) == 1
        assert data["uncontacted"][0]["todo_type"] == "尚未联系"

    def test_revoke_returns_uncontacted_visit_without_redial(self, client):
        auth = _post(client, "/api/contact/authorizations/grant",
                     {"report_id": 1}, "zhang.san").json()["data"]
        _post(client, "/api/contact/authorizations/revoke",
              {"auth_no": auth["auth_no"]}, "zhang.san")
        resp = client.get(f"/api/contact/visits?auth_no={auth['auth_no']}")
        visit = resp.json()["data"]["items"][0]
        assert visit["status"] == "已退回"
        assert visit["closed_at"] is not None

    def test_duplicate_grant_conflicts(self, client):
        _post(client, "/api/contact/authorizations/grant", {"report_id": 1}, "zhang.san")
        resp = _post(client, "/api/contact/authorizations/grant", {"report_id": 1}, "zhang.san")
        assert resp.status_code == 409

    def test_write_without_identity_forbidden(self, client):
        resp = client.post("/api/contact/authorizations/grant", json={"report_id": 1})
        assert resp.status_code == 403

    def test_visit_not_found_returns_404(self, client):
        resp = _post(client, "/api/contact/visits/archive", {"visit_id": 999}, "zhang.san")
        assert resp.status_code == 404


class TestReportMaskingApi:
    def test_public_report_list_is_masked_by_default(self, client):
        resp = client.get("/api/public_report")
        assert resp.status_code == 200
        for item in resp.json()["items"]:
            assert "*" in item["举报人联系"]
            assert "_full_contact" not in item
            assert item["受理日期"]  # 受理日期照常可见
            assert "处理结论" in item  # 处理结论照常可见

    def test_full_number_only_for_current_handler(self, client):
        auth = _post(client, "/api/contact/authorizations/grant",
                     {"report_id": 1}, "zhang.san").json()["data"]
        resp = client.get("/api/contact/reports/1", headers={"X-Operator": "zhang.san"})
        assert resp.json()["data"]["举报人联系"] == "王先生 13800015678"
        resp = client.get("/api/contact/reports/1", headers={"X-Operator": "wang.wu"})
        assert resp.json()["data"]["举报人联系"] == "王先生 138****5678"

    def test_export_csv_is_masked(self, client):
        _post(client, "/api/contact/authorizations/grant", {"report_id": 1}, "zhang.san")
        # 即使当前是授权经办人，导出清单仍只给脱敏号码，防止文件旁路泄露
        resp = client.get("/api/public_report/export", headers={"X-Operator": "zhang.san"})
        assert resp.status_code == 200
        body = resp.content.decode("utf-8-sig")
        assert "13800015678" not in body
        assert "138****5678" in body

    def test_revoked_auth_no_longer_unmasks(self, client):
        auth = _post(client, "/api/contact/authorizations/grant",
                     {"report_id": 1}, "zhang.san").json()["data"]
        _post(client, "/api/contact/authorizations/revoke",
              {"auth_no": auth["auth_no"]}, "zhang.san")
        resp = client.get("/api/contact/reports/1", headers={"X-Operator": "zhang.san"})
        assert "*" in resp.json()["data"]["举报人联系"]


class TestRectifyContactApi:
    def test_rectify_order_grants_and_archives_visit(self, client):
        # 举报1已受理，先走跨模块流程生成督办单
        resp = client.post("/api/biz/process-public-report/1")
        order = resp.json()["rectify_order_created"]
        assert order is not None

        resp = _post(client, "/api/contact/authorizations/grant-by-rectify",
                     {"rectify_id": order["id"]}, "zhou.jiu")
        assert resp.status_code == 200
        auth = resp.json()["data"]
        assert auth["source"] == "督办整改"

        retrieved = _post(client, "/api/contact/retrieve",
                          {"auth_no": auth["auth_no"]}, "zhou.jiu")
        assert retrieved.json()["data"]["full_contact"] == "王先生 13800015678"

        visit = _post(client, "/api/contact/visits/record-call",
                      {"auth_no": auth["auth_no"], "note": "督办回访"}, "zhou.jiu").json()["data"]
        _post(client, "/api/contact/visits/submit-conclusion",
              {"visit_id": visit["id"], "conclusion": "承诺一周内整改"}, "zhou.jiu")
        archived = _post(client, "/api/contact/visits/archive",
                         {"visit_id": visit["id"]}, "zhou.jiu")
        assert archived.status_code == 200
        assert archived.json()["data"]["archive"]["source"] == "督办整改"

    def test_rectify_without_report_link_rejected(self, client):
        resp = _post(client, "/api/contact/authorizations/grant-by-rectify",
                     {"rectify_id": 1}, "zhou.jiu")
        assert resp.status_code == 409


class TestSwitchUser:
    def test_switch_and_whoami(self, client):
        resp = client.post("/api/contact/switch-user", json={"user": "li.si"})
        assert resp.json()["data"]["current_user"] == "li.si"
        resp = client.get("/api/contact/whoami")
        assert resp.json()["data"]["current_user"] == "li.si"

    def test_todos_without_identity_forbidden(self, client):
        assert client.get("/api/contact/todos").status_code == 403
