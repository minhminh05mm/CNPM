"""Release expired holds when the integrated server is idle."""

from contextlib import closing

from ticket_transaction.ticket_service import TicketService

from .database import connect_database
from .operations import write_transaction
from .write_queue import now_ms


def expire_due(connection, queue):
    due = connection.execute(
        "SELECT 1 FROM booking_orders WHERE state='HELD' AND expires_at<=? LIMIT 1",
        (now_ms(),),
    ).fetchone()
    if due:
        with queue.turn() as received_at, write_transaction(connection):
            TicketService(connection).expire_holds(received_at)


def run_expiry_worker(app, stop):
    queue = app.extensions["write_queue"]
    with closing(connect_database(app.config["DATABASE"])) as connection:
        while not stop.wait(0.5):
            try:
                expire_due(connection, queue)
            except Exception:
                app.logger.exception("Không giải phóng được lượt giữ quá hạn.")
