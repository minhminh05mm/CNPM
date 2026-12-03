"""Nhóm HH/TT – hết hạn giữ ghế, thanh toán, thanh toán muộn, mất phản hồi (FR-10–13, NFR-04, NFR-05, A-03)."""
from __future__ import annotations

COUNTER_MS, ONLINE_MS = 300_000, 600_000


def _hold_at(env, clock, at, who, show, seats, channel="ONLINE"):
    clock.set(at)
    resp = env.hold(who, show, seats, channel)
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def _order_state(env, code):
    return env.scalar("SELECT state FROM booking_orders WHERE code=?", code)


# ---------------------------------------------------------------- hết hạn
def test_TC18_counter_hold_valid_at_299999_released_at_300000(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "cashier", show, env.seat_ids[:3], "COUNTER")
    assert order["expires_at"] == t0 + COUNTER_MS
    clock.set(t0 + COUNTER_MS - 1)
    assert [env.seat_states(show)[s] for s in env.seat_ids[:3]] == ["HELD"] * 3
    clock.set(t0 + COUNTER_MS)
    assert [env.seat_states(show)[s] for s in env.seat_ids[:3]] == ["AVAILABLE"] * 3
    assert _order_state(env, order["order_code"]) == "EXPIRED"
    assert env.scalar("SELECT COUNT(*) FROM seat_holds") == 0


def test_TC19_online_hold_valid_at_599s_released_at_600s(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, env.seat_ids[:2])
    assert order["expires_at"] == t0 + ONLINE_MS
    clock.set(t0 + 599_000)
    assert env.seat_states(show)[env.seat_ids[0]] == "HELD"
    clock.set(t0 + ONLINE_MS)
    states = env.seat_states(show)
    assert states[env.seat_ids[0]] == states[env.seat_ids[1]] == "AVAILABLE"
    assert _order_state(env, order["order_code"]) == "EXPIRED"


def test_TC20_counter_payment_after_300s_rejected_no_ticket(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "cashier", show, [env.seat_ids[0]], "COUNTER")
    clock.set(t0 + COUNTER_MS)
    resp = env.pay("cashier", order["order_code"], "TXN-HH03")
    assert resp.get_json()["outcome"] == "REJECTED_EXPIRED"
    assert env.scalar("SELECT COUNT(*) FROM tickets") == 0
    assert env.scalar("SELECT amount_vnd FROM payment_events") == 0


def test_TC21_expired_seat_can_be_taken_by_another_order(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    _hold_at(env, clock, t0, "cashier", show, [env.seat_ids[0]], "COUNTER")
    clock.set(t0 + COUNTER_MS)
    assert env.hold("customer", show, [env.seat_ids[0]]).status_code == 201


# ---------------------------------------------------------------- thanh toán
def test_TC22_payment_in_time_issues_one_ticket_per_seat(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, env.seat_ids[:3])
    clock.set(t0 + 30_000)
    body = env.pay("customer", order["order_code"], "TXN-TT01").get_json()
    assert body["outcome"] == "APPROVED" and len(body["tickets"]) == 3
    assert len(set(body["tickets"])) == 3
    conn = env.db()
    try:
        rows = conn.execute("""SELECT t.code, t.price_vnd, s.film_title, s.room_name, ss.seat_label
                               FROM tickets t JOIN showtimes s ON s.id=t.show_id
                               JOIN showtime_seats ss ON ss.show_id=t.show_id AND ss.seat_id=t.seat_id
                               WHERE t.status='VALID'""").fetchall()
        assert len(rows) == 3 and all(r["price_vnd"] == 90_000 and r["film_title"] for r in rows)
        assert conn.execute("SELECT amount_vnd FROM payment_events").fetchone()[0] == 270_000
    finally:
        conn.close()
    assert {env.seat_states(show)[s] for s in env.seat_ids[:3]} == {"SOLD"}


def test_TC23_declined_payment_keeps_deadline_then_retry_succeeds(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[0]])
    clock.set(t0 + 100_000)
    declined = env.pay("customer", order["order_code"], "TXN-TT02-A", "FAILED").get_json()
    assert declined["outcome"] == "DECLINED" and declined["tickets"] == []
    assert declined["expires_at"] == t0 + ONLINE_MS
    assert declined["remaining_ms"] == ONLINE_MS - 100_000
    assert env.seat_states(show)[env.seat_ids[0]] == "HELD"
    clock.set(t0 + 200_000)
    retry = env.pay("customer", order["order_code"], "TXN-TT02-B").get_json()
    assert retry["outcome"] == "APPROVED" and len(retry["tickets"]) == 1


def test_TC24_same_transaction_code_replays_recorded_result(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, env.seat_ids[:2])
    clock.set(t0 + 10_000)
    first = env.pay("customer", order["order_code"], "TXN-TT03").get_json()
    second = env.pay("customer", order["order_code"], "TXN-TT03").get_json()
    assert first == second
    assert env.scalar("SELECT COUNT(*) FROM tickets") == 2
    assert env.scalar("SELECT COUNT(*) FROM payment_events") == 1
    assert env.scalar("SELECT SUM(amount_vnd) FROM payment_events") == 180_000
    other = env.pay("customer", order["order_code"], "TXN-TT03-NEW")
    assert other.status_code == 409 and other.get_json()["error"] == "ORDER_FINALIZED"


def test_TC25_transaction_code_bound_to_its_order(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    a = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[0]])
    b = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[1]])
    assert env.pay("customer", a["order_code"], "TXN-TT04").status_code == 200
    reuse = env.pay("customer", b["order_code"], "TXN-TT04")
    assert reuse.status_code == 409 and reuse.get_json()["error"] == "TRANSACTION_ORDER_MISMATCH"


def test_TC26_lost_response_order_lookup_shows_recorded_result(env, clock):
    """Client loses the pay response; GET order returns the stored state, replay returns same tickets."""
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[0]])
    clock.set(t0 + 20_000)
    env.pay("customer", order["order_code"], "TXN-TT05")  # response "lost"
    detail = env.client("customer").get(f"/api/orders/{order['order_code']}").get_json()
    assert detail["status"] == "PAID" and len(detail["tickets"]) == 1
    replay = env.pay("customer", order["order_code"], "TXN-TT05").get_json()
    assert replay["tickets"] == [detail["tickets"][0]["code"]]
    assert env.scalar("SELECT COUNT(*) FROM tickets") == 1


# ---------------------------------------------------------------- thanh toán muộn
def test_TC27_online_payment_at_599s_approved(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, env.seat_ids[:2])
    clock.set(t0 + 599_000)
    assert env.pay("customer", order["order_code"], "TXN-TM01").get_json()["outcome"] == "APPROVED"


def test_TC28_payment_at_exactly_600s_all_seats_free_approved(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, env.seat_ids[:3])
    clock.set(t0 + ONLINE_MS)
    body = env.pay("customer", order["order_code"], "TXN-TM02").get_json()
    assert body["outcome"] == "APPROVED" and len(body["tickets"]) == 3
    assert env.scalar("SELECT received_at FROM payment_events") == t0 + ONLINE_MS


def test_TC29_payment_at_600s_one_seat_lost_whole_order_refund(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    s = env.seat_ids
    order = _hold_at(env, clock, t0, "customer", show, [s[0], s[1], s[2]])
    clock.set(t0 + ONLINE_MS)
    assert env.hold("customer2", show, [s[1]]).status_code == 201  # takes one released seat
    body = env.pay("customer", order["order_code"], "TXN-TM03").get_json()
    assert body["outcome"] == "REFUND_REQUIRED" and body["tickets"] == []
    assert _order_state(env, order["order_code"]) == "REFUND_REQUIRED"
    assert env.scalar("SELECT COUNT(*) FROM tickets") == 0
    assert env.scalar("SELECT amount_vnd FROM payment_events") == 270_000
    states = env.seat_states(show)
    assert states[s[0]] == states[s[2]] == "AVAILABLE" and states[s[1]] == "HELD"


def test_TC30_payment_after_600s_seats_free_approved(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[0]])
    clock.set(t0 + ONLINE_MS + 45_000)
    assert env.seat_states(show)[env.seat_ids[0]] == "AVAILABLE"
    assert env.pay("customer", order["order_code"], "TXN-TM04").get_json()["outcome"] == "APPROVED"


def test_TC31_payment_after_600s_seat_sold_refund(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[0]])
    clock.set(t0 + ONLINE_MS + 1_000)
    other = env.hold("cashier", show, [env.seat_ids[0]], "COUNTER").get_json()
    assert env.pay("cashier", other["order_code"], "TXN-TM05-C").get_json()["outcome"] == "APPROVED"
    clock.set(t0 + ONLINE_MS + 5_000)
    late = env.pay("customer", order["order_code"], "TXN-TM05").get_json()
    assert late["outcome"] == "REFUND_REQUIRED"
    assert env.scalar("SELECT COUNT(*) FROM tickets WHERE status='VALID'") == 1


def test_TC32_late_payment_on_cancelled_show_refund(env, clock):
    show = env.published_show()
    t0 = 1_900_000_000_000
    order = _hold_at(env, clock, t0, "customer", show, [env.seat_ids[0]])
    rev = env.scalar("SELECT revision FROM showtimes WHERE id=?", show)
    cancel = env.client("scheduler").post(f"/api/showtimes/{show}/cancel",
                                          json={"revision": rev, "reason": "Đổi lịch"})
    assert cancel.status_code == 200
    clock.set(t0 + 10_000)
    body = env.pay("customer", order["order_code"], "TXN-TM06").get_json()
    assert body["outcome"] == "REFUND_REQUIRED" and body["tickets"] == []
