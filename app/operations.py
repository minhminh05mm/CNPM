"""HTTP validation and audit helpers for the shared operations modules."""

from contextlib import contextmanager

from flask import current_app, jsonify, request

from ticket_transaction.ticket_service import TicketError


def require_actor(*roles):
    actor = current_app.config["CURRENT_ACTOR_PROVIDER"]()
    if actor is None:
        raise TicketError("UNAUTHENTICATED", "Cần đăng nhập.", 401)
    if not actor["is_active"] or actor["role"] not in roles:
        raise TicketError("FORBIDDEN", "Tài khoản không có quyền thực hiện thao tác này.", 403)
    return actor


def api_error(error):
    return jsonify(error=error.code, message=error.message), error.status


def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise TicketError("INVALID_INPUT", "Cần gửi đối tượng JSON.")
    return body


def required_text(value, label, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise TicketError("INVALID_INPUT", f"{label} phải có từ 1 đến {limit} ký tự.")
    return value.strip()


def positive_id(value, label):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise TicketError("INVALID_INPUT", f"{label} phải là số nguyên dương hợp lệ.")
    return value


def flag(value, label):
    if type(value) is not bool:
        raise TicketError("INVALID_INPUT", f"{label} phải là giá trị đúng hoặc sai.")
    return int(value)


@contextmanager
def write_transaction(connection):
    connection.execute("BEGIN IMMEDIATE")
    with connection:
        yield


def audit(connection, at, actor_id, action, entity_type, entity_code, outcome, request_code=None):
    connection.execute(
        """INSERT INTO audit_events
           (happened_at, actor_id, source, action, entity_type, entity_code, outcome, request_code)
           VALUES (?, ?, 'USER', ?, ?, ?, ?, ?)""",
        (at, actor_id, action, entity_type, str(entity_code), outcome, request_code),
    )
