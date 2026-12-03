"""Nhóm PQ2 – phân quyền cho quản trị, hoàn/đổi, lịch sử, báo cáo (NFR-03, FR-16)."""
from __future__ import annotations

import pytest

from conftest import login_as

WHO = ["anonymous", "inactive_admin", "inactive_manager", "admin", "scheduler", "manager",
       "cashier", "customer", "customer2"]


def _setup(env):
    show = env.published_show()
    ticket = env.buy("customer", show, [env.seat_ids[0]], "TXN-PQ2")[0]
    return dict(show=show, ticket=ticket)


# name -> (allowed roles, request builder)
ENDPOINTS = {
    "catalog_read": ({"admin"}, lambda c, e, d: c.get("/api/catalog")),
    "film_create": ({"admin"}, lambda c, e, d: c.post("/api/catalog/films", json={
        "title": "Phim PQ", "duration_min": 95, "is_listed": True})),
    "room_create": ({"admin"}, lambda c, e, d: c.post("/api/catalog/rooms", json={
        "name": "Phòng PQ", "is_active": True})),
    "seat_create": ({"admin"}, lambda c, e, d: c.post(f"/api/catalog/rooms/{e.room_id}/seats", json={
        "label": "Z9", "is_enabled": True})),
    "account_deactivate": ({"admin"}, lambda c, e, d: c.put(
        f"/api/catalog/accounts/{e.accounts['cashier2']}", json={
            "username": "cashier2", "role": "CASHIER", "is_active": False})),
    "report": ({"manager"}, lambda c, e, d: c.get("/api/reports")),
    "history": ({"manager"}, lambda c, e, d: c.get("/api/ticket-actions/history")),
    "refund": ({"customer", "manager"}, lambda c, e, d: c.post("/api/ticket-actions", json={
        "kind": "REFUND", "ticket_code": d["ticket"], "request_code": f"RQ-PQ2-{id(c)}",
        "reason": "Kiểm tra quyền"})),
    "page_catalog": ({"admin"}, lambda c, e, d: c.get("/catalog")),
    "page_reports": ({"manager"}, lambda c, e, d: c.get("/reports")),
    "page_changes": ({"customer", "customer2", "manager"}, lambda c, e, d: c.get("/changes")),
}


@pytest.mark.parametrize("name", list(ENDPOINTS))
def test_TC62_denied_without_login_or_role_and_data_unchanged(env, name):
    allowed, call = ENDPOINTS[name]
    data = _setup(env)
    seen = {}
    for who in WHO:
        if who in allowed:
            continue
        before = env.snapshot()
        resp = call(env.client(None if who == "anonymous" else who), env, data)
        seen[who] = resp.status_code
        if name.startswith("page_") and who == "anonymous":
            assert resp.status_code == 302 and "/login" in resp.headers["Location"], who
        elif name == "refund" and who == "customer2":
            assert resp.status_code == 404, "ticket of another customer is not visible"
        elif who == "anonymous":
            assert resp.status_code == 401, (who, resp.status_code)
        else:
            assert resp.status_code == 403, (who, resp.status_code)
        assert env.snapshot() == before, f"{name} by {who} changed data"
    for who in sorted(allowed):
        resp = call(env.client(who), env, data)
        assert resp.status_code in (200, 201), (who, resp.status_code, resp.get_data(as_text=True)[:200])
        if name == "refund":
            break  # the ticket is refunded once; the other allowed role was checked by TC-57/TC-61


def test_TC62_last_active_admin_and_immediate_deactivation(env):
    admin = env.client("admin")
    me = env.accounts["admin"]
    for body in ({"username": "admin", "role": "ADMIN", "is_active": False},
                 {"username": "admin", "role": "MANAGER", "is_active": True}):
        r = admin.put(f"/api/catalog/accounts/{me}", json=body)
        assert r.status_code == 409 and r.get_json()["error"] == "LAST_ADMIN"
    short = admin.post("/api/catalog/accounts", json={
        "username": "admin2", "role": "ADMIN", "is_active": True, "password": "short"})
    assert short.status_code == 400
    second = admin.post("/api/catalog/accounts", json={
        "username": "admin2", "role": "ADMIN", "is_active": True, "password": "admin2-password"})
    assert second.status_code == 201
    assert admin.put(f"/api/catalog/accounts/{me}", json={
        "username": "admin", "role": "ADMIN", "is_active": False}).status_code == 200
    # The deactivated session loses access on its next request.
    assert admin.get("/api/catalog").status_code == 403
    show = env.published_show()
    admin2 = env.client(None)
    login_as(admin2, second.get_json()["id"])
    assert admin2.put(f"/api/catalog/accounts/{env.accounts['customer2']}", json={
        "username": "customer2", "role": "CUSTOMER", "is_active": False}).status_code == 200
    held = env.hold("customer2", show, [env.seat_ids[0]])
    assert held.status_code == 403
    assert env.scalar("SELECT COUNT(*) FROM booking_orders") == 0
