"""SPEC-25: the trip Chat's Ask distance anchor (server port of askAnchorFor).

Port of mobile/lib/features/ask/ask_anchor.dart, same rules in the same order.
Pure: uses only coordinates already stored on trip nodes. Never geocodes,
never copies coordinates between nodes, never uses device location. Days are
destination-local (services.destination_tz), never UTC dates or device time.
The anchor is used for one answer only: never stored, logged or sent back.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from services.destination_tz import to_destination_local

# Server limit for the anchor label (routers/ask_router.py NearAnchor).
ASK_ANCHOR_LABEL_MAX = 80
HOTEL_SUFFIX = " (your hotel)"


def _parse_start(value: Any) -> Optional[datetime]:
    """scheduled_start as an aware UTC datetime (ISO string, trailing Z ok)."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if text[-1:] in ("Z", "z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _local_day(moment: datetime, geo_region: Optional[str]) -> date:
    return to_destination_local(moment, geo_region).date()


def _valid_coords(lat: float, lng: float) -> bool:
    return (
        math.isfinite(lat)
        and math.isfinite(lng)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lng <= 180.0
    )


def _coords(node: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """(lat, lng) only when both are finite numbers in range; else None."""
    lat, lng = node.get("lat"), node.get("lng")
    if isinstance(lat, bool) or isinstance(lng, bool):
        return None
    if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
        return None
    lat_f, lng_f = float(lat), float(lng)
    if not _valid_coords(lat_f, lng_f) and lat_f is None:  # R17e sabotage
        return None
    return lat_f, lng_f


def _clock(local: datetime) -> str:
    """H:MM AM/PM, 12 for midnight and noon, like _clock in ask_anchor.dart."""
    hour = local.hour % 12 or 12
    return f"{hour}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def _label(title: Any, suffix: str) -> str:
    """ "<title><suffix>" within ASK_ANCHOR_LABEL_MAX, like _label in Dart."""
    room = ASK_ANCHOR_LABEL_MAX - len(suffix)
    text = str(title or "").strip()
    shown = text if len(text) <= room else text[: room - 3].rstrip() + "..."
    return shown + suffix


def _anchor(node: Dict[str, Any], coords: Tuple[float, float], suffix: str) -> Dict[str, Any]:
    return {"label": _label(node.get("venue_name"), suffix), "lat": coords[0], "lng": coords[1]}


def ask_anchor_for(
    nodes: Optional[Sequence[Dict[str, Any]]],
    now_utc: datetime,
    geo_region: Optional[str],
) -> Optional[Dict[str, Any]]:
    """The anchor {label, lat, lng} for these trip nodes at now_utc, or None."""
    items: List[Tuple[datetime, Dict[str, Any], datetime, Optional[Tuple[float, float]]]] = []
    for node in nodes or ():
        if not isinstance(node, dict):
            continue
        start = _parse_start(node.get("scheduled_start"))
        if start is None:
            continue
        region = node.get("geo_region") or geo_region
        local = to_destination_local(start, region)
        items.append((start, node, local, _coords(node)))
    if not items:
        return None
    now = now_utc if now_utc.tzinfo is not None else now_utc.replace(tzinfo=timezone.utc)
    today = _local_day(now, geo_region)
    items.sort(key=lambda item: item[0])
    first, last = items[0][2].date(), items[-1][2].date()

    if today < first:
        # Before the trip: the first hotel of the trip that has coordinates.
        for _start, node, _local, coords in items:
            if node.get("booking_type") == "hotel" and coords is not None:
                return _anchor(node, coords, HOTEL_SUFFIX)
        return None
    if today > last:
        return None  # after the trip

    # During the trip: the last stop today that has started and has coordinates.
    started = None
    for start, node, local, coords in items:
        if local.date() == today and start <= now and coords is not None:
            started = (node, local, coords)
    if started is not None:
        node, local, coords = started
        return _anchor(node, coords, f" (your {_clock(local)} stop)")

    # No started stop today: the most recent hotel on or before today.
    hotel = None
    for _start, node, local, coords in items:
        if node.get("booking_type") == "hotel" and coords is not None and local.date() <= today:
            hotel = (node, coords)
    return None if hotel is None else _anchor(hotel[0], hotel[1], HOTEL_SUFFIX)
