# Genie brief: Ask "best restaurant" (honest place answers, no invented ranking)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file. CI is the
gate. Owner Windows `pytest` is allowed. Do not ask for a phone APK. Server
only: no Flutter change, no migration, no new network call, no new data.
Cloud Run redeploy is needed after merge (the owner decides when).

Owning spec: `docs/specs/SPEC-25-ask-anything.md`, section "Amendment
2026-11-30: ranking questions about places".

## 0. Why

Owner phone test (2026-11-29): Ask "best restaurant" returned the
out-of-scope refusal: "I can help with questions about your trip venues,
hours, and local food. For other topics, try a general search." That is
honest about the data (catalog venues carry no ratings), but it is wrong on
two counts: the message does mention local food, and a traveller asking for a
place to eat should get the places we do have.

Cause (read, not guessed):

- `services/ask_service.py` `classify_ask_intent`: "best restaurant" hits no
  keyword in any intent set, so it scores 0 and returns `OUT_OF_SCOPE`.
- `_NEARBY_CATEGORY_MAP` already maps "food", "lunch" and "dinner" to
  restaurant and street food, and `retrieve_nearby_options` returns catalog
  venues for a region. So a catalog answer is available once the question
  routes to `NEARBY_OPTION`.
- `_COMPARE_KEYWORDS` contains "best of" and "which one". A question such as
  "which one is best of the two cafes" must keep routing to COMPARE.
- Catalog venues have no rating field in the catalog (ratings exist only in
  the live Google path in `services/google_maps_real.py`). SPEC-25 point 4:
  an answer we cannot source is `hedge` or `refuse`, never `assert`. So this
  slice must NOT rank places by quality.

## 1. Behaviour (owner-reviewable decisions)

1. A question with a ranking word AND a place word routes to `NEARBY_OPTION`
   and returns catalog venues for the trip's region, tier `hedge`, path
   `grounded_deterministic`, source class `curated_catalog`.
   - Ranking words: `best`, `top`, `good`, `great`, `nicest`, `favourite`,
     `recommend` (also `recommendation`), `where should i`.
   - Place words: the existing `_NEARBY_CATEGORY_MAP` keys (`food`, `eat`,
     `lunch`, `dinner`, `breakfast`, `coffee`, `quick meal`), plus `restaurant`,
     `cafe`, `bar`, `place`, `spot`, `beach`, `museum`, `market`.
   - A ranking word alone (for example "best time to visit") does not route.
2. Precedence: if the question also matches `_COMPARE_KEYWORDS` (for example
   "best of", "which one", "versus"), it stays COMPARE. This rule is tested.
3. Every answer from this path begins with the caption line, exactly:
   `We do not rank places by quality. These are places from our list for this area:`
   followed by the catalog lines (`f.text`, unchanged). The caption is the
   honest part; do not drop it, reword it, or claim any ordering.
4. No rating, star count, review count or "best" claim is ever added to the
   answer. The catalog list order is not a ranking; say nothing about order.
5. No venues in the region for that category: the existing refusal copy
   (`I don't have catalog options matching that in this region right now.`)
   with tier `refuse`, path `retrieval_miss`. Unchanged.
6. Out-of-scope refusal copy changes from the current text to exactly:
   `I can't rank places by quality, because we don't have review data. I can list places from our catalog for a meal or a type of place, and answer questions about hours and your trip. For other topics, try a general search.`
   It is shown only for out-of-scope questions (jokes, weather, translation).
   It must not mention "local food" for a question that has no place word.

## 2. Build (server)

- `services/ask_service.py`:
  - add the ranking and place word sets (module constants, lowercase);
  - in `classify_ask_intent`, before the final `OUT_OF_SCOPE` return: if a
    ranking word and a place word both hit and COMPARE scored 0, return
    `NEARBY_OPTION`. The existing scoring stays as it is for every other input;
  - in `handle_ask`, the NEARBY_OPTION branch prefixes the caption from
    rule 3 when the question is a ranking question (only then; plain nearby
    questions keep their current answer text);
  - replace the out-of-scope copy with rule 6's text.
- No change to `retrieve_nearby_options`, the catalog, the loader, the
  database or the Google path. Do not call Google, do not read ratings.

## 3. Tests (new file `tests/test_ask_best_place.py`)

- AB1: "best restaurant" (region with catalog food venues) returns path
  `grounded_deterministic`, intent `nearby_option`, tier `hedge`, and not
  `out_of_scope`.
- AB2: "top dinner spots" and "recommend a good cafe" route to
  `nearby_option`.
- AB3: every ranking answer starts with the exact caption from rule 3, and the
  catalog lines follow it unchanged.
- AB4: a ranking question with no catalog venues in the region returns the
  rule 5 refusal (tier `refuse`, path `retrieval_miss`).
- AB5: "which one is best of the two cafes" still routes to `compare`, and
  "best time to visit" and "tell me a joke" still route to `out_of_scope`
  (the new copy for the joke).
- AB6: no answer from the new path contains a star count, a rating, or the
  words `rating`, `stars` or `reviews`, and a test double on the Google client
  records zero calls.

Preflight (required before writing code, report it): search the existing tests
for "best", "top", "good", "recommend", "restaurant" and "out of scope" and
name every test that routes such a question. If any existing expected value
must change, STOP and ask. The only copy change allowed is rule 6's
out-of-scope text, and only if no existing test asserts the old text (the
preflight must say so).

## 4. R17 sabotage (separate branches off your slice head)

- `-r17a`: remove the ranking-word rule so "best restaurant" stays
  out-of-scope. Predicted failures: AB1 and AB2.
- `-r17b`: drop the caption prefix. Predicted failure: AB3 only.
- `-r17c`: add a rating field from the Google path to the answer. Predicted
  failure: AB6 only.

Avoid literal `true` or `false` operands in sabotage conditions (analyze and
dead-code issues). If your run shows a different set, report it as it is.

## 5. Stop rules

- Any ranking by quality, any rating, review count or star value in an answer:
  stop.
- Any new network call, any new data source, any catalog or migration change:
  stop.
- An existing test expected value must change (other than the copy rule in
  section 3): stop and ask.
- No new `\$` in Dart (no Dart change expected); new text ASCII only (R14);
  no hard-coded test counts in docs (R16).

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight
list of existing tests checked, test names and results, and the three
sabotage results. Do not merge. After the owner says "merge", hosted needs a
Cloud Run redeploy (the owner decides when).
