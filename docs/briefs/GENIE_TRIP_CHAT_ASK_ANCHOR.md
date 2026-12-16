# Genie brief: Ask distance anchor in the trip Chat (SPEC-25, server only)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear or a check fails, stop and report. Do not
widen scope.

Base: `origin/main` at or after `790b534`. CI is the gate. No phone code, no
APK, no UI, no migration, no hosted deploy, no Flutter install.

Owning spec: `docs/specs/SPEC-25-ask-anything.md`, with the 2026-11-30 and
2026-12-01 amendments (distance from the itinerary stop) and the 2026-12-06
owner decision in `docs/briefs/GENIE_ASK_CLOSEST_AND_DISTANCE.md`.

## 0. Why

Owner phone check on 2026-12-16 (hosted `00024-kc2`). In the trip Chat,
"closest market" answered "I can measure distance from a stop or hotel on a
trip with a map location. Open a trip, then ask again.", with a trip open.

Cause, read from `main`: the trip Chat reaches `AskService.handle_ask` through
`agents/state_machine.py` (the call near line 1598) and never passes `near`.
Only the Home "Ask about a place" screen builds an anchor
(`mobile/lib/features/ask/ask_anchor.dart`, sent as `near` on
`POST /api/v1/ask`). So every nearest or closest question in the trip Chat
gets the no-anchor text.

Owner decision 2026-12-16: the server picks the starting point from the trip's
own stops, with the same rule as "Ask about a place". When there is no stop or
hotel with a map location, say so plainly instead of "Open a trip".

## 1. Build

1. New module `services/ask_anchor.py` with a pure function
   `ask_anchor_for(nodes, now_utc, geo_region)` returning
   `{"label": str, "lat": float, "lng": float}` or `None`. `nodes` is the list
   of node dicts the state machine already builds
   (`trip_nodes_dicts`, from `model_dump(mode="json")`, so `scheduled_start` is
   an ISO string; parse it, accept a trailing `Z`). It is a port of
   `askAnchorFor` in `ask_anchor.dart`. Same rules, in this order:
   - no nodes: `None`.
   - Sort by `scheduled_start`. First day = day of the first node, last day =
     day of the last node. "Today" is the destination-local date of `now_utc`.
   - Today before the first day: the first node with `booking_type == "hotel"`
     that has coordinates; label suffix ` (your hotel)`; else `None`.
   - Today after the last day: `None`.
   - During the trip: the last node today that has already started
     (start at or before now) and has coordinates; label suffix
     ` (your H:MM AM/PM stop)` using the destination-local start time, 12-hour
     clock, minutes zero-padded, `12` for midnight and noon, exactly like
     `_clock` in the Dart file.
   - Otherwise the latest hotel with coordinates whose day is on or before
     today; suffix ` (your hotel)`; else `None`.
   - Label is the venue name plus the suffix, kept to 80 characters: if the
     name is too long, cut it and end it with `...` so the whole label is 80
     or fewer, exactly like `_label` in the Dart file.
   - Day comparisons use destination-local dates. Use
     `services.destination_tz.to_destination_local`, with the node's own
     `geo_region` when set, else the trip's `geo_region`. Do not use device
     time and do not use UTC dates.
   - A node "has coordinates" only when `lat` and `lng` are both present,
     finite, and in range (lat -90 to 90, lng -180 to 180). Anything else is
     treated as no coordinates; never raise. (`NearAnchor` in
     `routers/ask_router.py` would reject out-of-range values.)
   - Add no new rule. Do not look at node status, lock state or slot name:
     parity with the Dart file is the point. If you think a skipped stop should
     not anchor, report it; do not add it.
2. Trip Chat path. At the `handle_ask` call in `agents/state_machine.py`, pass
   `near=ask_anchor_for(trip_nodes_dicts, <the same now_utc used just above>,
   geo_region)` and `in_trip=True`. Do not touch the What Now branch above it.
3. `AskService.handle_ask` gets a new keyword `in_trip: bool = False`. In the
   existing no-anchor distance branch (the one that returns
   `DISTANCE_NO_ANCHOR_TEXT`): when `in_trip` is true, return a new constant
   `DISTANCE_NO_ANCHOR_IN_TRIP_TEXT` instead:
   `I can't find a stop or hotel with a map location to measure from right now.`
   Tier, path and intent are the same as the existing branch. When `in_trip` is
   false the existing text and behaviour stay exactly as they are
   (`POST /api/v1/ask` without `near` still returns the old exact text).
4. Privacy. The anchor is used for this computation only. Do not store it, add
   it to telemetry or logs, or put coordinates in any answer. The caption may
   carry the label (a venue name the traveller already sees), as it does today.
5. Known consequence, owner-approved as "the same rule as Ask about a place":
   a ranking question ("best museum") in the trip Chat now gets the sorted
   list with the `Closest to <label>, by straight-line distance (not by
   quality):` caption when an anchor exists, as it already does on the Ask
   screen. With no anchor it stays the plain ranking-caption list. Nothing else
   about ranking changes.
6. Nothing in `mobile/` changes. No new route, field, or schema.

## 2. Tests

Add `tests/test_trip_chat_ask_anchor.py` (new). Keep names fixed. Use region
`zanzibar_tanzania` (Africa/Dar_es_Salaam, UTC+3) and a fixed `now_utc`.

- TA1 during the trip the anchor is the last started stop with coordinates.
- TA2 a started stop without coordinates is skipped for the previous one that
  has them.
- TA3 during the trip with no started stop today, the anchor is the latest
  hotel on or before today.
- TA4 before the trip the anchor is the first hotel with coordinates, not a
  later hotel and not a non-hotel stop.
- TA5 after the trip, with no node with coordinates, or with no nodes, the
  result is `None`.
- TA6 destination-local day: a stop at 23:30 UTC the evening before is on the
  next local day, and "today" is decided by the local date, so the anchor
  differs from what a UTC date would give.
- TA7 the label is 80 characters or fewer for a very long venue name, ends the
  name with `...` when cut, and the suffix text matches the Dart file for
  AM, PM, noon and midnight.
- TA8 a node with NaN, infinite or out-of-range coordinates is ignored and
  never raises.
- TA9 through the same entry the phone uses (`POST /api/v1/trip/event` with an
  Ask message; reuse an existing harness in `tests/` that already drives an Ask
  message through the trip route, and report which), "closest market" on a
  trip with coordinates returns the caption `Closest to <label>, by
  straight-line distance (not by quality):` and up to three lines each ending
  ` -- about N km`, in ascending order.
- TA10 the same route, "closest market" on a trip where no node has
  coordinates returns exactly the in-trip text from section 1 step 3, and not
  the old text.
- TA11 `POST /api/v1/ask` with no `near` still returns the old exact text
  (`DISTANCE_NO_ANCHOR_TEXT`), unchanged.
- TA12 the trip route, "nearest beach" with an anchor: the existing
  retrieval-miss refusal, no km line.
- TA13 the answers in TA9 and TA10 contain no coordinate value, no rating and
  no stars symbol, and the emitted telemetry record has no lat, lng or label.
- TA14 the trip route, "best museum": with an anchor the sorted list with the
  distance caption; with no anchor the existing ranking-caption list, unchanged.

Existing tests (`tests/test_ask_closest_and_distance.py`,
`tests/test_ask_nearest_from_stop.py`, `tests/test_ask_best_place.py`,
`tests/test_spec25_*`, and the trip route tests) must pass without edits. If
an existing expected value conflicts, stop and report it; do not change it.

## 3. Preflight (before you write code)

- List every existing test that sends a ranking, nearest or closest question
  through the trip route or `state_machine`, with its expected text, and say
  which ones section 1 step 5 would change. Stop if any would.
- Confirm that `now_utc` at the `handle_ask` call site is the value tests can
  fix (`state.get("now_utc")`), and report how.
- Read `mobile/test/ask_anchor_test.dart` (NA1 to NA5) and say whether TA1 to
  TA5 cover the same cases. Read only; no edits.

## 4. R17 sabotage (separate branches off your green feature head, one file each)

One commit per branch, one file changed, no literal `true` or `false`
operands. Keep every new name in use so ruff does not stop CI before the tests
run. Predict the failing test names before you push, then report the names CI
shows. Do not change a test to match a prediction.

- `feat/trip-anchor-r17a`: before the trip, pick the last hotel instead of the
  first. Predicted failing: TA4.
- `feat/trip-anchor-r17b`: the state machine stops passing `near`. Predicted
  failing: TA9 and the anchor case of TA14.
- `feat/trip-anchor-r17c`: `in_trip` is ignored and the old no-anchor text is
  always used. Predicted failing: TA10.
- `feat/trip-anchor-r17d`: "today" is taken from the UTC date. Predicted
  failing: TA6.
- `feat/trip-anchor-r17e`: coordinates are not validated. Predicted failing:
  TA8.

## 5. Push guard and stop rules

- Backup branch `wip/trip-anchor` (push each working commit as you go).
  Feature branch `feat/trip-anchor` (push only when pytest -q, ruff check .,
  ruff format --check . and git diff --check are all clean). Sabotage branches
  as above.
- Before every push, run `git log` and `git ls-remote` on the target branch.
  If a commit appears that you did not make in this clone, stop and report. Do
  not build on it, and do not force-push.
- No PRs, no merge. The planning agent opens PRs and reads CI.
- No phone code, no APK, no migration, no hosted deploy, no Flutter install.
- No change to an existing expected value. If one conflicts, stop and report.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. Fix root
  causes. ASCII only in new files and docs. No hard-coded test counts in docs.

## 6. Done when

- `feat/trip-anchor` is pushed with the four gates clean.
- The five R17 branches are pushed, one commit each, each failing only the
  predicted tests.
- Your reply lists: the feature head SHA, the five sabotage branch names with
  commit SHAs, the preflight results (section 3), and any stop item.

## 7. Owner check after merge (planning agent, not Genie)

Hosted redeploy from `main`, no APK needed. In the trip Chat, "closest market"
gives the km list when the trip has a stop with a map location that has started
today, or, before the trip starts, a hotel with a map location. The Nungwi and
Zanzibar trips start after today, so they need a hotel with a map location;
without one the answer is the new plain sentence, which is the expected result.
