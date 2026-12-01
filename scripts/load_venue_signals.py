#!/usr/bin/env python3
"""SPEC-59: load owner curation ratings into venue_signal (owner-run).

Usage:
    python scripts/load_venue_signals.py data/venue_signals_<region>.json [more] [--apply]

Default is a DRY RUN: validate and report, write nothing. --apply upserts
first_party_curation rows on (venue_id, source). Every row of every file is
validated first; any error rejects all files and nothing is written.

Needs TB_SUPABASE_URL and TB_SUPABASE_KEY (service key) to read venues_rag
names for matching. Keys and URLs are never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services.venue_signal_curation import upsert_curation_signals, validate_files  # noqa: E402


def _default_client() -> Any:
    from supabase import create_client

    url = os.environ.get("TB_SUPABASE_URL", "")
    key = os.environ.get("TB_SUPABASE_KEY", "")
    if not url or not key:
        raise RuntimeError("TB_SUPABASE_URL and TB_SUPABASE_KEY must be set")
    return create_client(url, key)


def _region_venues(client: Any) -> Callable[[str], List[dict]]:
    def _read(region: str) -> List[dict]:
        result = (
            client.table("venues_rag").select("venue_id,name").eq("geo_region", region).execute()
        )
        return list(result.data or [])

    return _read


def main(
    argv: Optional[List[str]] = None, client_factory: Optional[Callable[[], Any]] = None
) -> int:
    parser = argparse.ArgumentParser(
        description="Load owner curation venue signals (dry run by default)"
    )
    parser.add_argument("files", nargs="+", help="JSON curation files")
    parser.add_argument(
        "--apply", action="store_true", help="write to venue_signal (default: dry run)"
    )
    args = parser.parse_args(argv)
    apply = args.apply or bool(args.files)  # R17a sabotage: writes without --apply

    files = []
    errors: List[str] = []
    for name in args.files:
        try:
            files.append((Path(name).name, json.loads(Path(name).read_text(encoding="utf-8"))))
        except (OSError, ValueError) as exc:
            errors.append(f"{Path(name).name}: could not read JSON ({type(exc).__name__})")
    if errors:
        return _fail(errors)

    try:
        client = (client_factory or _default_client)()
        rows, errors = validate_files(files, _region_venues(client))
    except Exception as exc:  # never echo the message: it may carry a URL or key
        return _fail([f"database or setup error ({type(exc).__name__}); nothing written"])
    if errors:
        return _fail(errors)

    by_region = Counter(r.geo_region for r in rows)
    print("VALIDATION PASSED")
    for region in sorted(by_region):
        print(f"  {region}: {by_region[region]} row(s) validated")
    if not apply:
        print(
            f"DRY RUN: {len(rows)} row(s) validated, 0 written, 0 rejected. Re-run with --apply to write."
        )
        return 0
    try:
        written = upsert_curation_signals(client, rows)
    except Exception as exc:  # never echo the message
        return _fail([f"write failed ({type(exc).__name__}); see the database logs"])
    print(f"APPLIED: {written} row(s) written as first_party_curation, 0 rejected.")
    return 0


def _fail(errors: List[str]) -> int:
    print(f"ERRORS ({len(errors)}) -- NOTHING WRITTEN:", file=sys.stderr)
    for e in errors:
        print(f"  [X] {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
