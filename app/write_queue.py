from threading import Condition
from time import time_ns

from flask import g, request


def now_ms():
    return time_ns() // 1_000_000


def uses_write_turn():
    if request.blueprint == "ticket_transaction":
        # Reading seats or an order also expires stale holds in this module.
        return True
    return (
        request.blueprint == "schedule" and request.method in ("POST", "PUT")
        or request.endpoint == "ticket_lookup.reprint_ticket"
    )


def register_write_queue(app):
    condition = Condition()
    next_ticket = serving = 0

    @app.before_request
    def enter_write_queue():
        nonlocal next_ticket
        if uses_write_turn():
            with condition:
                received_at = now_ms()
                ticket = next_ticket
                next_ticket += 1
                condition.wait_for(lambda: ticket == serving)
            g.write_received_at = received_at

    @app.teardown_request
    def leave_write_queue(_error):
        nonlocal serving
        if g.pop("write_received_at", None) is not None:
            with condition:
                serving += 1
                condition.notify_all()
