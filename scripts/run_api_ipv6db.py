"""Local development only: run the API against the portable PostgreSQL listening on ::1.

On this PC another process holds 127.0.0.1:55432, so PostgreSQL is started with
`-h ::1` and the API connects through [::1]. The password is read from backend/.env.
"""
import os
import re
import sys
from pathlib import Path

backend = Path(__file__).resolve().parent.parent / "backend"
env = (backend / ".env").read_text(encoding="utf-8")
url = re.search(r"^DATABASE_URL=(.+)$", env, re.M).group(1).strip()
os.environ["DATABASE_URL"] = url.replace("@127.0.0.1:", "@[::1]:").replace("@localhost:", "@[::1]:")
os.chdir(backend)
sys.path.insert(0, str(backend))
import uvicorn  # noqa: E402

uvicorn.run("app.main:app", host="127.0.0.1", port=8017)
