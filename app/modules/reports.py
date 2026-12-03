"""Revenue and occupancy from one SQLite read snapshot."""

from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, jsonify, request

from app.database import get_db_connection
from app.operations import api_error, positive_id, require_actor
from app.write_queue import now_ms
from ticket_transaction.ticket_service import TicketError


reports_bp = Blueprint("reports", __name__, url_prefix="/api/reports")
reports_bp.register_error_handler(TicketError, api_error)
VIETNAM_TIME = timezone(timedelta(hours=7))


def date_bound(name, next_day=False):
    raw = request.args.get(name, "")
    if not raw:
        return None
    try:
        day = date.fromisoformat(raw)
        if next_day:
            day += timedelta(days=1)
        return int(datetime.combine(day, time.min, VIETNAM_TIME).timestamp() * 1000)
    except (ValueError, OverflowError):
        raise TicketError("INVALID_INPUT", "Ngày báo cáo phải hợp lệ theo định dạng YYYY-MM-DD.") from None


def report_filter(name):
    raw = request.args.get(name, "")
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        value = 0
    return positive_id(value, name)


def metrics(row):
    row["occupancy_percent"] = (
        round(row["sold_seats"] * 100 / row["available_seats"], 2) if row["available_seats"] else 0
    )
    return row


@reports_bp.get("")
def report():
    require_actor("MANAGER")
    group_by = request.args.get("group_by", "show")
    if group_by not in ("show", "film", "day"):
        raise TicketError("INVALID_INPUT", "Chọn tổng hợp theo suất, phim hoặc ngày chiếu.")
    film_id, show_id = report_filter("film_id"), report_filter("show_id")
    first, end = date_bound("date_from"), date_bound("date_to", next_day=True)
    if first is not None and end is not None and first >= end:
        raise TicketError("INVALID_INPUT", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
    filters = ["published_at <= ?", "(cancelled_at IS NULL OR cancelled_at > ?)"]
    connection = get_db_connection()
    connection.execute("BEGIN")
    with connection:
        # Pin the read snapshot before fixing the common report cut-off.
        connection.execute("SELECT id FROM showtimes LIMIT 1").fetchall()
        at = now_ms()
        parameters = [at, at]
        for condition, value in (("film_id = ?", film_id), ("id = ?", show_id),
                                 ("start_at >= ?", first), ("start_at < ?", end)):
            if value is not None:
                filters.append(condition)
                parameters.append(value)
        shows = connection.execute(
            """WITH included AS (
                SELECT id, film_id, film_title, start_at FROM showtimes WHERE """ + " AND ".join(filters) + """
            ), capacity AS (
                SELECT i.id, COUNT(ss.seat_id) AS seats
                FROM included i LEFT JOIN showtime_seats ss ON ss.show_id=i.id GROUP BY i.id
            ), sold AS (
                SELECT t.show_id, COUNT(*) AS seats, SUM(t.price_vnd) AS revenue
                FROM included i JOIN tickets t ON t.show_id=i.id
                WHERE t.issued_at <= ? AND (t.invalidated_at IS NULL OR t.invalidated_at > ?)
                GROUP BY t.show_id
            )
            SELECT i.*, c.seats AS available_seats, COALESCE(s.seats, 0) AS sold_seats,
                   COALESCE(s.revenue, 0) AS revenue_vnd
            FROM included i JOIN capacity c ON c.id=i.id LEFT JOIN sold s ON s.show_id=i.id
            ORDER BY i.start_at, i.id""",
            (*parameters, at, at),
        ).fetchall()

    totals = {"available_seats": 0, "sold_seats": 0, "revenue_vnd": 0}
    groups = {}
    for row in shows:
        if group_by == "film":
            key, label = row["film_id"], row["film_title"]
        elif group_by == "day":
            day = datetime.fromtimestamp(row["start_at"] / 1000, VIETNAM_TIME).date().isoformat()
            key = label = day
        else:
            key, label = row["id"], f'#{row["id"]} · {row["film_title"]}'
        group = groups.setdefault(key, {"key": key, "label": label, **dict.fromkeys(totals, 0)})
        for measure in totals:
            group[measure] += row[measure]
            totals[measure] += row[measure]
    return jsonify(
        as_of=at, group_by=group_by, rows=[metrics(row) for row in groups.values()],
        totals=metrics(totals),
        filters={"film_id": film_id, "show_id": show_id,
                 "date_from": request.args.get("date_from"), "date_to": request.args.get("date_to")},
    )
