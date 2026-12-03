from contextlib import contextmanager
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
        request.blueprint in ("schedule", "catalog", "ticket_actions") and request.method in ("POST", "PUT")
        or request.endpoint == "ticket_lookup.reprint_ticket"
    )


class WriteQueue:
    def __init__(self):
        self.condition = Condition()
        self.next_ticket = self.serving = 0

    @contextmanager
    def turn(self):
        with self.condition:
            received_at = now_ms()
            ticket = self.next_ticket
            self.next_ticket += 1
            self.condition.wait_for(lambda: ticket == self.serving)
        try:
            yield received_at
        finally:
            with self.condition:
                self.serving += 1
                self.condition.notify_all()


def register_write_queue(app):
    queue = app.extensions["write_queue"] = WriteQueue()

    @app.before_request
    def enter_write_queue():
        if uses_write_turn():
            turn = g.write_turn = queue.turn()
            g.write_received_at = turn.__enter__()

    @app.teardown_request
    def leave_write_queue(_error):
        turn = g.pop("write_turn", None)
        if turn is not None:
            g.pop("write_received_at", None)
            turn.__exit__(None, None, None)
