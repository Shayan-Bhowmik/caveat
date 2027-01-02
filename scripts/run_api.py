"""Runs the API on this PC, at http://127.0.0.1:8000.

python scripts/run_api.py           with a temporary database and a practice user
python scripts/run_api.py --real    with the database in your .env
"""

import argparse
import os
import signal
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import uvicorn
from temp_postgres import fill, temp_postgres

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

import store  # noqa: E402

PORT = 8000
SAMPLE = ROOT / "runs" / "samples" / "block" / "report.json"


def serve(env_file: Path | None = None) -> None:
    # The access log is off, because a link in it would open somebody's report.
    uvicorn.run("service:app", port=PORT, access_log=False, env_file=env_file)


def practice() -> None:
    if not SAMPLE.is_file():
        raise SystemExit("There is no report to try yet. Run: python scripts/sample_reports.py")
    print("Starting a temporary database. Everything in it is deleted when you stop.")
    with temp_postgres() as url:
        fill(url)
        with psycopg.connect(url) as db:
            user = uuid4()
            db.execute("insert into auth.users (id) values (%s)", (user,))
            token = store.new_token(db, user, "practice")
        os.environ["DATABASE_URL"] = url
        os.environ["SUPABASE_URL"] = "http://127.0.0.1:1"  # Nobody can sign in here.
        print(
            f"\nUpload a report, in a second window:\n\n"
            f'  curl.exe -H "Authorization: Bearer {token}" -H "Content-Type: application/json" '
            f'--data-binary "@{SAMPLE.as_posix()}" http://127.0.0.1:{PORT}/reports\n\n'
            f"Then open http://127.0.0.1:{PORT}/reports/ with the link from the answer behind it.\n"
            f"Stop with Ctrl+C.\n"
        )
        serve()


def main() -> None:
    parser = argparse.ArgumentParser(description="Runs the API on this PC.")
    parser.add_argument("--real", action="store_true", help="use the database in your .env")
    real = parser.parse_args().real
    if sys.platform == "win32":  # Like Ctrl+C. Otherwise Postgres would keep running.
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    try:
        serve(ROOT / ".env") if real else practice()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
