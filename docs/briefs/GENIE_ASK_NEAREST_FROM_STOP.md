# Genie brief: Ask ranking questions sorted by distance from your stop

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after `a251e8c` (slice 1, PR #440,
`docs/briefs/GENIE_ASK_BEST_PLACE.md`, merged 2026-11-30). CI is the gate. Owner Windows `pytest`
and `flutter test` are allowed. No APK is required for merge; the owner tests
on the phone after a hosted deploy.

Owning spec: `docs/specs/SPEC-25-ask-anything.md`, section "Amendment
2026-11-30 (b): distance from your itinerary stop".

## 0. Why

Owner decision (2026-11-30): a ranking question ("best restaurant") should list
the closest catalog places to where the traveller is in the itinerary, not an
unordered list. Live phone GPS is NOT used in this slice (precise location is
sensitive under SPEC-43 and the consent screen is parked).

Facts (read, not guessed):

- Catalog venues carry `lat` and `lng` (`venues_rag`, and
  `supabase_service.list_venues_for_region` selects them).
- Trip nodes on the phone carry optional `lat` and `lng`
  (`mobile/lib/data/models.dart`).
- The Ask screen (`mobile/lib/features/ask/trip_optional_ask_screen.dart`)
  posts `POST /api/v1/ask` with `question` and `geo_region` only; its default
  region is the region of the trip with the latest `updatedAt`.
- `/ask` refuses `trip_id` with `use_trip_event`. That stays as it is.

## 1. Behaviour

1. The phone works out an anchor (a stop with stored coordinates) and sends it
   with the question. The server sorts ranking answers by straight-line
   distance from that anchor.
2. Anchor rule (phone, pure function, device local date and time):
   - The trip is the one the screen already uses for its default region, and
     only when the selected region equals that trip's region.
   - During the trip (today is on or between the trip's first and last node
     dates): the last node today whose start time is at or before now and that
     has `lat` and `lng`. Label: `<title> (your <h:mm AM/PM> stop)`.
   - During the trip with no such node yet today: the most recent hotel node
     (`bookingType == 'hotel'` or `nodeType == 'hotel'`) dated on or before
     today that has `lat` and `lng`. Label: `<title> (your hotel)`.
   - Before the trip: the first hotel node of the trip that has `lat` and
     `lng`. Label: `<title> (your hotel)`.
   - After the trip, or no node qualifies: no anchor. Nothing is sent and the
     slice 1 answer is unchanged.
   - Never geocode, never invent or copy coordinates from another node, never
     use device location.
3. Request: `AskRequest` gains an optional `near` object
   `{"label": str (1 to 80 chars), "lat": float (-90..90), "lng": float (-180..180)}`.
   Extras stay forbidden (422). `trip_id` stays refused.
4. Server, ranking questions only (the slice 1 routing rule), when `near` is
   present:
   - candidates are the same category-filtered catalog venues; venues without
     coordinates are skipped;
   - sort by haversine distance from `near`, take the first 3;
   - the caption becomes exactly:
     `Closest to <label>, by straight-line distance (not by quality):`
   - each line ends with ` -- about <d> km`, `<d>` with one decimal
     (for example `about 0.4 km`);
   - tier `hedge`, path `grounded_deterministic`, source class
     `curated_catalog`, as in slice 1.
5. Without `near`, or for non-ranking questions: behaviour is exactly slice 1
   and today's nearby path. Plain nearby questions ("coffee nearby") are NOT
   sorted in this slice.
6. Privacy: `near` is used for this one answer only. It is not stored, not
   written to telemetry (`AskTelemetry`), not logged, and not echoed except the
   label inside the answer text.

## 1b. Two fixes found in the slice 1 review (owner 2026-11-30)

7. Routing: today a ranking place question routes to `nearby_option` only when
   every intent scores 0. "Where is the best restaurant?" and "What is the best
   cafe?" hit the generic `_PLACE_KEYWORDS` ("where is", "what is") and go to
   `place_identity`. New rule: a ranking place question
   (`is_ranking_place_question`) with COMPARE at 0 routes to `nearby_option`
   when the top intent is `place_identity` or nothing scored. Every other
   intent (opening hours, dish fact, plan change, trip current or next, today
   or tonight, practical rule) keeps winning.
8. Categories: `_NEARBY_CATEGORY_MAP` knows food words only, so "best museum",
   "best bar" and "best market" get the cafe and restaurant list. Add
   `museum` to `["museum", "gallery"]`, `bar` to `["bar"]`, `market` to
   `["market"]` (catalog categories that exist today). This applies to plain
   nearby questions too.
9. A ranking question whose only place word has no catalog category
   (today: `beach`) returns the existing retrieval-miss refusal
   (`I don't have catalog options matching that in this region right now.`),
   never the cafe and restaurant fallback. `place` and `spot` on their own keep
   the cafe and restaurant default under the caption.

## 1c. Decisions from your preflight (planning agent, 2026-12-01)

10. Fake repository (A1): add the optional `near` parameter to the existing
    `_FakeRepo.askWithoutTrip` override in
    `mobile/test/spec25_trip_optional_ask_test.dart`. Keep one method on the
    real repository (no second method). This is a signature change only; no
    expected value in that file may change. Report the one-line diff.
11. Where the stops come from (B2): read the trip saved on the phone
    (`OfflineDatabase.getCachedTrip`, the `cache_trip` table), for the trip the
    Ask screen already uses for its default region. No network call, and the
    screen never calls `getTrip`. If the trip is not cached, or the cached JSON
    cannot be read, there is no anchor and the answer is today's (slice 1)
    answer. The screen must not fail or show an error for a missing anchor.
    Add the cache read behind a small injectable function so tests can supply
    cached trip JSON (a fake, no database).
12. Add test NA7 (phone): no cached trip gives no anchor and the repository
    sends no `near` key; a cached trip with a qualifying stop sends it.

## 2. Build

Server:

- `routers/ask_router.py`: `AskRequest.near` (a small closed Pydantic model,
  `extra="forbid"`), passed to `handle_ask` as a keyword.
- `services/ask_service.py`: distance sort and caption for ranking answers
  when `near` is given; the routing rule in item 7; the category map and the
  no-category refusal in items 8 and 9 (this slice may change
  `retrieve_nearby_options` for these items only). A small pure `haversine_km(lat1, lng1, lat2, lng2)`.
  No network call, no Google, no ratings.

Phone:

- New `mobile/lib/features/ask/ask_anchor.dart`: pure
  `AskAnchor? askAnchorFor(List<TripNode> nodes, DateTime now)` (use the real
  node class name) returning `label`, `lat`, `lng`.
- `trip_optional_ask_screen.dart`: compute the anchor for the default trip when
  the selected region matches; pass it on.
- `repositories.dart` `askWithoutTrip`: optional `near`; send the `near` key
  only when an anchor exists. Still never sends `trip_id`.
- No visible UI change beyond the answer text.

## 3. Tests

Server, new `tests/test_ask_nearest_from_stop.py`:

- NS1: ranking question with `near` returns the 3 closest category venues in
  distance order, with the exact caption and `about <d> km` suffixes.
- NS2: venues without coordinates are skipped, never placed first.
- NS3: no `near` returns exactly the slice 1 answer (caption and lines).
- NS4: plain nearby question with `near` is unchanged (not sorted).
- NS5: `near` out of range, empty label, label over 80 chars, or an extra key
  returns 422; `trip_id` still returns 422 `use_trip_event`.
- NS6: telemetry and logs carry no `lat` or `lng` from `near` (capture the
  emitted telemetry and assert neither number appears).

- NS7: "Where is the best restaurant?" and "What is the best cafe?" route to
  `nearby_option`; "What time does <catalog venue> open?" still routes to
  `opening_hours`; "which one is best of the two cafes" still routes to
  `compare`.
- NS8: "best museum" lists only museum or gallery venues, "best bar" only bar
  venues, "best market" only market venues; "museum nearby" (plain) lists
  museum or gallery venues.
- NS9: "best beach" returns the retrieval-miss refusal, tier `refuse`, path
  `retrieval_miss`, and no restaurant or cafe line.

Phone, new `mobile/test/ask_anchor_test.dart`:

- NA1: during the trip, after a started stop with coordinates, the anchor is
  that stop with the `(your h:mm AM/PM stop)` label.
- NA2: started stop without coordinates is skipped for the previous one that
  has them.
- NA3: during the trip, no started stop today: the latest hotel on or before
  today.
- NA4: before the trip: the first hotel with coordinates.
- NA5: after the trip, or no node with coordinates: null.
- NA6: the repository sends `near` only when the anchor is not null and never
  sends `trip_id` (fake API client).

Preflight (report before coding): list existing tests that post to `/ask` or
build `AskRequest`, existing Ask screen widget tests, and every existing test
whose question contains a ranking word with "where is" or "what is" (for
example `test_spec14_dietary_retirement.py` "Where is a good restaurant?",
which will now route to `nearby_option`; it checks the food disclaimer only)
or a museum, bar or market nearby question. If an existing
expected value must change, STOP and ask.

## 4. R17 sabotage (separate branches off your slice head)

- `-r17a`: sort by catalog order instead of distance. Predicted: NS1 only.
- `-r17b`: write `near` into telemetry. Predicted: NS6 only.
- `-r17d`: remove the item 7 routing rule. Predicted: NS7 only.
- `-r17e`: remove the `museum`, `bar` and `market` map entries. Predicted:
  NS8 only (NS9 too if your fallback code shares the path; report it).
- `-r17c`: in `askAnchorFor`, ignore the coordinates check for started stops.
  Predicted: NA2 (and NA5 if a no-coordinates case reaches that branch; report
  what you see).

Avoid literal `true` or `false` operands in sabotage conditions. Report the
actual failing set as it is.

## 5. Stop rules

- Any use of device location, geocoding, or coordinates not stored on a node:
  stop.
- Any storage or logging of `near`: stop.
- Any ranking by quality, rating or review data: stop.
- A catalog category that does not exist in the catalog files: stop (do not
  add a `beach` category).
- An existing expected value must change: stop and ask.
- No new `\$` in Dart; ASCII only in new files (R14); no test counts in docs
  (R16).

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight
list, test results and the five sabotage results. Do not merge. Hosted needs
a Cloud Run redeploy and a new APK after merge (the owner decides when).
