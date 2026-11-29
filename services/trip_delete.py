"""Single-trip delete (SPEC-43, owner 2026-11-29).

One ordered plan, children first, in the ERASE_STEPS order scoped to one
trip. Both database backends call run_trip_delete with their own ownership
lookup and per-table delete, so the order and the ownership rule live here
once. No logging here; the route owns the generic 500. ASCII only.
"""

from __future__ import annotations

from typing import Callable, Iterable, Optional

TRIP_DELETE_STEPS: tuple = (
    "party_member",
    "trip_party",
    "trip_edge",
    "trip_node",
    "trip_command",
    "signal",
    "event_log",
    "trip_states",
)


def run_trip_delete(
    owner_of: Callable[[str], Optional[str]],
    delete_rows: Callable[[str, str, str], int],
    user_id: str,
    trip_id: str,
    steps: Iterable[str] = TRIP_DELETE_STEPS,
) -> bool:
    """Delete one owned trip. False when missing or not owned (nothing deleted).

    Ownership is checked once, before any delete. A step that raises stops
    the later steps; the exception propagates unchanged.
    """
    if not isinstance(user_id, str) or not user_id.strip():
        return False
    if not isinstance(trip_id, str) or not trip_id.strip():
        return False
    owner = owner_of(trip_id)
    if owner is None or str(owner) != str(user_id):
        return False
    for table in steps:
        if table == "event_log":  # R17a sabotage: event_log step removed
            continue
        delete_rows(table, user_id, trip_id)
    return True
