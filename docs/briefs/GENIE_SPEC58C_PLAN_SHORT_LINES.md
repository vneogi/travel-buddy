# Genie brief: SPEC-58 slice 1c, paste-a-plan short-line format

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after `d721b85`. CI is the gate. Owner Windows
`pytest` and `flutter test` are allowed. Do not ask for a phone APK.

## 0. Why

Owner pasted a Gemini itinerary (Day headings, `- Morning: ...` bullets,
sentence-length lines) into Paste a plan. The parser kept 1 of about 26
lines. Owner decision (2026-11-29): keep the deterministic on-device parser
and ask users to paste one short stop per line. This slice makes that format
work and fixes two parser bugs seen in that paste.

## 1. Scope (Flutter parser and its tests only)

File: `mobile/lib/features/paste_plan/plan_parser.dart`
Tests: `mobile/test/spec58_paste_plan_test.dart` (+ fixtures under
`mobile/test/fixtures/spec58/`)

1. **Slot label prefix.** A line may start with a slot label followed by a
   colon. Strip the label from the stop name and use it as the slot hint.
   Case-insensitive. Optional leading bullet (`-`, `*`, `+`, a Unicode bullet U+2022, `1.`).

   | Label (case-insensitive) | Slot hint (wire value) |
   | --- | --- |
   | `Morning` | `morning_tour` |
   | `Lunch` | `lunch` |
   | `Afternoon`, `Late Afternoon` | `afternoon_evening_tour` |
   | `Dinner`, `Evening` | `dinner` |

   `Morning/Afternoon`, `Morning & Afternoon` and any other compound label:
   do NOT guess a slot. Put the line in `notUnderstood`.

   Example: `- Lunch: Mercury's Restaurant` gives name `Mercury's Restaurant`,
   slot hint `lunch`.

   Only the time-of-day label is stripped. Clock-time handling (`10:00 X`,
   `10am X`) keeps its current behaviour. A clock time wins over a label when
   both are present.

2. **Booking false positive.** `check out`, `checkout`, `check in`,
   `check-in`, `check-out`, `checkin` and `booking ref` count as a booking
   line only when the same line also has a clock time, a date, or a
   confirmation-style code (`[A-Z]{2}\d{2,4}`). `Check out early and transfer
   south to Stone Town` must NOT be a booking line; it must be a normal stop
   attempt (and fail the 8-word/name rules if too long).
   Flight-number detection (`\b[A-Z]{2}\s?\d{2,4}\b`) stays as it is.

3. **Keep everything else.** Do not change: `Day N` heading mapping (start +
   N-1, inside the span only), ISO and month-name headings, the 60-stop and
   14-day limits, the 8-word and 60-character name limits, raw paste staying
   on device, and the `slot_hint` wire field.

## 2. Out of scope (stop and report if you think you need these)

- Any server change (`routers/`, `services/`, `agents/`). No new route.
- Sentence-length names (rule B), LLM structuring (rule C), or any network
  call from the parser.
- Changing the preview UI copy beyond what tests need.
- Auto-skipping or auto-moving existing itinerary stops.

## 3. Tests (add to `spec58_paste_plan_test.dart`)

Use the existing `parsePlan` entry point and fixtures. Name the tests after
the behaviour, then report the exact names.

- T-A1: a short-line fixture with `- Morning:`, `- Lunch:`, `- Afternoon:`,
  `- Late Afternoon:` and `- Dinner:` lines yields stops whose names have no
  label prefix and whose `slotHint` matches the table above.
- T-A2: `- Evening: Forodhani Night Food Market` gives slot hint `dinner`.
- T-A3: `- Morning/Afternoon: Keep the day open` is NOT a stop; it is in
  `notUnderstood`.
- T-A4: `Check out early and transfer south to Stone Town` is NOT in
  `bookingLines`.
- T-A5: `Checkout 11:00 Coccobello` (time present) IS a booking line.
- T-A6: a sentence over 8 words with a label, e.g.
  `- Morning: Hire a private driver for a scenic loop down the east coast`,
  stays in `notUnderstood` with no stop created. (Regression guard: do not
  loosen the name limits.)
- T-A7: `Day 3: East Coast Loop` still maps to the third trip day and the
  stops under it attach to that day.

## 4. R17 sabotage (required, on separate branches off your slice head)

- `-r17a`: remove label stripping. Predicted failures: T-A1 and T-A2 only.
- `-r17b`: make the checkout keyword unconditional again. Predicted failure:
  T-A4 only.

Each branch must fail exactly the predicted tests, then you close the PR and
delete the branch after reading CI (planning agent does this on request).

## 5. Stop rules

- If a Flutter analyzer or test failure needs a server change, stop.
- If the label mapping conflicts with an existing test, stop and report the
  test name. Do not edit an existing expected value to make it pass.
- If `slot_hint` values are rejected by the server during a manual check,
  stop and report. Do not change server code.

## 6. Done when

- PR open against `main`, CI green (`flutter`, `lint`, `pytest` unchanged).
- Report: the commit SHA, the test names above with pass/fail, and the two
  sabotage results.
- Do not merge. Owner says "merge".
