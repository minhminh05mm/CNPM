"""Nhóm LC/TL – lập lịch, lịch xung đột, công bố, hủy suất và tra lịch (FR-03, FR-04, FR-05, A-05)."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from conftest import DAY_MS, FILM_MINUTES, MIN_MS

FILM_MS = FILM_MINUTES * MIN_MS


def test_TC01_buffer_14_minutes_rejected_15_minutes_accepted(env):
    first = env.create_show(env.base_start)
    assert first.status_code == 201
    end_first = first.get_json()["end_at"]

    at_14 = env.create_show(end_first + 14 * MIN_MS)
    assert at_14.status_code == 409
    assert at_14.get_json()["error"] == "SCHEDULE_CONFLICT"
    assert at_14.get_json()["details"]["conflict_show_ids"] == [first.get_json()["show_id"]]

    at_15 = env.create_show(end_first + 15 * MIN_MS)
    assert at_15.status_code == 201
    assert env.scalar("SELECT COUNT(*) FROM showtimes") == 2


def test_TC02_overlap_same_room_rejected_other_room_unaffected(env):
    assert env.create_show(env.base_start).status_code == 201
    overlap = env.create_show(env.base_start + 30 * MIN_MS)
    assert overlap.status_code == 409
    before_first = env.create_show(env.base_start - FILM_MS - 14 * MIN_MS)
    assert before_first.status_code == 409, "buffer must also apply before the existing show"
    conn = env.db()
    try:
        room2 = conn.execute("INSERT INTO rooms(name,is_active) VALUES('Phòng phụ',1)").lastrowid
        conn.execute("INSERT INTO seats(room_id,label,is_enabled) VALUES(?, 'B1', 1)", (room2,))
        conn.commit()
    finally:
        conn.close()
    assert env.create_show(env.base_start, room_id=room2).status_code == 201


def test_TC03_edit_into_conflict_rejected_and_show_unchanged(env):
    a = env.create_show(env.base_start).get_json()
    b = env.create_show(env.base_start + DAY_MS).get_json()
    before = env.snapshot()["show_rows"]
    resp = env.client("scheduler").put(f"/api/showtimes/{b['show_id']}", json={
        "revision": b["revision"], "start_at": a["end_at"] + 5 * MIN_MS})
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "SCHEDULE_CONFLICT"
    assert env.snapshot()["show_rows"] == before


def test_TC04_publish_rechecks_latest_film_duration(env):
    a = env.create_show(env.base_start).get_json()
    b = env.create_show(a["end_at"] + 15 * MIN_MS).get_json()
    # Film duration changes after drafting, through the FR-01 admin API.
    edited = env.client("admin").put(f"/api/catalog/films/{env.film_id}", json={
        "title": "Phim kiểm thử C5", "duration_min": FILM_MINUTES + 10, "is_listed": True})
    assert edited.status_code == 200
    pub_a = env.publish(a["show_id"], a["revision"])
    assert pub_a.status_code == 409
    assert pub_a.get_json()["error"] == "SCHEDULE_CONFLICT"
    assert env.scalar("SELECT state FROM showtimes WHERE id=?", a["show_id"]) == "DRAFT"
    assert env.client().get("/api/showtimes/published").get_json()["showtimes"] == []
    _ = b


def test_TC05_concurrent_conflicting_creates_write_at_most_one(env):
    rounds, outcomes = 10, []
    for r in range(rounds):
        start = env.base_start + r * DAY_MS
        barrier = threading.Barrier(2)

        def worker(offset):
            client = env.client("scheduler")
            barrier.wait(timeout=5)
            return env_post(client, start + offset)

        def env_post(client, s):
            return client.post("/api/showtimes", json={
                "film_id": env.film_id, "room_id": env.room_id,
                "start_at": s, "price_vnd": 90_000}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(worker, [0, 10 * MIN_MS]))
        outcomes.append(codes)
    assert all(codes == [201, 409] for codes in outcomes), outcomes
    assert env.scalar("SELECT COUNT(*) FROM showtimes") == rounds


def test_TC06_stale_revision_publish_rejected(env):
    a = env.create_show(env.base_start).get_json()
    edit = env.client("scheduler").put(f"/api/showtimes/{a['show_id']}", json={
        "revision": a["revision"], "price_vnd": 95_000})
    assert edit.status_code == 200
    stale = env.publish(a["show_id"], a["revision"])
    assert stale.status_code == 409
    assert stale.get_json()["error"] == "STALE_REVISION"


def test_TC07_cancel_sold_show_requires_manager_and_flags_tickets(env, clock):
    show = env.published_show()
    order =env.hold("customer", show, [env.seat_ids[0], env.seat_ids[1]]).get_json()
    assert env.pay("customer", order["order_code"], "TXN-LC07")\
        .get_json()["outcome"] == "APPROVED"
    pending = env.hold("customer2", show, [env.seat_ids[2]]).get_json()
    revision = env.scalar("SELECT revision FROM showtimes WHERE id=?", show)

    denied = env.client("scheduler").post(f"/api/showtimes/{show}/cancel",
                                          json={"revision": revision, "reason": "Sự cố máy chiếu"})
    assert denied.status_code == 403
    no_reason = env.client("manager").post(f"/api/showtimes/{show}/cancel",
                                           json={"revision": revision, "reason": " "})
    assert no_reason.status_code == 400

    ok = env.client("manager").post(f"/api/showtimes/{show}/cancel",
                                    json={"revision": revision, "reason": "Sự cố máy chiếu"})
    assert ok.status_code == 200 and ok.get_json()["affected_tickets"] == 2
    assert env.scalar("SELECT state FROM showtimes WHERE id=?", show) == "CANCELLED"
    assert env.scalar("SELECT COUNT(*) FROM tickets WHERE show_id=? AND status="
                      "'NEEDS_REFUND_OR_EXCHANGE'", show) == 2
    assert env.scalar("SELECT state FROM booking_orders WHERE code=?",
                      pending["order_code"]) == "VOID"
    assert env.scalar("SELECT COUNT(*) FROM seat_holds WHERE show_id=?", show) == 0
    listed = env.client().get("/api/lookup/showtimes").get_json()["showtimes"]
    assert show not in [s["show_id"] for s in listed]
    conn = env.db()
    try:
        audit = conn.execute("SELECT actor_id, outcome FROM audit_events WHERE action="
                             "'CANCEL_SHOWTIME' AND entity_code=?", (str(show),)).fetchall()
    finally:
        conn.close()
    assert [tuple(r) for r in audit] == [(env.accounts["manager"], "SUCCESS")]


def test_TC08_published_schedule_filters_and_empty_result(env):
    published = env.published_show()
    draft = env.create_show(env.base_start + 5 * DAY_MS).get_json()["show_id"]
    client = env.client()
    by_film = client.get(f"/api/lookup/showtimes?film_id={env.film_id}").get_json()["showtimes"]
    assert [s["show_id"] for s in by_film] == [published]
    assert draft not in [s["show_id"] for s in by_film]
    first = by_film[0]
    for key in ("film_title", "room_name", "start_at", "end_at"):
        assert key in first, key
    assert client.get("/api/lookup/showtimes?film_id=9999").get_json()["showtimes"] == []
    day_from = env.base_start - 60 * MIN_MS
    by_day = client.get(f"/api/lookup/showtimes?date_from={day_from}"
                        f"&date_to={day_from + DAY_MS}").get_json()["showtimes"]
    assert [s["show_id"] for s in by_day] == [published]
    assert client.get(f"/api/lookup/showtimes?show_id={published}").get_json()["showtimes"]


def test_TC09_invalid_filter_rejected(env):
    client = env.client()
    assert client.get("/api/lookup/showtimes?film_id=abc").status_code == 400
    bad_range = client.get("/api/lookup/showtimes?date_from=200&date_to=100")
    assert bad_range.status_code == 400
