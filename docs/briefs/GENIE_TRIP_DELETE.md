# Genie brief: delete one trip (server route and Home button)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file. CI is the
gate. Owner Windows `pytest` and `flutter test` are allowed. Do not ask for a
phone APK.

Owning spec: `docs/specs/SPEC-43-security-privacy-and-data-governance.md`,
section "Single-trip delete (owner, 2026-11-29)".

## 0. Why

The owner asked to delete a test trip (2026-11-29). There is no trip delete
route and no delete button. The only erase route, `POST /api/v1/me/erase`,
removes the whole account and must not be used for this. `event_log.trip_id`
references `trip_states` without `ON DELETE CASCADE` (migration 0001), so a
plain delete of the `trip_states` row fails while event rows exist.

## 1. Server

Route: `DELETE /api/v1/trip/{trip_id}` in `routers/trip_router.py`.

- Identity: the existing `resolve_identity` dependency.
- Missing trip, or a trip owned by another user: HTTP 404 with the same body
  `{"detail": "trip_not_found"}`. Do not reveal which case it is.
- Success: HTTP 204, no body.
- This is not a `/trip/event` event. Do not write an `event_log` row for it.

Delete order, children first. Reuse the ordering of `ERASE_STEPS` in
`services/data_rights_erase.py`, scoped to one trip instead of one user:

1. `party_member` rows whose party belongs to this trip (`trip_party.trip_id`
   is text; compare to the trip id as text)
2. `trip_party` rows for this trip
3. `trip_edge` rows for this trip
4. `trip_node` rows for this trip
5. `trip_command` rows for this trip
6. `signal` rows with this `trip_id` and the owner's `user_id`
7. `event_log` rows with this `trip_id` and the owner's `user_id`
8. the `trip_states` row (this `trip_id` and the owner's `user_id`)

Implementation rules:

- One service method, e.g. `delete_trip(user_id, trip_id) -> bool`, with both
  the Supabase backend and the in-memory backend. `False` means not found or
  not owned (route returns 404).
- Ownership is checked once, before any delete, against `trip_states`.
- Retry-safe: each step deletes only rows that still exist. If a step raises,
  later steps do not run and the route returns the existing generic 500. Log
  only the exception class and request id, as `routers/me_router.py` does.
  Never log trip titles, venue names or node names.
- Purge in-process caches for this trip. `services/data_rights_cache_purge.py`
  purges by identity. If it cannot purge one trip without purging the whole
  identity, STOP and report. Do not purge the whole identity.
- No tombstone. A backup restore can bring a deleted trip back; that is a
  known, accepted limitation for owner-only use.

## 2. Flutter

- Home, "Your trips" list (`_TripList` in
  `mobile/lib/features/home/home_screen.dart`): each trip row gets a
  three-dot menu with one item, "Delete trip".
- Confirm dialog, exact copy:
  - Title: `Delete this trip?`
  - Body: `This removes its plan, bookings and chat history from this phone and our server. This can't be undone.`
  - Buttons: `Keep` and `Delete` (destructive colour).
- Offline: do not call the API and do not queue. Show
  `Connect to the internet to delete a trip.`
- On 204 or 404: remove local data for that trip, then refresh Home:
  - `cache_trip` rows for the trip, and the trip in `cache_trip_list`
  - Ask history: `deleteAskHistoryForTrip`
  - `node_outcome` rows for the trip
  - `alert_cache` and `notification_cache` rows for the trip
  - pending `outbox` rows whose payload `trip_id` is this trip
  Use the current identity scope for every local delete.
- If the deleted trip's itinerary is open, navigate to Home.
- On 5xx or network error: keep everything and show
  `Couldn't delete the trip. Try again.`

## 3. Tests

pytest (in-memory backend unless a test needs the Supabase fake):

- D1: owner delete returns 204 and leaves no rows for that trip in any of the
  eight tables.
- D2: another user's delete returns 404 and the trip is untouched.
- D3: a second delete of the same trip returns 404.
- D4: the owner's other trip is untouched.
- D5: `event_log` rows for the deleted trip are gone; another trip's
  `event_log` rows remain.
- D6: a backend that raises on step 4 stops later steps; the `trip_states`
  row still exists; the route returns 500.

Flutter:

- F1: the menu shows "Delete trip"; tapping it opens the dialog; `Keep` makes
  no API call.
- F2: `Delete` calls `DELETE /trip/{id}`, removes the card, and clears the
  local trip cache and Ask history for that trip.
- F3: offline shows the offline copy and makes no API call.
- F4: a 500 keeps the card and shows the error copy.

## 4. R17 sabotage (separate branches off your slice head)

- `-r17a`: remove the `event_log` step. Predicted failures: D1 and D5.
- `-r17b`: skip the ownership check. Predicted failure: D2.
- `-r17c`: delete without showing the dialog. Predicted failure: F1.

## 5. Stop rules

- Any change to `/me/erase` behaviour or its tests: stop.
- Any schema migration: stop. This slice needs none.
- Cache purge cannot be trip-scoped: stop (section 1).
- Do not delete any real trip while testing against hosted.

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, test names and
results, and the three sabotage results. Do not merge. After the owner says
"merge", hosted needs a Cloud Run redeploy before the phone can use it.
