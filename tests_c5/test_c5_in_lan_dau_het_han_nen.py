"""In lần đầu tại quầy (FR-12, FR-15) và tác vụ nền giải phóng ghế hết hạn (FR-10)."""
from __future__ import annotations

import threading
import time

from app import expiry

COUNTER_HOLD_MS = 300_000


def test_TC63_counter_first_print_failure_then_reprint(env, clock):
    show = env.published_show()
    t0 = env.base_start - 3 * 60 * 60_000
    clock.set(t0)
    order = env.hold("cashier", show, env.seat_ids[:2], channel="COUNTER").get_json()
    bad = env.pay("cashier", order["order_code"], "TXN-IN63-X", printer_success="no")
    assert bad.status_code == 400 and env.scalar("SELECT COUNT(*) FROM tickets") == 0

    clock.set(t0 + 20_000)
    failed = env.pay("cashier", order["order_code"], "TXN-IN63", printer_success=False).get_json()
    assert failed["outcome"] == "APPROVED" and failed["print_status"] == "FAILED"
    assert len(failed["tickets"]) == 2
    assert env.scalar("SELECT COUNT(*) FROM tickets WHERE printed_at IS NULL") == 2
    assert env.scalar("SELECT actor_id FROM audit_events WHERE action='PRINT_TICKETS' "
                      "AND outcome='FAILED'") == env.accounts["cashier"]

    clock.set(t0 + 40_000)
    code = failed["tickets"][0]
    again = env.client("cashier").post("/api/lookup/tickets/reprint", json={
        "ticket_code": code, "request_code": "RP-IN63", "printer_success": True}).get_json()
    assert again["ticket_code"] == code and again["reprint_count"] == 1
    assert env.scalar("SELECT printed_at FROM tickets WHERE code=?", code) == t0 + 40_000
    assert env.scalar("SELECT COUNT(*) FROM tickets") == 2
    assert env.scalar("SELECT SUM(amount_vnd) FROM payment_events") == 180_000

    ok_order = env.hold("cashier", show, [env.seat_ids[2]], channel="COUNTER").get_json()
    ok = env.pay("cashier", ok_order["order_code"], "TXN-IN63-OK").get_json()
    assert ok["print_status"] == "SUCCESS"
    assert env.scalar("SELECT printed_at FROM tickets WHERE code=?", ok["tickets"][0]) == t0 + 40_000
    online = env.hold("customer", show, [env.seat_ids[3]]).get_json()
    paid = env.pay("customer", online["order_code"], "TXN-IN63-ON").get_json()
    assert "print_status" not in paid
    assert env.scalar("SELECT printed_at FROM tickets WHERE code=?", paid["tickets"][0]) is None


def test_TC64_background_worker_releases_expired_hold_without_requests(env, clock, record_property):
    show = env.published_show()
    now = time.time_ns() // 1_000_000
    clock.set(now - COUNTER_HOLD_MS + 1_000)  # counter hold expiring 1 s from now
    due = env.hold("cashier", show, env.seat_ids[:2], channel="COUNTER").get_json()
    clock.release()
    live = env.hold("customer", show, [env.seat_ids[2]]).get_json()
    expires_at = env.scalar("SELECT expires_at FROM booking_orders WHERE code=?", due["order_code"])

    stop = threading.Event()
    worker = threading.Thread(target=expiry.run_expiry_worker, args=(env.app, stop), daemon=True)
    worker.start()
    released_at = None
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if env.scalar("SELECT state FROM booking_orders WHERE code=?", due["order_code"]) == "EXPIRED":
                released_at = time.time_ns() // 1_000_000
                break
            time.sleep(0.02)
    finally:
        stop.set()
        worker.join(timeout=3)
    assert released_at is not None, "worker did not expire the hold within 5 s"
    lag = released_at - expires_at
    record_property("release_lag_ms", lag)  # stored in the JUnit XML
    assert 0 <= lag < 1_500
    assert env.scalar("SELECT COUNT(*) FROM seat_holds WHERE order_id=(SELECT id FROM booking_orders "
                      "WHERE code=?)", due["order_code"]) == 0
    assert env.scalar("SELECT state FROM booking_orders WHERE code=?", live["order_code"]) == "HELD"
    assert env.scalar("SELECT COUNT(*) FROM seat_holds") == 1
