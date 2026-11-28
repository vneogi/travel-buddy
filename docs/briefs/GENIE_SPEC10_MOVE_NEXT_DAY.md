# Genie brief: SPEC-10 reflow amendment, move to the next day

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file. CI is the
gate. Owner Windows `pytest` and `flutter test` are allowed. Do not ask for a
phone APK.

Owning spec: `docs/specs/SPEC-10-booking-anchors.md`, "Amendment
2026-11-29: move to the next day". Base slice:
`docs/briefs/GENIE_SPEC_10_BOOKING_HITL_REFLOW.md` (on main, PR #314).

## 0. Why

Owner (2026-11-29): after adding a flight, the stops that no longer fit the
day (for example the morning stop before landing) should move to the next day
instead of being skipped, and the next day's stops should reorder
automatically, like swap but automatic. Today the only result is skip in
place (struck-through card).

This stays human-in-the-loop. The sheet shows the full plan; nothing is
saved until the traveller confirms.

## 1. New intent `move_next_day`

- Add the wire string `move_next_day` to `BOOKING_REFLOW_INTENTS`
  (`services/booking_reflow.py`) and to the Flutter mirror.
- Offer it only when the proposal has at least one extra node and every
  listed day has a following trip day in the same city. Otherwise do not
  offer it.
- When offered, put it first in `intents` and set `default_intent` to
  `move_next_day`. When not offered, the default stays `conservative`.
- Existing intents keep their exact behaviour.

## 2. Move plan (server, deterministic, dry run on a copy)

The extra nodes are the ones `conservative` would skip. Walk them in order:
listed day ascending, then `SLOT_ORDER`.

For an extra node E on day D with slot S:

1. Target is day D+1, same slot S. Never change a node's slot.
2. If no flexible, non-skipped node holds slot S on D+1 (same city), the
   chain is just E.
3. If node X holds S on D+1, X joins the chain and targets D+2, slot S. Keep
   going until a day with S free. That is the "reorder".
4. Apply the chain on a deep copy, from the free end backwards, each step
   through `services/move_service.py` `apply_move` with all its existing
   predicates (slot type, span, corridor city, occupancy, opening hours,
   walking, next lock).
5. If any step refuses, or the chain would pass the trip end or enter another
   city, E is not moved: E falls back to skip (same as `conservative`), and
   no node in its chain moves. Keep `apply_move`'s refusal code as the
   reason.
6. Chains are bounded by the number of remaining trip days (at most 14).

Do not change `apply_move` or `compute_remaining_slots` behaviour. If
`apply_move` cannot be reused as is, stop and report.

## 3. DTO addition (only when `move_next_day` is offered)

Add `move_plan` to the existing `booking_reflow` proposal. Closed shape:

```text
move_plan: list of {
  node_id:   str
  from_date: "YYYY-MM-DD"
  to_date:   "YYYY-MM-DD" or null   # null when outcome is "skip"
  slot:      str
  outcome:   "move" | "skip"
  reason:    str or null            # apply_move refusal code when "skip"
}
```

Bumped nodes appear as their own `move` entries. No venue or node names in
the DTO or in logs. Omit `move_plan` when `move_next_day` is not offered.

## 4. Confirm

`confirm_booking_reflow` with `preferences.intent = "move_next_day"` must
also send `preferences.expected_plan`: the `move_plan` entries as
`{node_id, to_date, outcome}`.

- The server recomputes the plan. If it differs from `expected_plan`, return
  409 with `{"error": "reflow_plan_changed"}` and the copy
  `Your trip changed. Review the new plan.` No mutation.
- If equal, apply every move and every skip in one structural edit through
  the existing confirm path (one version bump). No partial apply.
- Light event, canned message, no LLM, no reroute quota (unchanged).

## 5. Flutter `BookingReflowSheet`

- New option label: `Move to the next day`. Preselected when it is the
  default.
- When selected, list each plan entry using names from the nodes the client
  already has (`result.updatedNodes`), not from the server:
  - move: `<name>: <from date> to <to date>, <slot label>`
  - skip: `<name>: can't move, will be skipped` plus the existing refusal copy
    for that reason from `move_service.REFUSAL_COPY` mirrored on the client,
    or a generic `It doesn't fit on later days.` when there is no mirror.
- Bumped entries are grouped under `Also moves`.
- Confirm sends intent `move_next_day` and `expected_plan`. On 409
  `reflow_plan_changed`, show the copy and refresh the trip.

## 6. Out of scope

- Moving to earlier days, changing slots, packing new venues, cross-city
  moves.
- Arrival vs departure classification of flights (a 10:00 flight still uses
  the existing hour rules).
- Hiding skipped cards.
- Anything on `/trip/create`, `pack_day` or swap candidates.

## 7. Tests

pytest:

- M1: 10:00 flight on D with a morning stop; D+1 morning free. Plan moves the
  stop to D+1 morning; confirm applies it; its slot is unchanged.
- M2: D+1 morning held by X; D+2 morning free. Plan moves E to D+1 and X to
  D+2; confirm applies both.
- M3: the chain would pass the trip end. E is `skip`; X does not move.
- M4: the target slot is closed for E. E is `skip` with reason
  `closed_hours`; nothing in its chain moves.
- M5: corridor trip where D+1 is another city: `move_next_day` is not
  offered.
- M6: booking on the last trip day: `move_next_day` is not offered.
- M7: confirm with a stale `expected_plan` returns 409
  `reflow_plan_changed` and changes nothing.
- M8: existing slice-1 intents behave as before. Only tests that assert
  `default_intent == "conservative"` in a case where `move_next_day` is now
  offered may change; list each one in the PR description.

Flutter:

- F1: the sheet shows `Move to the next day` preselected when offered and
  lists moves, skips and `Also moves`.
- F2: confirm sends `move_next_day` with `expected_plan`.
- F3: a skip entry shows its reason copy.

## 8. R17 sabotage (separate branches off your slice head)

- `-r17a`: move only into a free slot, never bump (no chain). Predicted
  failure: M2.
- `-r17b`: skip the `expected_plan` comparison. Predicted failure: M7.
- `-r17c`: Flutter sends the intent without `expected_plan`. Predicted
  failure: F2.

## 9. Stop rules

- `apply_move` or `compute_remaining_slots` would need a behaviour change.
- The confirm path cannot apply moves and skips in one version bump.
- Any existing test outside M8's allowance needs a changed expected value.
- Any schema migration. This slice needs none.

## 10. Done when

PR open against `main`, CI green, report with the commit SHA, test names and
results, the M8 list, and the three sabotage results. Do not merge. After the
owner says "merge", hosted needs a Cloud Run redeploy.
