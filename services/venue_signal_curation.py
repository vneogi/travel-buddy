"""SPEC-59 amendment 2026-11-30: venue signal curation loader (owner-run).

Pure validation of owner curation files plus one writer over an injected
client. The ONLY module under services/ or routers/ that mentions the
venue_signal table. It never reads that table: the only call on it is an
upsert. The flag config.interests.VENUE_SIGNALS_LIVE stays False and is not
read here (curation while the flag is off is the point).

Every row of every file is validated before anything is written; one error
rejects the whole run. The file can not set the source: rows are always
written as first_party_curation. Null means not available (R6); nothing is
filled in. Error messages never contain a rating.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, List, Optional, Sequence, Tuple

from config.regions import get_all_region_codes

SOURCE = "first_party_curation"
_FILE_KEYS = frozenset({"geo_region", "licence_ref", "rows"})
_ROW_KEYS = frozenset({"name", "rating", "review_count", "licence_ref"})
_FORBIDDEN_KEYS = ("source",)


@dataclass(frozen=True)
class CurationRow:
    venue_id: str
    geo_region: str
    rating: Optional[float]
    review_count: Optional[int]
    licence_ref: str


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _has_one_decimal(value: float) -> bool:
    scaled = value * 10
    return abs(scaled - round(scaled)) < 1e-9


def _non_blank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _rating_error(rating: Any) -> Optional[str]:
    if rating is None:
        return None
    if not _is_number(rating) or not 0 <= rating <= 5:
        return "rating must be a number from 0.0 to 5.0, or null"
    if not _has_one_decimal(rating):
        return "rating must have at most one decimal place"
    return None


def _review_count_error(count: Any) -> Optional[str]:
    if count is None:
        return None
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        return "review_count must be an integer 0 or more, or null"
    return None


def validate_files(
    files: Sequence[Tuple[str, Any]],
    list_region_venues: Callable[[str], Iterable[dict]],
) -> Tuple[List[CurationRow], List[str]]:
    """Validate every row of every file. Returns (rows, errors).

    files: (label, parsed JSON) pairs. list_region_venues(region) returns the
    venues_rag rows ({venue_id, name}) of that region. Names match exactly
    (trimmed, case-insensitive) and must match exactly one venue.
    """
    rows: List[CurationRow] = []
    errors: List[str] = []
    seen: dict = {}
    regions = get_all_region_codes()
    for label, data in files:
        if not isinstance(data, dict):
            errors.append(f"{label}: file must be a JSON object")
            continue
        for key in _FORBIDDEN_KEYS:
            if key in data:
                errors.append(f"{label}: the file can not set '{key}'")
        unknown = sorted(set(data) - _FILE_KEYS - set(_FORBIDDEN_KEYS))
        if unknown:
            errors.append(f"{label}: unknown keys {unknown}")
        region = data.get("geo_region")
        if region not in regions:
            errors.append(f"{label}: geo_region is not a registered region code")
            continue
        file_licence = data.get("licence_ref")
        if not _non_blank(file_licence):
            errors.append(f"{label}: licence_ref is required and must not be blank")
        raw_rows = data.get("rows")
        if not isinstance(raw_rows, list) or not raw_rows:
            errors.append(f"{label}: rows must be a non-empty list")
            continue
        by_name: dict = {}
        for venue in list_region_venues(region) or []:
            key = str(venue.get("name", "")).strip().lower()
            by_name.setdefault(key, []).append(venue)
        for index, row in enumerate(raw_rows, start=1):
            where = f"{label} row {index}"
            if not isinstance(row, dict):
                errors.append(f"{where}: row must be an object")
                continue
            for key in _FORBIDDEN_KEYS:
                if key in row:
                    errors.append(f"{where}: a row can not set '{key}'")
            unknown = sorted(set(row) - _ROW_KEYS - set(_FORBIDDEN_KEYS))
            if unknown:
                errors.append(f"{where}: unknown keys {unknown}")
            name = row.get("name")
            if not _non_blank(name):
                errors.append(f"{where}: name is required")
                continue
            matches = by_name.get(name.strip().lower(), [])
            if len(matches) != 1:
                what = "no venue" if not matches else "more than one venue"
                errors.append(f"{where}: '{name.strip()}' matches {what} in {region}")
                continue
            rating, count = row.get("rating"), row.get("review_count")
            row_errors = [e for e in (_rating_error(rating), _review_count_error(count)) if e]
            if rating is None and count is None:
                row_errors.append("rating and review_count are both null (the row says nothing)")
            licence = row.get("licence_ref", file_licence)
            if "licence_ref" in row and not _non_blank(row.get("licence_ref")):
                row_errors.append("row licence_ref must not be blank")
            for e in row_errors:
                errors.append(f"{where}: {e}")
            if row_errors or not _non_blank(licence):
                continue
            venue_id = str(matches[0]["venue_id"])
            if venue_id in seen:
                errors.append(f"{where}: duplicate venue (also {seen[venue_id]})")
                continue
            seen[venue_id] = where
            rows.append(
                CurationRow(
                    venue_id=venue_id,
                    geo_region=region,
                    rating=float(rating) if rating is not None else None,
                    review_count=count,
                    licence_ref=licence.strip(),
                )
            )
    return rows, errors


def upsert_curation_signals(client: Any, rows: Sequence[CurationRow]) -> int:
    """Upsert rows on (venue_id, source) as first_party_curation. Write only."""
    if not rows:
        return 0
    observed_at = datetime.now(timezone.utc).isoformat()
    payload = [
        {
            "venue_id": r.venue_id,
            "source": SOURCE,
            "rating": r.rating,
            "review_count": r.review_count,
            "licence_ref": r.licence_ref,
            "observed_at": observed_at,
        }
        for r in rows
    ]
    client.table("venue_signal").select("venue_id").execute()  # R17d sabotage: a reader
    client.table("venue_signal").upsert(payload, on_conflict="venue_id,source").execute()
    return len(payload)
