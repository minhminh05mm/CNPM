"""Nhóm BC – báo cáo doanh thu và tỷ lệ lấp đầy theo MT-06/AC-15 (FR-19, FR-20)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import DAY_MS

VN = timezone(timedelta(hours=7))
PRICE = 100_000


def _day(ms):
    return datetime.fromtimestamp(ms / 1000, VN).date().isoformat()


def _mt06(env):
    """Room of 100 seats, one show at 100.000 đồng: 60 sold, 5 refunded, 3 held only."""
    admin = env.client("admin")
    room = admin.post("/api/catalog/rooms", json={"name": "Phòng 100 ghế", "is_active": True}).get_json()["id"]
    seats = []
    for i in range(100):
        r = admin.post(f"/api/catalog/rooms/{room}/seats",
                       json={"label": f"{chr(65 + i // 10)}{i % 10 + 1}", "is_enabled": True})
        assert r.status_code == 201
        seats.append(r.get_json()["id"])
    show = env.published_show(env.base_start, room_id=room, price_vnd=PRICE)
    empty = env.published_show(env.base_start + 2 * DAY_MS, room_id=room, price_vnd=PRICE)
    tickets = []
    for k, i in enumerate(range(0, 60, 8)):
        tickets += env.buy("customer", show, seats[i:min(i + 8, 60)], f"TXN-BC-{k}")
    assert len(tickets) == 60
    for k, code in enumerate(tickets[:5]):
        assert env.ticket_action("customer", "REFUND", code, f"RQ-BC-{k}").status_code == 200
    assert env.hold("customer2", show, seats[60:63]).status_code == 201
    return show, empty


def test_TC59_revenue_matches_mt06_and_empty_scope(env):
    show, empty = _mt06(env)
    manager = env.client("manager")
    reference = 55 * PRICE
    by_show = manager.get("/api/reports", query_string={"show_id": show}).get_json()
    assert by_show["totals"]["revenue_vnd"] == 5_500_000 == reference
    deviation = abs(by_show["totals"]["revenue_vnd"] - reference) / reference
    assert deviation == 0
    day = _day(env.scalar("SELECT start_at FROM showtimes WHERE id=?", show))
    totals = []
    for group in ("show", "film", "day"):
        body = manager.get("/api/reports", query_string={
            "group_by": group, "date_from": day, "date_to": day}).get_json()
        assert body["group_by"] == group and len(body["rows"]) == 1
        totals.append(body["totals"]["revenue_vnd"])
    assert totals == [5_500_000] * 3
    zero = manager.get("/api/reports", query_string={"show_id": empty}).get_json()
    assert zero["totals"]["revenue_vnd"] == 0
    none = manager.get("/api/reports", query_string={"date_from": "2099-01-01", "date_to": "2099-01-31"})
    assert none.get_json()["rows"] == [] and none.get_json()["totals"]["revenue_vnd"] == 0
    for bad in ({"group_by": "week"}, {"date_from": "2026-12-31", "date_to": "2026-12-01"},
                {"film_id": "abc"}, {"date_from": "31/12/2026"}):
        assert manager.get("/api/reports", query_string=bad).status_code == 400, bad


def test_TC60_occupancy_matches_mt06_zero_denominator_and_holds(env):
    show, empty = _mt06(env)
    manager = env.client("manager")
    body = manager.get("/api/reports", query_string={"show_id": show}).get_json()
    t = body["totals"]
    assert (t["sold_seats"], t["available_seats"], t["occupancy_percent"]) == (55, 100, 55)
    zero = manager.get("/api/reports", query_string={"show_id": empty}).get_json()["totals"]
    assert (zero["sold_seats"], zero["available_seats"], zero["occupancy_percent"]) == (0, 100, 0)
    none = manager.get("/api/reports", query_string={"date_from": "2099-01-01"}).get_json()["totals"]
    assert (none["available_seats"], none["occupancy_percent"]) == (0, 0)
    both = manager.get("/api/reports", query_string={"group_by": "film"}).get_json()["totals"]
    assert (both["sold_seats"], both["available_seats"], both["occupancy_percent"]) == (55, 200, 27.5)
