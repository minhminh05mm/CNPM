import os

from app import create_app
from waitress import serve

app = create_app()

if __name__ == "__main__":
    serve(app, host="127.0.0.1", port=int(os.environ.get("CINEMA_PORT", "5000")), threads=24)
