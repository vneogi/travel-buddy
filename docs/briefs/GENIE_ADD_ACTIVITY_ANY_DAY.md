# Genie brief: Add activity on every day (Flutter only)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file. CI is the
gate. Owner Windows `pytest` and `flutter test` are allowed. Do not ask for a
phone APK. This slice is Flutter only: no server change, no migration, no
Cloud Run redeploy.

Owning spec: `docs/specs/SPEC-42-flexible-trip-span.md`, section "Amendment
2026-11-29: Add activity on every day".

## 0. Why

Owner phone test (2026-11-29): "I could add only 1 activity per day." The
planner exists for in-trip flexibility, so adding a second or third stop to a
day must be possible.

Cause (read, not guessed):

- `mobile/lib/features/itinerary/itinerary_screen.dart` renders an "Add
  activity" action only through `_EmptyDayCard`, which is built only when a
  day group has no nodes. After the first add the day is no longer empty and
  has no add action. A day that holds only a multi-night hotel presentation is
  also not empty, so it has none either.
- The server already accepts an add on a day that has stops, when the chosen
  slot is free (`services/direct_add_service.py`, `day_context`: refusal
  `occupied` only when a flexible stop already holds that slot). Plain stops
  may sit on non-empty days (SPEC-42 amendment 2026-11-24).

Scope decision (owner, 2026-11-29): option A. Keep one flexible stop per slot
(Morning, Lunch, Afternoon, Dinner), so up to four a day plus bookings. Several
stops in one slot is NOT part of this brief and stays parked.

## 1. Behaviour

1. Every date section with at least one node shows a trailing "Add activity"
   row after its last card, keyed `day_add_<yyyy-mm-dd>` (use
   `directAddIsoDate`). It opens the same `_addToDate` flow and the same
   `DirectAddSheet` as the empty-day card, for that date. Offline refuses
   before any sheet, as today.
2. An empty date keeps its existing `_EmptyDayCard` and keyed
   `empty_day_add_<date>` and does NOT also get the new row.
3. `DirectAddSheet` gets an optional `occupiedSlots` set (default empty, so
   every existing call and test is unchanged). The caller computes it from the
   nodes of that date: a node counts when it is not locked, its kind is not
   `booking`, its status is not skipped, and its `slotName` is one of the four
   slots. Hotels never count.
4. In the sheet, a slot in `occupiedSlots` is disabled (not selectable) and a
   line under the chips says `Taken: <labels>.` using the existing slot labels
   (for example `Taken: Morning, Dinner.`). When all four are taken the line
   reads `All four slots on this day are taken. Move or skip a stop to make
   room.` The "No fixed time" window option is unchanged. It is reached only
   after choosing a slot (slot, then "Not in the list?", then "No fixed
   time"), so a day with all four slots taken cannot take a window add from
   this sheet. Accepted limitation (2026-11-29): move or skip a stop first.
5. The server stays the authority. If the client set is stale and the server
   answers `occupied` (or any refusal), the existing refusal copy shows
   exactly as today.
6. The row is disabled while the trip is processing, like the empty-day card.

## 2. Build (Flutter)

- `itinerary_screen.dart`: add a timeline item kind for the trailing row
  (`_TimelineItem.addRow(date)` or similar). Every loop that walks the flat
  list must skip it like a header: the next-node search, the
  `isLastHotelNight` check, `currentHeaderDate`, and anything else that reads
  `item.node!`. Missing one is a null crash; grep for `item.node!`,
  `items[j]` and `later.node!`.
- Build the row from the same `onAddToDate` callback the empty-day card uses.
- `direct_add_sheet.dart`: `occupiedSlots` parameter, disabled chips, caption.
- `_addToDate` computes `occupiedSlots` for the date from the current trip
  nodes and passes it in.
- No new network call. No change to `TripRepository` or request shapes.

## 3. Tests (new file `mobile/test/add_activity_any_day_test.dart`)

- AD1: a date with one stop shows `day_add_<date>`; an empty date shows only
  `empty_day_add_<date>` and not `day_add_<date>`.
- AD2: a date that holds only a hotel presentation shows `day_add_<date>`.
- AD3: tapping `day_add_<date>` opens the sheet for that date; a slot held by
  a flexible stop is disabled and the others are selectable; the `Taken:`
  line names the held slot.
- AD4: with all four slots held, all four chips are disabled and the
  all-taken copy shows.
- AD5: offline, tapping the row shows the offline banner and opens no sheet.
- AD6: a stop that is skipped or a booking does not count as holding a slot.

Existing tests must pass unchanged, in particular the checks that
`empty_day_add_<populated date>` is absent in `spec42_direct_add_test.dart`
and `spec42_uncatalogued_add_test.dart`, and the multi-night hotel rendering
tests. If any existing expected value must change, stop and ask.

## 4. R17 sabotage (separate branches off your slice head)

- `-r17a`: the sheet ignores `occupiedSlots` (chips never disabled).
  Predicted failures: AD3 and AD4.
- `-r17b`: the new row also renders on empty dates. Predicted failure: AD1
  only.
- `-r17c`: the row is not built for a date that holds only a hotel. Predicted
  failure: AD2 only.

If your own run shows a different set, report it as it is; do not adjust the
tests to match the prediction.

## 5. Stop rules

- A server change or migration is needed: stop.
- Allowing two flexible stops in one slot: out of scope, stop.
- An existing test's expected value must change: stop.
- No new `\$` in Dart outside the known price strings (R1); new text ASCII
  only (R14); no hard-coded test counts in docs (R16).

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, test names and
results, and the three sabotage results. Do not merge. No redeploy is needed
after merge; the owner rebuilds the APK to see it.
