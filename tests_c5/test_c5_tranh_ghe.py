"""Nhóm GH – sơ đồ ghế, chọn 1–8 ghế, giữ cả đơn và tranh cùng ghế (FR-06–09, NFR-02, A-02)."""
from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from ticket_transaction.db import connect
from ticket_transaction.ticket_service import TicketError, TicketService


def _race(env, jobs):
    """Run HTTP holds at the same moment; jobs = [(who, show, seats, channel)]."""
    barrier = threading.Barrier(len(jobs))

    def run(job):
        who, show, seats, channel = job
        client = env.client(who)
        barrier.wait(timeout=5)
        resp = client.post("/api/orders/hold", json={
            "show_id": show, "seat_ids": seats, "channel": channel})
        return resp.status_code, resp.get_json()

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(run, jobs))


def test_TC10_seat_map_shows_available_held_sold(env):
    show = env.published_show()
    s = env.seat_ids
    sold = env.hold("customer", show, [s[0]]).get_json()
    assert env.pay("customer", sold["order_code"], "TXN-GH01")\
        .get_json()["outcome"] == "APPROVED"
    env.hold("customer2", show, [s[1]])
    states = env.seat_states(show)
    assert states[s[0]] == "SOLD" and states[s[1]] == "HELD" and states[s[2]] == "AVAILABLE"
    assert set(states.values()) == {"SOLD", "HELD", "AVAILABLE"}


@pytest.mark.parametrize("seats,status,error", [
    ([], 400, "INVALID_SEAT_COUNT"),
    ("NINE", 400, "INVALID_SEAT_COUNT"),
    ("DUP", 400, "INVALID_SEAT_COUNT"),
    ("FOREIGN", 409, "INVALID_SEAT"),
])
def test_TC11_invalid_order_rejected_whole_and_holds_nothing(env, seats, status, error):
    show = env.published_show()
    if seats == "NINE":
        seats = _show_seats(env, show)[:9]
        assert len(seats) == 9
    elif seats == "DUP":
        seats = [env.seat_ids[0], env.seat_ids[0]]
    elif seats == "FOREIGN":
        seats = [env.seat_ids[0], 99_999]
    resp = env.hold("customer", show, seats)
    assert resp.status_code == status
    assert resp.get_json()["error"] == error
    assert env.scalar("SELECT COUNT(*) FROM seat_holds") == 0
    assert env.scalar("SELECT COUNT(*) FROM booking_orders") == 0


def _show_seats(env, show):
    conn = env.db()
    try:
        return [r[0] for r in conn.execute(
            "SELECT seat_id FROM showtime_seats WHERE show_id=? ORDER BY seat_id", (show,))]
    finally:
        conn.close()


def test_TC12_order_of_1_and_8_seats_accepted_with_one_deadline(env):
    show = env.published_show()
    one = env.hold("customer", show, [env.seat_ids[0]])
    eight = env.hold("customer2", show, env.seat_ids[1:9])
    assert one.status_code == eight.status_code == 201
    body = eight.get_json()
    assert body["expires_at"] - body["held_at"] == 600_000
    assert body["amount_vnd"] == 8 * 90_000
    assert env.scalar("SELECT COUNT(*) FROM seat_holds") == 9


def test_TC13_two_customers_race_same_seat_one_wins(env):
    show = env.published_show()
    results = []
    for seat in env.seat_ids:  # 10 independent rounds
        results.append(_race(env, [("customer", show, [seat], "ONLINE"),
                                   ("customer2", show, [seat], "ONLINE")]))
    for pair in results:
        codes = sorted(code for code, _ in pair)
        assert codes == [201, 409], pair
        loser = next(body for code, body in pair if code == 409)
        assert loser["error"] == "SEAT_UNAVAILABLE"
    assert env.scalar("SELECT COUNT(*) FROM seat_holds") == len(env.seat_ids)
    assert set(env.seat_states(show).values()) == {"HELD"}


def test_TC14_overlapping_orders_loser_holds_zero_seats(env):
    show = env.published_show()
    a, b, c = env.seat_ids[:3]
    pair = _race(env, [("customer", show, [a, b], "ONLINE"),
                       ("cashier", show, [b, c], "COUNTER")])
    codes = sorted(code for code, _ in pair)
    assert codes == [201, 409], pair
    held = env.seat_states(show)
    winner_seats = {a, b} if pair[0][0] == 201 else {b, c}
    for seat in (a, b, c):
        assert held[seat] == ("HELD" if seat in winner_seats else "AVAILABLE")
    assert env.scalar("SELECT COUNT(*) FROM booking_orders") == 1


def test_TC15_db_level_race_without_write_queue(env):
    """Two connections call the service directly (no Flask queue) – BEGIN IMMEDIATE must serialise."""
    show = env.published_show()
    customer, other = env.accounts["customer"], env.accounts["customer2"]
    rounds = []
    for seat in env.seat_ids:
        barrier = threading.Barrier(2)

        def run(actor):
            conn = connect(str(env.db_path))
            try:
                barrier.wait(timeout=5)
                TicketService(conn).hold_order(show, [seat], "ONLINE", actor)
                return "OK"
            except TicketError as err:
                return err.code
            finally:
                conn.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            rounds.append(sorted(pool.map(run, [customer, other])))
    assert all(r == ["OK", "SEAT_UNAVAILABLE"] for r in rounds), rounds


def test_TC16_sold_seat_cannot_be_held_or_sold_twice(env):
    show = env.published_show()
    seat = env.seat_ids[0]
    order = env.hold("customer", show, [seat]).get_json()
    assert env.pay("customer", order["order_code"], "TXN-GH07")\
        .get_json()["outcome"] == "APPROVED"
    again = env.hold("customer2", show, [seat, env.seat_ids[1]])
    assert again.status_code == 409
    assert env.seat_states(show)[env.seat_ids[1]] == "AVAILABLE"
    conn = env.db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("""INSERT INTO tickets(code,order_id,original_order_id,show_id,seat_id,
                            price_vnd,status,issued_at)
                            SELECT 'TKT-DUP',order_id,original_order_id,show_id,seat_id,
                            price_vnd,'VALID',issued_at FROM tickets LIMIT 1""")
    finally:
        conn.close()
    assert env.scalar("SELECT COUNT(*) FROM tickets WHERE show_id=? AND seat_id=? "
                      "AND status='VALID'", show, seat) == 1


def test_TC17_hold_on_unpublished_show_rejected(env):
    draft = env.create_show(env.base_start + 3 * 86_400_000).get_json()["show_id"]
    resp = env.hold("customer", draft, [env.seat_ids[0]])
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "SHOW_UNAVAILABLE"
