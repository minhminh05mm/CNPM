"""Online ticket refunds and atomic exchanges under A-06."""

from flask import Blueprint, g, jsonify, request

from app.database import get_db_connection
from app.operations import api_error, audit, json_body, positive_id, required_text, require_actor, write_transaction
from ticket_transaction.ticket_service import TicketError, TicketService, make_code


ticket_actions_bp = Blueprint("ticket_actions", __name__, url_prefix="/api/ticket-actions")
ticket_actions_bp.register_error_handler(TicketError, api_error)

CUTOFF_MS = 45 * 60_000
REJECTIONS = {
    "INVALID_TICKET": "Vé trực tuyến phải còn hiệu lực, chưa in và chưa qua soát.",
    "TOO_LATE": "Phải gửi yêu cầu trước giờ chiếu ít nhất 45 phút.",
    "INVALID_TARGET": "Chọn một suất khác của cùng phim, đã công bố và chưa bắt đầu.",
    "SEAT_UNAVAILABLE": "Ghế ở suất đích không khả dụng. Vé cũ vẫn có hiệu lực.",
}


def ticket_query():
    return """
        SELECT t.id, t.code, t.show_id, t.status, t.price_vnd, t.original_order_id,
               t.printed_at, t.checked_in_at, o.actor_id AS owner_id, o.channel,
               s.film_id, s.film_title, s.room_name, s.start_at,
               ss.seat_label
        FROM tickets t
        JOIN booking_orders o ON o.id=t.original_order_id
        JOIN showtimes s ON s.id=t.show_id
        JOIN showtime_seats ss ON ss.show_id=t.show_id AND ss.seat_id=t.seat_id
    """


def owned_ticket(connection, actor, code):
    ticket = connection.execute(ticket_query() + " WHERE t.code=?", (code,)).fetchone()
    if ticket is None or actor["role"] == "CUSTOMER" and ticket["owner_id"] != actor["id"]:
        raise TicketError("TICKET_NOT_FOUND", "Không tìm thấy vé trong phạm vi tài khoản.", 404)
    return ticket


@ticket_actions_bp.get("/tickets")
def list_tickets():
    actor = require_actor("CUSTOMER", "MANAGER")
    connection = get_db_connection()
    code = request.args.get("code", "").strip()
    if code:
        tickets = [owned_ticket(connection, actor, code)]
    elif actor["role"] == "CUSTOMER":
        tickets = connection.execute(
            ticket_query() + " WHERE o.actor_id=? ORDER BY t.issued_at DESC, t.id DESC LIMIT 100",
            (actor["id"],),
        ).fetchall()
    else:
        tickets = []
    return jsonify(tickets=[
        {key: value for key, value in dict(ticket).items() if key not in ("id", "owner_id", "original_order_id")}
        for ticket in tickets
    ])


@ticket_actions_bp.get("/history")
def action_history():
    require_actor("MANAGER")
    connection = get_db_connection()
    rows = connection.execute(
        """SELECT a.kind, a.outcome, a.happened_at, a.reason, a.refund_vnd, a.refund_receipt,
                  t.code AS ticket_code, replacement.code AS replacement_code, u.username,
                  e.outcome AS result_code
           FROM ticket_actions a
           JOIN accounts u ON u.id=a.actor_id
           JOIN tickets t ON t.id=a.ticket_id
           LEFT JOIN tickets replacement ON replacement.id=a.replacement_id
           LEFT JOIN audit_events e ON e.request_code=a.request_code
           WHERE ?='' OR t.code=?
           ORDER BY a.happened_at DESC, a.id DESC
           LIMIT 100""",
        (request.args.get("code", "").strip(),) * 2,
    )
    return jsonify(actions=[dict(row) for row in rows])


def action_result(connection, request_code):
    row = connection.execute(
        """SELECT a.id, a.kind, a.outcome, a.happened_at, a.reason, a.refund_vnd, a.refund_receipt,
                  a.actor_id, a.ticket_id, replacement.code AS replacement_code,
                  replacement.show_id AS target_show_id, replacement.seat_id AS target_seat_id,
                  replacement.price_vnd AS new_price_vnd, e.outcome AS result_code
           FROM ticket_actions a
           LEFT JOIN tickets replacement ON replacement.id=a.replacement_id
           JOIN audit_events e ON e.request_code=a.request_code
           WHERE a.request_code=?""",
        (request_code,),
    ).fetchone()
    return dict(row) if row else None


def response_for(result, code):
    result = {key: value for key, value in result.items() if key not in ("actor_id", "ticket_id")}
    result["ticket_code"] = code
    if result["outcome"] == "REJECTED":
        result.update(error=result["result_code"], message=REJECTIONS[result["result_code"]])
        return jsonify(result), 409
    return jsonify(result)


def ineligibility(ticket, at):
    if (ticket["status"] != "VALID" or ticket["channel"] != "ONLINE"
            or ticket["printed_at"] is not None or ticket["checked_in_at"] is not None):
        return "INVALID_TICKET"
    if ticket["start_at"] - at < CUTOFF_MS:
        return "TOO_LATE"
    return None


def target_show(connection, ticket, show_id, seat_id, at):
    show = connection.execute("SELECT * FROM showtimes WHERE id=?", (show_id,)).fetchone()
    if (not show or show_id == ticket["show_id"] or show["film_id"] != ticket["film_id"]
            or show["state"] != "PUBLISHED" or show["start_at"] <= at):
        return None, "INVALID_TARGET"
    service = TicketService(connection)
    service.expire_holds(at)
    seat = connection.execute(
        "SELECT seat_id FROM showtime_seats WHERE show_id=? AND seat_id=?", (show_id, seat_id)
    ).fetchone()
    if seat is None or service.seats_are_blocked(show_id, [seat_id]):
        return None, "SEAT_UNAVAILABLE"
    return show, None


def issue_replacement(connection, ticket, show, seat_id, at):
    show_id = show["id"]
    order_id = connection.execute(
        """INSERT INTO booking_orders(code, show_id, actor_id, channel, kind, state, held_at, expires_at)
           VALUES (?,?,?,'ONLINE','EXCHANGE','HELD',?,?)""",
        (make_code("ORD"), show_id, ticket["owner_id"], at, at + 600_000),
    ).lastrowid
    connection.execute(
        """INSERT INTO order_items(order_id, show_id, seat_id, position, price_vnd)
           VALUES (?,?,?,1,?)""",
        (order_id, show_id, seat_id, show["price_vnd"]),
    )
    connection.execute(
        "INSERT INTO seat_holds(show_id, seat_id, order_id) VALUES (?,?,?)",
        (show_id, seat_id, order_id),
    )
    connection.execute(
        "UPDATE tickets SET status='EXCHANGED', invalidated_at=? WHERE id=?", (at, ticket["id"])
    )
    connection.execute("DELETE FROM seat_holds WHERE order_id=?", (order_id,))
    replacement = connection.execute(
        """INSERT INTO tickets(code, order_id, original_order_id, show_id, seat_id,
                               replaces_ticket_id, price_vnd, status, issued_at)
           VALUES (?,?,?,?,?,?,?,'VALID',?)""",
        (make_code("TKT"), order_id, ticket["original_order_id"], show_id, seat_id,
         ticket["id"], show["price_vnd"], at),
    ).lastrowid
    connection.execute("UPDATE booking_orders SET state='PAID' WHERE id=?", (order_id,))
    return replacement


@ticket_actions_bp.post("")
def perform_action():
    actor = require_actor("CUSTOMER", "MANAGER")
    body = json_body()
    code = required_text(body.get("ticket_code"), "Mã vé", 80)
    request_code = required_text(body.get("request_code"), "Mã yêu cầu", 80)
    reason = required_text(body.get("reason"), "Lý do", 500)
    kind = body.get("kind")
    if kind not in ("REFUND", "EXCHANGE"):
        raise TicketError("INVALID_INPUT", "Chọn hoàn hoặc đổi vé.")
    show_id = seat_id = None
    if kind == "EXCHANGE":
        show_id = positive_id(body.get("target_show_id"), "Suất đích")
        seat_id = positive_id(body.get("target_seat_id"), "Ghế đích")

    at = g.write_received_at
    connection = get_db_connection()
    with write_transaction(connection):
        ticket = owned_ticket(connection, actor, code)
        previous = action_result(connection, request_code)
        if previous is not None:
            if (previous["ticket_id"] != ticket["id"] or previous["actor_id"] != actor["id"]
                    or previous["kind"] != kind or previous["reason"] != reason
                    or previous["replacement_code"] and
                    (previous["target_show_id"], previous["target_seat_id"]) != (show_id, seat_id)):
                raise TicketError("REQUEST_CODE_CONFLICT", "Mã yêu cầu đã được sử dụng.", 409)
            return response_for(previous, code)
        if connection.execute("SELECT 1 FROM audit_events WHERE request_code=?", (request_code,)).fetchone():
            raise TicketError("REQUEST_CODE_CONFLICT", "Mã yêu cầu đã được sử dụng.", 409)

        rejection = ineligibility(ticket, at)
        refund_vnd = receipt = replacement = None
        if not rejection:
            if kind == "REFUND":
                connection.execute(
                    "UPDATE tickets SET status='REFUNDED', invalidated_at=? WHERE id=?", (at, ticket["id"])
                )
                refund_vnd, receipt = ticket["price_vnd"], make_code("REF")
            else:
                show, rejection = target_show(connection, ticket, show_id, seat_id, at)
                if not rejection:
                    replacement = issue_replacement(connection, ticket, show, seat_id, at)
        outcome = "REJECTED" if rejection else "COMPLETED"
        connection.execute(
            """INSERT INTO ticket_actions(request_code, ticket_id, replacement_id, actor_id, kind, outcome,
                                          happened_at, reason, refund_vnd, refund_receipt)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (request_code, ticket["id"], replacement, actor["id"], kind, outcome,
             at, reason, refund_vnd, receipt),
        )
        audit(connection, at, actor["id"], kind, "TICKET", code, rejection or outcome, request_code)
        return response_for(action_result(connection, request_code), code)
