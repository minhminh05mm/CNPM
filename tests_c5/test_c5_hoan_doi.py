"""Nhóm HD – hoàn vé, đổi vé theo A-06 và lịch sử (FR-17, FR-18, NFR-08, MT-05)."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from conftest import DAY_MS, MIN_MS

CUTOFF = 45 * MIN_MS


def _ticket(env, code):
    conn = env.db()
    try:
        return dict(conn.execute("SELECT * FROM tickets WHERE code=?", (code,)).fetchone())
    finally:
        conn.close()


def _seat_of(env, code):
    return _ticket(env, code)["seat_id"]


def test_TC57_refund_45_minute_boundary_printed_checked_in(env, clock):
    show = env.published_show()
    start = env.scalar("SELECT start_at FROM showtimes WHERE id=?", show)
    t1, t2, t3, t4, t5 = env.buy("customer", show, env.seat_ids[:5], "TXN-HD57")
    counter = env.buy("cashier", show, [env.seat_ids[5]], "TXN-HD57-Q", channel="COUNTER")[0]

    # 20:00 show: 19:15:00 is accepted, 19:15:01 is too late.
    clock.set(start - CUTOFF)
    ok = env.ticket_action("customer", "REFUND", t1, "RQ-57-1")
    assert ok.status_code == 200, ok.get_json()
    body = ok.get_json()
    assert body["outcome"] == "COMPLETED" and body["refund_vnd"] == 90_000
    assert body["refund_receipt"].startswith("REF")
    row = _ticket(env, t1)
    assert row["status"] == "REFUNDED" and row["invalidated_at"] == start - CUTOFF
    assert env.seat_states(show)[env.seat_ids[0]] == "AVAILABLE"

    clock.set(start - CUTOFF + 1_000)
    late = env.ticket_action("customer", "REFUND", t2, "RQ-57-2")
    assert late.status_code == 409 and late.get_json()["error"] == "TOO_LATE"
    assert _ticket(env, t2)["status"] == "VALID"

    clock.set(start - 2 * 60 * MIN_MS)
    # Printed ticket: reprinted at the counter, so printed_at is set.
    printed = env.client("cashier").post("/api/lookup/tickets/reprint", json={
        "ticket_code": t3, "request_code": "RP-57", "printer_success": True})
    assert printed.status_code == 200 and _ticket(env, t3)["printed_at"] is not None
    r3 = env.ticket_action("customer", "REFUND", t3, "RQ-57-3")
    assert r3.status_code == 409 and r3.get_json()["error"] == "INVALID_TICKET"
    # Checked-in ticket: the build has no check-in API, so the column is set directly.
    conn = env.db()
    try:
        conn.execute("UPDATE tickets SET checked_in_at=issued_at WHERE code=?", (t4,))
        conn.commit()
    finally:
        conn.close()
    r4 = env.ticket_action("customer", "REFUND", t4, "RQ-57-4")
    assert r4.status_code == 409 and r4.get_json()["error"] == "INVALID_TICKET"
    # Counter ticket is outside the online refund rule; customer cannot even see it.
    assert env.ticket_action("customer", "REFUND", counter, "RQ-57-5").status_code == 404
    r6 = env.ticket_action("manager", "REFUND", counter, "RQ-57-6")
    assert r6.status_code == 409 and r6.get_json()["error"] == "INVALID_TICKET"
    # Another customer's ticket.
    other = env.ticket_action("customer2", "REFUND", t5, "RQ-57-7")
    assert other.status_code == 404 and _ticket(env, t5)["status"] == "VALID"

    # Lost response: same request_code returns the stored result.
    again = env.ticket_action("customer", "REFUND", t1, "RQ-57-1")
    assert again.status_code == 200
    assert again.get_json()["refund_receipt"] == body["refund_receipt"]
    conflict = env.ticket_action("customer", "REFUND", t1, "RQ-57-1", reason="Lý do khác")
    assert conflict.status_code == 409 and conflict.get_json()["error"] == "REQUEST_CODE_CONFLICT"
    twice = env.ticket_action("customer", "REFUND", t1, "RQ-57-8")
    assert twice.status_code == 409 and twice.get_json()["error"] == "INVALID_TICKET"

    assert env.scalar("SELECT COUNT(*) FROM ticket_actions WHERE outcome='COMPLETED'") == 1
    assert env.scalar("SELECT COUNT(*) FROM ticket_actions") == 6
    assert env.scalar("SELECT COUNT(*) FROM tickets WHERE status='VALID'") == 5
    assert env.scalar("SELECT COUNT(*) FROM audit_events WHERE action='REFUND'") == 6


def test_TC58_exchange_only_replaces_when_target_seat_is_secured(env, clock):
    s1 = env.published_show()
    s2 = env.published_show(env.base_start + DAY_MS, price_vnd=120_000)
    film2 = env.client("admin").post("/api/catalog/films", json={
        "title": "Phim khác C5", "duration_min": 90, "is_listed": True}).get_json()["id"]
    s3 = env.published_show(env.base_start + 2 * DAY_MS, film_id=film2)
    sid = env.seat_ids
    t1 = env.buy("customer", s1, [sid[0]], "TXN-HD58-1")[0]
    held = env.hold("customer2", s2, [sid[2]]).get_json()

    def exchange(who, code, req, show, seat):
        return env.ticket_action(who, "EXCHANGE", code, req, target_show_id=show, target_seat_id=seat)

    before = env.snapshot()
    for show, seat, err in ((s3, sid[0], "INVALID_TARGET"), (s1, sid[1], "INVALID_TARGET"),
                            (s2, sid[2], "SEAT_UNAVAILABLE")):
        r = exchange("customer", t1, f"RQ-58-{show}-{seat}", show, seat)
        assert r.status_code == 409 and r.get_json()["error"] == err
    after = env.snapshot()
    assert after["ticket_rows"] == before["ticket_rows"] and after["tickets"] == before["tickets"]
    assert env.seat_states(s2)[sid[2]] == "HELD", held

    ok = exchange("customer", t1, "RQ-58-OK", s2, sid[0])
    assert ok.status_code == 200, ok.get_json()
    body = ok.get_json()
    assert body["outcome"] == "COMPLETED" and body["new_price_vnd"] == 120_000
    old, new = _ticket(env, t1), _ticket(env, body["replacement_code"])
    assert old["status"] == "EXCHANGED"
    assert (new["status"], new["show_id"], new["seat_id"], new["price_vnd"]) == ("VALID", s2, sid[0], 120_000)
    assert new["replaces_ticket_id"] == old["id"] and new["original_order_id"] == old["original_order_id"]
    assert env.seat_states(s1)[sid[0]] == "AVAILABLE" and env.seat_states(s2)[sid[0]] == "SOLD"
    retry = exchange("customer", t1, "RQ-58-OK", s2, sid[0])
    assert retry.get_json()["replacement_code"] == body["replacement_code"]
    assert env.scalar("SELECT COUNT(*) FROM tickets") == after["tickets"] + 1

    # Two customers exchange into the same target seat at the same time, 4 rounds.
    mine = env.buy("customer", s1, sid[1:2] + sid[3:6], "TXN-HD58-2")
    theirs = env.buy("customer2", s1, sid[6:10], "TXN-HD58-3")
    rounds = []
    for k in range(4):
        target = sid[3 + k]
        barrier = threading.Barrier(2)

        def go(args):
            who, code = args
            barrier.wait(timeout=5)
            r = exchange(who, code, f"RQ-58-R{k}-{who}", s2, target)
            return who, code, r.status_code, r.get_json().get("outcome"), r.get_json().get("error")

        with ThreadPoolExecutor(2) as pool:
            res = list(pool.map(go, [("customer", mine[k]), ("customer2", theirs[k])]))
        rounds.append(sorted((r[3], r[4]) for r in res))
        for who, code, status, outcome, _ in res:
            expected = "EXCHANGED" if outcome == "COMPLETED" else "VALID"
            assert _ticket(env, code)["status"] == expected
    assert rounds == [[("COMPLETED", None), ("REJECTED", "SEAT_UNAVAILABLE")]] * 4, rounds

    # 44:59 before the show is too late for an exchange as well.
    late_ticket = env.buy("customer", s1, [sid[0]], "TXN-HD58-4")[0]
    start = env.scalar("SELECT start_at FROM showtimes WHERE id=?", s1)
    clock.set(start - 45 * MIN_MS + 1_000)
    late = exchange("customer", late_ticket, "RQ-58-LATE", s2, sid[9])
    assert late.status_code == 409 and late.get_json()["error"] == "TOO_LATE"
    assert _ticket(env, late_ticket)["status"] == "VALID"
    # 3 rejected + 1 completed + 8 concurrent + 1 late = 13 processed requests, each logged once.
    assert env.scalar("SELECT COUNT(*) FROM ticket_actions WHERE kind='EXCHANGE'") == 13
    assert env.scalar("SELECT COUNT(*) FROM audit_events WHERE action='EXCHANGE'") == 13
    assert env.scalar("SELECT COUNT(*) FROM ticket_actions WHERE kind='EXCHANGE' "
                      "AND outcome='COMPLETED'") == 5


def test_TC61_history_and_audit_for_refund_and_exchange(env, clock):
    s1 = env.published_show()
    s2 = env.published_show(env.base_start + DAY_MS)
    start = env.scalar("SELECT start_at FROM showtimes WHERE id=?", s1)
    t1, t2, t3 = env.buy("customer", s1, env.seat_ids[:3], "TXN-HD61")
    assert env.ticket_action("customer", "REFUND", t1, "RQ-61-1", reason="Bận việc").status_code == 200
    assert env.ticket_action("manager", "EXCHANGE", t2, "RQ-61-2", reason="Khách gọi tổng đài",
                             target_show_id=s2, target_seat_id=env.seat_ids[5]).status_code == 200
    clock.set(start - 30 * MIN_MS)
    assert env.ticket_action("customer", "REFUND", t3, "RQ-61-3", reason="Muộn").status_code == 409
    clock.release()

    before = env.snapshot()
    for who, status in ((None, 401), ("customer", 403), ("cashier", 403), ("scheduler", 403),
                        ("admin", 403), ("inactive_manager", 403)):
        assert env.client(who).get("/api/ticket-actions/history").status_code == status, who
    assert env.snapshot() == before

    rows = env.client("manager").get("/api/ticket-actions/history").get_json()["actions"]
    by_ticket = {r["ticket_code"]: r for r in rows}
    assert set(by_ticket) == {t1, t2, t3}
    for r in rows:
        for key in ("kind", "outcome", "happened_at", "reason", "username", "result_code"):
            assert r[key] is not None, (key, r)
    assert (by_ticket[t1]["username"], by_ticket[t1]["kind"], by_ticket[t1]["outcome"],
            by_ticket[t1]["refund_vnd"]) == ("customer", "REFUND", "COMPLETED", 90_000)
    assert by_ticket[t1]["refund_receipt"].startswith("REF")
    assert (by_ticket[t2]["username"], by_ticket[t2]["kind"], by_ticket[t2]["reason"]) == \
        ("manager", "EXCHANGE", "Khách gọi tổng đài")
    assert by_ticket[t2]["replacement_code"]
    assert (by_ticket[t3]["outcome"], by_ticket[t3]["result_code"]) == ("REJECTED", "TOO_LATE")
    only = env.client("manager").get("/api/ticket-actions/history", query_string={"code": t2})
    assert [r["ticket_code"] for r in only.get_json()["actions"]] == [t2]

    conn = env.db()
    try:
        audit = [tuple(r) for r in conn.execute(
            "SELECT action, actor_id, entity_code, outcome, request_code FROM audit_events "
            "WHERE action IN ('REFUND','EXCHANGE') ORDER BY id")]
    finally:
        conn.close()
    a = env.accounts
    assert audit == [("REFUND", a["customer"], t1, "COMPLETED", "RQ-61-1"),
                     ("EXCHANGE", a["manager"], t2, "COMPLETED", "RQ-61-2"),
                     ("REFUND", a["customer"], t3, "TOO_LATE", "RQ-61-3")]
