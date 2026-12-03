"""Nhóm IV/PQ/NK – tra vé, in lại, phân quyền và nhật ký (FR-14–16, NFR-03, NFR-08, A-01)."""
from __future__ import annotations

import pytest


def _sold_ticket(env, seats=1, txn="TXN-IV"):
    show = env.published_show()
    order = env.hold("customer", show, env.seat_ids[:seats]).get_json()
    body = env.pay("customer", order["order_code"], txn).get_json()
    assert body["outcome"] == "APPROVED"
    return show, order["order_code"], body["tickets"]


def _reprint(env, code, request_code, who="cashier", printer_success=True):
    return env.client(who).post("/api/lookup/tickets/reprint", json={
        "ticket_code": code, "request_code": request_code, "printer_success": printer_success})


# ---------------------------------------------------------------- tra cứu, in lại
def test_TC33_lookup_by_ticket_code_and_transaction_code(env):
    _, order_code, tickets = _sold_ticket(env, seats=2, txn="TXN-IV01")
    cashier = env.client("cashier")
    by_ticket = cashier.get("/api/lookup/tickets", query_string={"ticket_code": tickets[0]})
    assert by_ticket.status_code == 200
    row = by_ticket.get_json()["tickets"][0]
    assert row["ticket_code"] == tickets[0] and row["status"] == "VALID"
    by_txn = cashier.get("/api/lookup/tickets", query_string={"transaction_code": "TXN-IV01"})
    assert sorted(t["ticket_code"] for t in by_txn.get_json()["tickets"]) == sorted(tickets)
    both = cashier.get("/api/lookup/tickets",
                       query_string={"ticket_code": tickets[0], "transaction_code": "TXN-IV01"})
    assert both.status_code == 400
    missing = cashier.get("/api/lookup/tickets", query_string={"ticket_code": "TKT-NONE"})
    assert missing.status_code == 200 and missing.get_json()["tickets"] == []
    _ = order_code


def test_TC34_print_failure_then_reprint_keeps_code_order_and_amount(env):
    _, order_code, tickets = _sold_ticket(env, txn="TXN-IV02")
    code = tickets[0]
    before = env.snapshot()
    failed = _reprint(env, code, "RP-IV02-FAIL", printer_success=False)
    assert failed.status_code == 503 and failed.get_json()["error"] == "PRINT_FAILED"
    assert env.snapshot() == before, "failed print must not change data"
    ok = _reprint(env, code, "RP-IV02-1").get_json()
    assert ok["ticket_code"] == code and ok["reprint_count"] == 1
    assert ok["original_order_code"] == order_code and ok["price_vnd"] == 90_000
    second = _reprint(env, code, "RP-IV02-2").get_json()
    assert second["reprint_count"] == 2
    assert env.scalar("SELECT COUNT(*) FROM tickets") == 1
    assert env.scalar("SELECT status FROM tickets WHERE code=?", code) == "VALID"
    assert env.scalar("SELECT SUM(amount_vnd) FROM payment_events") == 90_000
    assert env.scalar("SELECT COUNT(*) FROM payment_events") == 1


def test_TC35_reprint_request_code_is_idempotent(env):
    _, _, tickets = _sold_ticket(env, txn="TXN-IV03")
    first = _reprint(env, tickets[0], "RP-IV03").get_json()
    again = _reprint(env, tickets[0], "RP-IV03").get_json()
    assert first["reprint_count"] == again["reprint_count"] == 1
    assert again["idempotent_replay"] is True
    assert env.scalar("SELECT reprint_count FROM tickets WHERE code=?", tickets[0]) == 1


def test_TC36_ticket_of_cancelled_show_not_reprintable(env):
    show, _, tickets = _sold_ticket(env, txn="TXN-IV04")
    rev = env.scalar("SELECT revision FROM showtimes WHERE id=?", show)
    assert env.client("manager").post(f"/api/showtimes/{show}/cancel",
                                      json={"revision": rev, "reason": "Hủy"}).status_code == 200
    resp = _reprint(env, tickets[0], "RP-IV04")
    assert resp.status_code == 409 and resp.get_json()["error"] == "TICKET_NOT_REPRINTABLE"
    assert env.scalar("SELECT reprint_count FROM tickets WHERE code=?", tickets[0]) == 0


# ---------------------------------------------------------------- phân quyền
ENDPOINTS = [
    # (name, method, path builder, body builder, allowed roles)
    ("create_showtime", "post", lambda c: "/api/showtimes",
     lambda c: {"film_id": c["film"], "room_id": c["room"], "start_at": c["start"],
                "price_vnd": 90_000}, {"scheduler"}),
    ("publish_showtime", "post", lambda c: f"/api/showtimes/{c['draft']}/publish",
     lambda c: {"revision": 1}, {"scheduler"}),
    ("cancel_sold_show", "post", lambda c: f"/api/showtimes/{c['show']}/cancel",
     lambda c: {"revision": c["rev"], "reason": "Kiểm thử quyền"}, {"manager"}),
    ("hold_online", "post", lambda c: "/api/orders/hold",
     lambda c: {"show_id": c["show"], "seat_ids": [c["free"]], "channel": "ONLINE"},
     {"customer", "customer2"}),
    ("hold_counter", "post", lambda c: "/api/orders/hold",
     lambda c: {"show_id": c["show"], "seat_ids": [c["free"]], "channel": "COUNTER"}, {"cashier"}),
    ("pay_other_order", "post", lambda c: f"/api/orders/{c['held']}/pay",
     lambda c: {"transaction_code": "TXN-PQ", "payment_result": "SUCCESS"}, {"customer"}),
    ("lookup_ticket", "get", lambda c: f"/api/lookup/tickets?ticket_code={c['ticket']}",
     None, {"cashier"}),
    ("reprint_ticket", "post", lambda c: "/api/lookup/tickets/reprint",
     lambda c: {"ticket_code": c["ticket"], "request_code": "RP-PQ"}, {"cashier"}),
]
WHO = ["anonymous", "inactive_cashier", "admin", "scheduler", "manager", "cashier",
       "customer2", "customer"]


@pytest.fixture
def perm_ctx(env):
    show, _, tickets = _sold_ticket(env, txn="TXN-PQ-BASE")
    held = env.hold("customer", show, [env.seat_ids[1]]).get_json()["order_code"]
    draft = env.create_show(env.base_start + 7 * 86_400_000).get_json()["show_id"]
    return dict(show=show, ticket=tickets[0], held=held, draft=draft, free=env.seat_ids[5],
                film=env.film_id, room=env.room_id, start=env.base_start + 9 * 86_400_000,
                rev=env.scalar("SELECT revision FROM showtimes WHERE id=?", show))


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
def test_TC37_server_rejects_unauthenticated_and_wrong_role(env, perm_ctx, endpoint):
    name, method, path, body, allowed = endpoint
    for who in WHO:
        if who in allowed:
            continue
        before = env.snapshot()
        client = env.client(None if who == "anonymous" else who)
        kwargs = {"json": body(perm_ctx)} if body else {}
        resp = getattr(client, method)(path(perm_ctx), **kwargs)
        expected = 401 if who == "anonymous" else 403
        if who == "inactive_cashier" and name in ("lookup_ticket", "reprint_ticket",
                                                  "create_showtime", "publish_showtime",
                                                  "cancel_sold_show"):
            expected = (401, 403)
        assert resp.status_code in (expected if isinstance(expected, tuple) else (expected,)), \
            f"{name} as {who}: {resp.status_code} {resp.get_json()}"
        assert env.snapshot() == before, f"{name} as {who} changed data"


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
def test_TC38_allowed_role_succeeds(env, perm_ctx, endpoint):
    name, method, path, body, allowed = endpoint
    who = sorted(allowed)[0]
    client = env.client(who)
    kwargs = {"json": body(perm_ctx)} if body else {}
    resp = getattr(client, method)(path(perm_ctx), **kwargs)
    assert resp.status_code in (200, 201), f"{name} as {who}: {resp.get_json()}"


# ---------------------------------------------------------------- nhật ký
def test_TC39_audit_trail_for_schedule_sale_and_reprint(env):
    show, order_code, tickets = _sold_ticket(env, txn="TXN-NK01")
    a = env.create_show(env.base_start + 4 * 86_400_000).get_json()
    env.client("scheduler").put(f"/api/showtimes/{a['show_id']}",
                                json={"revision": 1, "price_vnd": 80_000})
    _reprint(env, tickets[0], "RP-NK01")
    conn = env.db()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT happened_at,actor_id,source,action,entity_type,entity_code,outcome,"
            "request_code,reprint_count FROM audit_events ORDER BY id")]
    finally:
        conn.close()
    actions = {r["action"] for r in rows}
    for needed in ("CREATE_SHOWTIME", "UPDATE_SHOWTIME", "PUBLISH_SHOWTIME",
                   "HOLD_ORDER", "PAYMENT", "REPRINT_TICKET"):
        assert needed in actions, f"missing audit action {needed}: {sorted(actions)}"
    for r in rows:
        assert r["happened_at"] > 0 and r["action"] and r["entity_code"]
        if r["source"] == "USER":
            assert r["actor_id"] is not None
    reprint = next(r for r in rows if r["action"] == "REPRINT_TICKET")
    assert reprint["actor_id"] == env.accounts["cashier"]
    assert reprint["entity_code"] == tickets[0] and reprint["reprint_count"] == 1
    payment = next(r for r in rows if r["action"] == "PAYMENT")
    assert payment["entity_code"] == order_code and payment["outcome"] == "APPROVED"
    _ = show
