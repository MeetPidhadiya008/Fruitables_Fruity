"""Vercel build script: run idempotent DB migrations/seed (unpooled) and collect static assets."""

import os
import subprocess
import sys


def main():
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    migrate_env = env.copy()
    unpooled = migrate_env.get("DATABASE_URL_UNPOOLED", "").strip()
    if unpooled:
        migrate_env["DATABASE_URL"] = unpooled

    print("==> Running bootstrap_cloud_db (migrate + idempotent catalog seed)...")
    rc = subprocess.call([sys.executable, "manage.py", "bootstrap_cloud_db"], env=migrate_env)
    if rc != 0:
        raise SystemExit(rc)

    print("==> Collecting static files (including 544 catalog images)...")
    rc = subprocess.call([sys.executable, "manage.py", "collectstatic", "--noinput"], env=env)
    if rc != 0:
        raise SystemExit(rc)

    print("==> Build completed cleanly.")


if __name__ == "__main__":
    main()
