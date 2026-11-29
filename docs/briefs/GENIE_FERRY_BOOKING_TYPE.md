# Genie brief: ferry booking type

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file, and after
`docs/briefs/GENIE_DRIVER_CARD_BOOKINGS.md` is merged (this brief reuses its
`isTravelBookingType` helper). CI is the gate. Owner Windows `pytest` and
`flutter test` are allowed. Do not ask for a phone APK.

Owning spec: `docs/specs/SPEC-10-booking-anchors.md`, section "Amendment
2026-11-29: ferry booking type". Related: SPEC-57 (Arrival armor), SPEC-55
(transfers, decision 3: no database change).

## 0. Why

The Stone Town ferry is booked today as a Train, and the card says "Train".
The owner recorded this as acceptable until a later type (SPEC-57 2026-11-27)
and asked on 2026-11-29 for the type to be added. A ferry behaves like a train
for scheduling (travel anchor), so the change is a new label and icon plus
every place that already treats `train` as travel.

## 1. Decisions (owner-reviewable)

1. New booking type string `ferry`. Existing `flight`, `hotel`, `train`,
   `tour` are unchanged.
2. No migration. `booking_type` is free text in every table. The one place
   with a closed list is the normalised `node_type` column
   (`itinerary_normaliser.py`: `flight`, `hotel`, `train`, else `activity`).
   A ferry is stored there as `train`; its `booking_type` column stays
   `ferry` and is what the app reads back. If you find that anything derives
   the booking type from `node_type`, or that a schema change is needed:
   stop.
3. A ferry is a travel anchor exactly like `train` everywhere the code treats
   `train` as travel. Do not give it behaviour of its own.
4. Existing trips: a booking saved as `train` stays `train` and keeps working,
   including Arrival armor for the Stone Town ferry hub. The owner can change
   the type through the existing edit path. No data migration.
5. Default duration for a ferry in the Add booking sheet: 120 minutes, the
   same as `train`. It is a starting value the traveller can change, not a
   claim about any crossing.

## 2. Server

- `services/itinerary_normaliser.py`: map `ferry` to node type `train` (see
  decision 2). Nothing else there changes.
- `services/booking_reflow.py`: add `ferry` to `_TRAVEL_TYPES` and update the
  docstring lines that name flight and train.
- `services/day_slots.py`: the morning-departure rule (before 12:00) applies
  to `ferry` as it does to `flight` and `train`; update the docstring.
- `models/schemas.py`: add `"ferry"` to the booking type comment.
- Search the server for every other place that compares a booking type with
  `"train"` and handle `ferry` the same way. If any site treats `train` and
  `flight` differently so that the right answer for `ferry` is unclear,
  stop and ask; do not guess.

## 3. Flutter

- `add_booking_sheet.dart`: a fifth chip `ferry` with `Icons.directions_boat`
  and default duration 120 (decision 5).
- `activity_card.dart`: icon `Icons.directions_boat`, label `Ferry`.
- `booking_reflow_sheet.dart`: treat `ferry` like `train` (travel set and the
  doc comment); better, call `isTravelBookingType` from the Driver Card brief.
- `booking_parser.dart`: `_detectBookingType` returns `ferry` when the text
  contains `ferry`. The check must come before the flight check, because
  `terminal` already maps to `flight` and "ferry terminal" must not become a
  flight. Add no other keyword.
- `mobile/assets/arrival_hubs.json`: `stone_town_ferry` `booking_types`
  becomes `["train", "ferry"]` (keep `train` for trips already saved).
- Arrival armor, Driver card menu and the reflow `move_next_day` behaviour
  need no further change; confirm by test.

## 4. Tests

pytest (new file `tests/test_ferry_booking_type.py`):

- FT1: adding a `ferry` booking through `/trip/event` stores and returns
  `booking_type` `ferry`.
- FT2: a ferry booking saved through the normaliser has node type `train` and
  reads back as `booking_type` `ferry`.
- FT3: a 15:00 ferry booking gets the same reflow classification as a 15:00
  train (arrival kind); an 09:00 ferry like an 09:00 train (morning kind).
- FT4: `day_slots` for a morning ferry removes the morning tour, as for a
  train.

Flutter (new file `mobile/test/ferry_booking_type_test.dart`):

- FF1: the Add booking sheet shows a Ferry chip with the boat icon and sets
  120 minutes by default.
- FF2: the parser returns `ferry` for "Azam Marine ferry Dar es Salaam to
  Zanzibar" and for "Ferry terminal check in"; it still returns `flight` for
  "Terminal 2 boarding pass".
- FF3: the activity card shows the Ferry label and boat icon.
- FF4: Arrival armor is offered for a Zanzibar ferry booking and still for a
  Zanzibar `train` booking.
- FF5: the reflow sheet logic treats a ferry like a train.

One existing assertion changes, owner-approved: in
`mobile/test/spec57_flat_fares_test.dart` (test 8) `expect(ferry.bookingTypes,
['train'])` becomes `['train', 'ferry']`. No other existing expected value may
change. List the old and new line in your report.

## 5. R17 sabotage (separate branches off your slice head)

- `-r17a`: the normaliser stores `ferry` as `activity`. Predicted failure:
  FT2 only.
- `-r17b`: the parser checks `flight` before `ferry`. Predicted failure: FF2
  only.
- `-r17c`: the activity card label falls back to "Booking" for `ferry`.
  Predicted failure: FF3 only.

If your own run shows a different set, report it as it is.

## 6. Stop rules

- Any migration or Supabase change: stop (SPEC-55 decision 3).
- An existing test other than the one named above must change: stop.
- A server site where `ferry` has no clear `train`-equivalent: stop and ask.
- Do not add fares, routes, operators or times for any ferry. Data stays in
  the bundled hub file, owned by the owner.
- No new `\$` in Dart outside the known price strings (R1); new text ASCII
  only (R14); no hard-coded test counts in docs (R16).

## 7. Done when

PR open against `main`, CI green, report with the commit SHA, test names and
results, the one changed assertion, and the three sabotage results. Do not
merge. After the owner says "merge", hosted needs a Cloud Run redeploy for the
server part, and the owner rebuilds the APK for the phone.
