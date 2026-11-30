# Genie brief: venue signal curation loader (owner-run script, still switched off)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` AFTER the SPEC-59 table PR (`docs/briefs/GENIE_VENUE_SIGNAL_TABLE.md`,
migration 0028, flag `VENUE_SIGNALS_LIVE`) has merged. Do not start before
that. CI is the gate. Owner Windows `pytest` allowed. No APK, no phone check,
no hosted deploy (the script is not part of the Cloud Run image behaviour: no
route calls it).

Owning spec: `docs/specs/SPEC-59-venue-signals.md`, section "Amendment
2026-11-30: curation loader".

## 0. Why

Owner (2026-11-30): ratings and unique local data points are core to the
product and later to sponsored placement. The table exists and is switched
off. This slice gives the owner a safe way to put first-party curation ratings
into it now, so the data is ready when the flag is turned on. Nothing is shown
to a traveller and no Ask or ranking code reads the table.

Design choice (read, not guessed): there is no admin HTTP route in the app
except the debug router, and adding a write route would add attack surface
before the SPEC-43 consent and admin work is done. So the writer is an
offline script the owner runs with the service key, the same pattern as
`scripts/load_venues.py` (validate everything first, dry run, idempotent
upsert).

## 1. Behaviour

1. New `scripts/load_venue_signals.py`:
   `python scripts/load_venue_signals.py data/venue_signals_<region>.json [more files] [--apply]`
   - Default is a DRY RUN: validate and report, write nothing. Writing needs
     the explicit `--apply` flag.
   - Validate every row of every file before any write. Any error rejects all
     files, exit non-zero, nothing written (same rule as `load_venues.py`).
   - Environment and client setup follow `load_venues.py`. Never print keys or
     URLs with credentials.
2. Input file shape:

   ```json
   {
     "geo_region": "zanzibar_tanzania",
     "licence_ref": "owner curation, first hand visit, 2026-12",
     "rows": [
       {"name": "<exact venue name in the catalog>", "rating": 4.5, "review_count": null}
     ]
   }
   ```

   - `geo_region` must be a code from `config.regions.get_all_region_codes()`.
   - `licence_ref` is required, non-blank, and may be overridden per row by a
     row-level `licence_ref`.
   - The file can NOT set `source`. The script always writes
     `first_party_curation`. A file containing a `source` key is rejected.
3. Row rules:
   - `name` is matched exactly (trimmed, case-insensitive) against
     `venues_rag` rows of that `geo_region`; it must match exactly one venue.
     No fuzzy match, no creating venues, no coordinates.
   - `rating` is a number from 0.0 to 5.0 with at most one decimal place, or
     null. `review_count` is an integer 0 or more, or null.
   - A row with both `rating` and `review_count` null is rejected (it says
     nothing). Null means not available (R6); the script never fills a default.
   - Duplicate venue within the files is rejected.
4. `--apply` upserts on `(venue_id, source)`, setting `rating`,
   `review_count`, `licence_ref` and `observed_at = now()`. Re-running the same
   file is idempotent.
5. Report: counts of rows validated, written and rejected, by region. Never
   print a rating for a venue the script could not match.
6. The repo ships NO real data file and no placeholder ratings. Tests build
   their own temp files. Real files are the owner's (R6: no invented data).

## 2. Build

- New `services/venue_signal_curation.py`: pure validation functions plus
  `upsert_curation_signals(client, rows)` over an injected client. This is the
  ONLY module under `services/` or `routers/` allowed to mention
  `venue_signal`. It never selects from `venue_signal`.
- New `scripts/load_venue_signals.py`: the CLI over that module.
- No route, no Ask change, no Flutter change, no migration, no change to
  `config/data_rights.py` (already classified in the SPEC-59 slice), flag
  `VENUE_SIGNALS_LIVE` stays False and is not read by the script (curation
  while the flag is off is the point).
- Update the SPEC-59 slice test VS4 narrowly: "no file under `services/` or
  `routers/` mentions `venue_signal` EXCEPT `services/venue_signal_curation.py`,
  and that module never reads the table (no `.select(` on it)". Report this
  edit; it is the only existing test edit allowed.

## 3. Tests (new `tests/test_venue_signal_loader.py`, fake client, no network)

- VL1: a valid file in dry run writes nothing and reports the row count.
- VL2: `--apply` writes `first_party_curation` rows with the licence ref and
  upserts on `(venue_id, source)`; running it twice leaves one row per venue.
- VL3: a file with a `source` key, or any row naming no venue, naming two
  venues, or naming a venue outside the file's region rejects the WHOLE run
  and writes nothing.
- VL4: rating 5.1, rating 4.55, review_count -1, a blank licence_ref, and a
  row with both values null are each rejected.
- VL5: unknown `geo_region` is rejected.
- VL6: output and exceptions never contain the service key or URL (set fake
  secrets in the environment and assert they never appear).
- VL7: the module does not select from `venue_signal` (no reader), and the
  flag is still False.

Preflight (report before coding): confirm the SPEC-59 table PR is on main,
name the VS4 test as it exists, and list any other test that mentions
`venue_signal`. If an existing expected value other than VS4's allowlist must
change, STOP and ask.

## 4. R17 sabotage (separate branches off your slice head)

- `-r17a`: make `--apply` the default (write without the flag). Predicted:
  VL1 only.
- `-r17b`: accept a `source` key from the file. Predicted: VL3 only.
- `-r17c`: skip the one-decimal check on rating. Predicted: VL4 only.
- `-r17d`: add a `.select(` on `venue_signal` in the module. Predicted: VL7
  and the narrowed VS4.

Avoid literal `true` or `false` operands in sabotage conditions. Report the
actual failing set as it is; do not change tests to match a prediction.

## 5. Stop rules

- Any route, any Ask or ranking code that reads `venue_signal`, any Flutter
  change: stop.
- Any fuzzy venue match, geocoding, or inventing a rating or coordinate: stop.
- Any `source` other than `first_party_curation` written by this script: stop.
- Any shipped sample ratings: stop.
- Applying anything to hosted Supabase yourself: stop (owner runs `--apply`).
- ASCII only in new files (R14); no test counts in docs (R16).

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight
list, test results and the four sabotage results. Do not merge. After merge
the owner applies migration 0028, then runs the script with `--apply` on their
own data file when they have one.
