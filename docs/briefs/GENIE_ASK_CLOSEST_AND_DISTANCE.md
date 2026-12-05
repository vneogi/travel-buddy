# Genie brief: Ask routing fix for "closest" and "nearest" (SPEC-25, server only)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear or a check fails, stop and report. Do not
widen scope.

Base: `origin/main` at or after `14c9b9b` (the build the owner tested on phone;
docs since then are PR #499 and #502). CI is the gate. No phone code, no APK,
no UI, no migration, no hosted deploy, no Flutter install.

Owning spec: `docs/specs/SPEC-25-ask-anything.md`, with the 2026-11-30 and
2026-12-01 amendments (ranking questions and distance from the itinerary stop).

## 0. Why

The owner checked Ask on phone (APK 14c9b9b, PR #502). Two problems:

1. BUG. "closest market" returns the opening-hours answer. Keyword scoring in
   `services/ask_service.py` (`classify_ask_intent`, `_score`) uses substring
   matching (`kw in lower`), so the hours keyword `close` matches inside
   `closest`. The same substring rule also lets `open` match inside other words.
2. NEW RULE, owner decision 2026-12-06: "nearest" and "closest" should get the
   distance answer, the same way "best" questions do today. Today distance
   applies only to ranking questions (`is_ranking_place_question`, which needs a
   word such as best, top, good, great or recommend). "nearest museum" returns
   the out-of-scope copy, which is wrong for a distance question.

## 1. Build

1. Keyword matching for the hours set. Stop matching a short hours keyword as
   a substring of a longer word. Concretely: `close` must match only as a whole
   word, so `closest`, `closer` and `closeness` no longer score hours, while
   `closed`, `close`, `closing` and `closes` still do. Use a word-boundary
   match for the hours keyword `close` only. Do not change how any other
   keyword matches unless a preflight check (section 3) needs it. Keep the
   change inside `services/ask_service.py`.
2. Distance words. Add `_DISTANCE_WORDS = ("nearest", "closest")` next to
   `_RANKING_WORDS`. Add `is_distance_place_question(message)`: a distance word
   AND a place word from `_RANKING_PLACE_WORDS`, and no COMPARE keyword. Match
   whole words with the existing `_has_word` helper.
3. Routing. In `classify_ask_intent`, route to `NEARBY_OPTION` when a distance
   question matches, with the same conditions the ranking rule uses today:
   COMPARE scores 0, and the top intent is `place_identity` or nothing scored.
   Every other intent keeps winning. Keep the existing ranking rule unchanged.
4. Answer, in the NEARBY_OPTION branch of `answer_question` (around line 2083):
   - A distance question with a `near` anchor: the same sorted list as a
     ranking question with `near` (`nearest_nearby_options`, first three, each
     line ends ` -- about N km`), with the caption
     `Closest to <label>, by straight-line distance (not by quality):`. Reuse
     the existing code path; do not write a second one.
   - A distance question with no `near` anchor, and a place word that has a
     catalog category: return this text exactly, and nothing else:
     `I can measure distance from a stop or hotel on a trip with a map location. Open a trip, then ask again.`
     Tier and path follow the existing "no anchor" answers for NEARBY_OPTION.
     Do not show a list, and do not use the ranking caption.
   - A distance question whose place word has no catalog category (today
     `beach`): the existing retrieval-miss refusal, unchanged.
5. Phone parity: nothing in `mobile/` changes. The phone already sends `near`
   for a ranking question; check (section 3) that it sends `near` for a
   distance question too, and report if it does not. Do not change the phone
   in this brief; if it needs changing, stop and report.

## 2. Tests

Add `tests/test_ask_closest_and_distance.py` (new). Keep names fixed.

- CD1 "closest market" classifies as `nearby_option`, not `opening_hours`.
- CD2 "close" alone, "is it closed", and "what time does it close" still
  classify as `opening_hours`.
- CD3 "nearest museum" and "closest museum" classify as `nearby_option`.
- CD4 "where is a bar" still classifies as `place_identity` (no distance word).
- CD5 "nearest beach" with a `near` anchor returns the retrieval-miss refusal
  and no km line.
- CD6 "nearest museum" with a `near` anchor returns the caption
  `Closest to <label>, by straight-line distance (not by quality):` and up to
  three lines, each ending ` -- about N km`, in ascending km order.
- CD7 "nearest museum" with no `near` returns exactly the no-anchor text in
  section 1 step 4, with no list line and no ranking caption.
- CD8 "best museum" behaviour is unchanged: with `near`, the sorted list; without,
  the ranking caption list (the existing tests cover this; CD8 checks it again).
- CD9 a COMPARE question with a distance word ("compare the nearest cafes")
  does not route to `nearby_option` through the distance rule.
- CD10 the answer text never contains a rating, a stars symbol or the word
  "best" added by the server, and never a user id or coordinate value in the
  caption.

Existing tests in `tests/test_spec25_*`, `tests/test_ask_best_place.py` and
`tests/test_ask_nearest_from_stop.py` must pass without edits. If an existing
expected value conflicts, stop and report it; do not change it.

## 3. Preflight (before you write code)

- Run `classify_ask_intent` over every string in the existing tests under
  `tests/` that mention "close", "closed", "closing" or "closest", and list any
  result that changes under section 1 step 1. Stop if one would change.
- Confirm the phone builds `near` for a ranking question (`mobile/lib/features/ask/`
  and `mobile/lib/data/repositories.dart`), and report whether a distance
  question would also send it. Read only; no edits.
- Confirm no existing test asserts the out-of-scope copy for "nearest" or
  "closest". If one does, stop and report.

## 4. R17 sabotage (separate branches off your green feature head, one file each)

One commit per branch, one file changed, no literal `true` or `false` operands.
Keep every new name in use so ruff does not stop CI before the tests run.
Predict the failing test names before you push, then report the names CI shows.
Do not change a test to match a prediction.

- `feat/ask-closest-r17a`: the hours keyword `close` goes back to substring
  matching. Predicted failing: CD1 only.
- `feat/ask-closest-r17b`: `is_distance_place_question` ignores the place word.
  Predicted failing: CD9 only.
- `feat/ask-closest-r17c`: the no-anchor distance answer returns the sorted list
  with no `near`. Predicted failing: CD7 only.
- `feat/ask-closest-r17d`: the distance rule is not added to the routing (step
  3). Predicted failing: CD3 and CD6.

## 5. Push guard and stop rules

- Backup branch `wip/ask-closest` (push each working commit as you go). Feature
  branch `feat/ask-closest` (push only when pytest -q, ruff check ., ruff format
  --check . and git diff --check are all clean). Sabotage branches as above.
- Before every push, run `git log` and `git ls-remote` on the target branch. If a
  commit appears that you did not make in this clone, stop and report. Do not
  build on it, and do not force-push.
- No PRs, no merge. The planning agent opens PRs and reads CI.
- No phone code, no APK, no migration, no hosted deploy, no Flutter install.
- No change to an existing expected value. If one conflicts, stop and report.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. Fix root
  causes. ASCII only in new files and docs. No hard-coded test counts in docs.

## 6. Done when

- `feat/ask-closest` is pushed with the four gates clean.
- The four R17 branches are pushed, one commit each, each failing only the
  predicted tests.
- Your reply lists: the feature head SHA, the four sabotage branch names with
  commit SHAs, the preflight results (section 3), and any stop item.
