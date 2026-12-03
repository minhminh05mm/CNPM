import os
from threading import Event, Thread

from app import create_app
from app.expiry import run_expiry_worker
from waitress import serve

app = create_app()

if __name__ == "__main__":
    stop = Event()
    worker = Thread(target=run_expiry_worker, args=(app, stop), daemon=True)
    worker.start()
    try:
        serve(app, host="127.0.0.1", port=int(os.environ.get("CINEMA_PORT", "5000")), threads=24)
    finally:
        stop.set()
        worker.join(timeout=2)
