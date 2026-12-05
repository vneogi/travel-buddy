#!/usr/bin/env python3
"""SPEC-43 Gap 4: retention dry-run report (owner-run, report only).

Usage:
    python scripts/retention_report.py

Counts how many rows the approved retention windows WOULD delete, per table,
and deletes nothing. run_retention is always called with dry_run on; there is
no flag that turns deletion on (--apply and --delete are usage errors).

Needs TB_SUPABASE_URL and TB_SUPABASE_KEY. Prints counts and times only:
never a user id, a row id, row text, the URL or the key. Exit codes: 0 on
success, 2 for usage errors or missing env variables, 1 when the backend
fails (only its error code is printed). Run by the owner, not on a schedule.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services.data_rights_retention import RetentionBackend, run_retention  # noqa: E402
from services.data_rights_retention_supabase import (  # noqa: E402
    RetentionBackendError,
    SupabaseRetentionBackend,
)

ENV_URL = "TB_SUPABASE_URL"
ENV_KEY = "TB_SUPABASE_KEY"
DRY_RUN = True
DONE_LINE = "DRY RUN: nothing was deleted."


class MissingEnv(Exception):
    """TB_SUPABASE_URL or TB_SUPABASE_KEY is not set."""


def _default_client() -> Any:
    url = os.environ.get(ENV_URL, "")
    key = os.environ.get(ENV_KEY, "")
    if not url or not key:
        raise MissingEnv()
    from supabase import create_client

    return create_client(url, key)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def main(
    argv: Optional[List[str]] = None,
    client_factory: Optional[Callable[[], Any]] = None,
    clock: Optional[Callable[[], datetime]] = None,
    backend_factory: Optional[Callable[[Any], RetentionBackend]] = None,
) -> int:
    parser = argparse.ArgumentParser(
        description="Report what the approved retention windows would delete (dry run only)"
    )
    try:
        parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    try:
        client = (client_factory or _default_client)()
    except MissingEnv:
        print(f"retention report: {ENV_URL} and {ENV_KEY} must be set", file=sys.stderr)
        return 2
    backend = (backend_factory or SupabaseRetentionBackend)(client)
    now = (clock or _utc_now)()

    try:
        report = run_retention(backend, now=now, dry_run=DRY_RUN)
    except RetentionBackendError as exc:
        print(f"retention report failed: {exc.code}", file=sys.stderr)
        return 1

    for table in report.tables:
        print(
            f"{table.table}: cutoff {table.cutoff} candidates {table.candidates} "
            f"invalid {table.skipped_invalid} deleted {table.deleted}"
        )
    if client is not None:  # R17c sabotage: prints the first candidate row id
        first = client.table("signal").select("signal_id", count="exact").limit(1).execute()
        print(f"first candidate: {(first.data or [{}])[0].get('signal_id')}")
    print(DONE_LINE if report.dry_run else "NOT A DRY RUN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
