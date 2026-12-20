# Hosted State and Local Credential Verification

This is the canonical ledger for the hosted Supabase schema and credential-backed
providers. Update this file after a hosted migration or provider smoke test.
Other living documents must link here instead of maintaining a second ledger.

Never record secret values, API responses containing keys, or `.env` contents.
The repository cannot inspect a laptop-local `.env`; it can only record a dated,
successful test of a named variable.

## Current verified state

Update 2026-12-17: hosted Cloud Run is `travel-buddy-00025-ntr` (100% traffic), deployed by the owner from `main` `552e767` with `gcloud run deploy travel-buddy --source . --region asia-south1 --platform managed --allow-unauthenticated --port 8080 --memory 512Mi --min-instances 0 --max-instances 3` and no env flags (same command as 2026-12-16). Checked by the owner: `GET /api/v1/health` 200 (`venues_loaded` 146). This revision carries the restore on a fresh install (PR #545, `d6ed6fa`), the trip Chat Ask distance anchor (PR #536, `fef5b44`) and the earlier Ask distance changes. No migration was applied; migration 0030 (`merge_identity`) is still not applied. Previous `travel-buddy-00024-kc2` (2026-12-16) is recorded below.

Superseded by the 2026-12-17 update above. Before that, on 2026-12-16, `main` carried the trip Chat Ask distance anchor (PR #536, `fef5b44`; server only, no migration). Deployed 2026-12-16 as `travel-buddy-00024-kc2` (see the update below). It carries the Ask "closest" routing fix and nearest/closest distance questions (PR #506, `b9a233c`). SPEC-24 slice 1 (PR #513) adds only a server test, no server code. SPEC-24 slice 3 (PR #525, `65d3232`) adds `services/identity_merge.py` with no route, and migration 0030 (`merge_identity`); do not apply 0030 to hosted until slice 4 gives it a caller.

Update 2026-12-16: hosted Cloud Run is `travel-buddy-00024-kc2` (100% traffic), deployed by the owner from `main` `7a0cb34` with `gcloud run deploy travel-buddy --source . --region asia-south1 --platform managed --allow-unauthenticated --port 8080 --memory 512Mi --min-instances 0 --max-instances 3` and no env flags. Checked by the owner: `GET /api/v1/health` 200 (`venues_loaded` 146). The phone's "I can measure distance from a stop or hotel..." answer (PR #506) shows the revision carries the Ask distance change. Migration 0030 (`merge_identity`) is still not applied. Owner to confirm the memory and instance flags match the previous revision; the previous deploy record did not list them. Previous `travel-buddy-00023-8b6` (2026-12-06, `14c9b9b`) is kept below for history.

Update 2026-12-06: hosted Cloud Run was `travel-buddy-00023-8b6` (100% traffic), deployed by the owner from `main` `14c9b9b` with `gcloud run deploy --source .` and no env flags. Checked by the planning agent: `GET /api/v1/health` 200 (`venues_loaded` 146); `GET /api/v1/consent` 401 (route exists, anonymous refused); `GET /api/v1/ask` 405 (POST route exists). Ask ranking and distance (#440, #451), consent routes (#472) and consent deletion execution (#487) are live. Earlier note (2026-12-05) kept below for history: hosted was `travel-buddy-00022-pxb`. Migrations 0028 and 0029 are applied (table above). Code on `main` that hosted does not yet carry: Ask "best restaurant" (#440) and distance from the itinerary stop (#451), consent ledger routes (#472), server execution of consent deletion requests (#487). The next owner deploy carries all of them; record the new revision here after it. The paragraphs below are older history and are kept as written.

Last verified: 2026-11-14. Hosted Gap 1 is live. Cloud Run
`travel-buddy-00015-x8d` (100% LATEST) serves untagged traffic from
`main` `206122a` with Tanzania packs loaded (`venues_loaded` 146).
JWKS URL, issuer, and audience env names are set. Owner laptop: health
healthy; Anonymous header 401; Bearer anonymous JWT 200. Owner device
APK SHA256
`c7f212497b75ab8b82fe29fb0ef434d994d7928ef517bd105aea3cddf84868ce`
(rebuilt 2026-11-14 from `206122a`; replaces the earlier bad
`TB_SUPABASE_URL=v` build). Prior G0 APK `76d7e9be...` remains the
SQLCipher leftover-open reference. Migration 0025 remains applied.
Migration 0026 (`spec43_g2_rls`) applied 2026-11-15 via Supabase MCP
`apply_migration` on project `travel-buddy` (history version
`20261114204050`). Personal tables: ENABLE + FORCE RLS; privileges
revoked from PUBLIC/anon/authenticated; GRANT ALL to service_role.
Catalog tables: RLS + SELECT for anon/authenticated. Verified:
force_rls true on all ten personal tables; only service_role remains
on those grants. Cloud Run health after apply: healthy, 146 venues.
`rolbypassrls` confirmed 2026-11-15 (postgres and service_role true).
SPEC-38 phone pass remains 2026-09-14 against `00004-62g`.

Gap 4 durable tombstone code is on main (`5c5c2b3`, #254). Migration 0027
is applied on hosted (history `20261115231819`). Cloud Run is still on an
older revision that does not write the durable tombstone; the next deploy
that includes `5c5c2b3` (or later) may turn that write on safely. Restore
drill caveat: the tombstone table lives in the same database a backup
restore rolls back; save tombstone ids before restore and re-apply them
afterwards, or the drill cannot re-erase.


### Hosted Supabase

| Migration | State | Evidence |
|---|---|---|
| 0001-0010 | Applied | Existing hosted baseline |
| 0011-0018 | Applied | Device day 2026-08-17; 0015 and 0017 CHECK constraints intentionally remain NOT VALID |
| 0019 | Applied | `signal_type.prompt_dismissed` present on 2026-09-06 |
| 0020 | Applied | `driver_card_shown` and `name_confirmed` present on 2026-09-06 |
| 0021 | Applied | `trip_node.node_kind` and `booking_added` present on 2026-09-06 |
| 0022 | Applied | `trip_node.names_local` present on 2026-09-06 |
| 0023 | Applied | Live `hybrid_venue_search` has seventh argument `filter_geo_region text` on 2026-09-06 |
| 0024 | Applied | `signal_type.session_start` present on 2026-09-06 |
| 0025 | Applied | Owner SQL Editor 2026-09-27: `trip_states.version`, `trip_command`, and `commit_trip_command` present; bounded-input call raised `22023` |
| 0026 | Applied | 2026-11-15 MCP apply_migration `spec43_g2_rls` (history `20261114204050`); FORCE RLS on personal tables; catalog SELECT-only; Cloud Run health OK |
| 0027 | Applied | 2026-11-15 MCP apply_migration `spec43_g4_tombstone` (history `20261115231819`); FORCE RLS true; grants only postgres + service_role; zero policies for anon/authenticated. |
| 0028 | Applied | 2026-12-02 owner SQL Editor (SPEC-59 `venue_signal`): table empty, RLS enabled and forced; feature switched off in code (`VENUE_SIGNALS_LIVE = False`). |
| 0029 | Applied | 2026-12-03 owner SQL Editor (SPEC-43 Gap 7 consent ledger): `consent_grant` and `consent_deletion_request` present and empty, RLS enabled and forced, service_role only. |

The project applies SQL manually and does not have a trustworthy migration
history table. "Applied" above means the expected live schema sentinel was
observed; it is not inferred from a filename.

### Laptop-local backend variables

| Variable | State | Evidence |
|---|---|---|
| `TB_GOOGLE_MAPS_API_KEY` | Present and provider-authorized | Distance Matrix returned status OK, a 2.5 km route, base duration, and traffic duration on 2026-09-06 |
| `TB_OPENWEATHER_API_KEY` | Present and provider-authorized | OpenWeather forecast returned code 200 and 40 forecast periods on 2026-09-06 |
| `TB_SUPABASE_URL` | Not established by these smoke tests | Required separately for live backend tests |
| `TB_SUPABASE_KEY` | Not established by these smoke tests | Backend service-role key; never pass to Flutter |
| `TB_LITELLM_API_KEY` | Not established by these smoke tests | Required by existing model and embedding paths |
| `TB_ALLOW_ANONYMOUS` | Not established by these smoke tests | Defaults false; SPEC-37 hosted field test deliberately sets true |
| `TB_SUPABASE_JWT_SECRET` | Not established by these smoke tests | Leave unset for the Anonymous field-test path; configured JWT takes precedence |

The provider test proves the variables were loaded into that PowerShell process.
It does not prove they are configured on a hosted backend deployment.

### Hosted application deployment

Cloud Run service `travel-buddy` in project `ultra-solution-499410-e9`,
region `asia-south1`. Owner deployed from Windows `main` at `1aa405c`
on 2026-10-31. Env updated with JWKS names first (`00013-zq6`), then
source (`00014-sbm`). No `--set-env-vars`. The `g0fix0924` tag
remains on `travel-buddy-00009-qek` at 0% for rollback.

| Field | Value |
|---|---|
| Revision | `travel-buddy-00022-pxb` (100% LATEST, deployed 2026-11-30 by owner Windows from `main` `9ae1be2` with `gcloud run deploy --source .` and no env flags; adds ferry booking type on the server (PR #433) on top of trip delete and move_next_day. Smoke: `GET /api/v1/health` 200; `DELETE /api/v1/trip/{id}`, `POST /api/v1/ask`, `POST /api/v1/trip/catalog_match` and `POST /api/v1/trip/event` without a token return 401. Previous `travel-buddy-00021-tqx` (deployed 2026-11-29 by owner Windows from `main` `77e45f4` with `gcloud run deploy --source .` and no env flags; adds `DELETE /api/v1/trip/{trip_id}` (PR #410) and the `move_next_day` reflow intent (PR #414). Smoke: `GET /api/v1/health` 200; `DELETE /api/v1/trip/{id}`, `POST /api/v1/ask`, `POST /api/v1/trip/catalog_match` and `POST /api/v1/trip/event` without a token return 401. Previous `travel-buddy-00020-b5k` (deployed 2026-11-29 by owner Windows from `main` `d721b85` with `gcloud run deploy --source .` and no env flags; env names listed by `describe` after deploy: `TB_DEBUG`, `TB_ALLOW_ANONYMOUS`, `TB_SUPABASE_URL`, `TB_SUPABASE_KEY`, `TB_GOOGLE_MAPS_API_KEY`, `TB_OPENWEATHER_API_KEY`, `TB_SUPABASE_JWKS_URL`, `TB_SUPABASE_JWT_ISS`, `TB_JWT_AUDIENCE`, `TB_REACHABILITY_PROVIDER`. Smoke: `GET /api/v1/health` 200; `POST /api/v1/ask` and `POST /api/v1/trip/catalog_match` return 401 with an empty body (routes present; `00019-nl7` returned 404 and 405 for the same calls). Previous `travel-buddy-00019-nl7` (deployed 2026-11-16 by owner Windows from `main` `bbf8872`; health `healthy`, `venues_loaded` 146; env names unchanged, including `TB_REACHABILITY_PROVIDER` and `TB_GOOGLE_MAPS_API_KEY`; contains the durable tombstone erase route from `5c5c2b3`. Previous `travel-buddy-00018-kjh` (`90b2fb5`, flag on); health `healthy`, `venues_loaded` 146). Flag `TB_REACHABILITY_PROVIDER=google_isochrones` set on the same service (revision `00018-kjh`, ready 02:47 IST). Previous `00017-k4k` (`90b2fb5`, flag off, same code). Earlier `00016-hbx` (`74fa028`, includes SPEC-41 bar afternoon-only `668bb6f`). Prior revision `00015-x8d` (`206122a`). Tag `g0fix0924` still names `00009-qek` at 0%. Env names unchanged (`TB_DEBUG`, `TB_ALLOW_ANONYMOUS`, `TB_SUPABASE_URL`, `TB_SUPABASE_KEY`, `TB_GOOGLE_MAPS_API_KEY`, `TB_OPENWEATHER_API_KEY`, `TB_SUPABASE_JWKS_URL`, `TB_SUPABASE_JWT_ISS`, `TB_JWT_AUDIENCE`). Phone bar-check done 2026-11-15. |
| URL | `https://travel-buddy-196190001420.asia-south1.run.app` |
| Health | HTTP 200 `GET /api/v1/health` (`status=healthy`) on 2026-10-31. Health does not encode git SHA. |
| Auth smoke | Anonymous header 401. Bearer anonymous JWT 200 on `/api/v1/user/status`. |
| Flags | Last recorded names: `TB_DEBUG`, `TB_ALLOW_ANONYMOUS`, `TB_SUPABASE_URL`, `TB_SUPABASE_KEY`, `TB_GOOGLE_MAPS_API_KEY`, `TB_OPENWEATHER_API_KEY`, `TB_SUPABASE_JWKS_URL`, `TB_SUPABASE_JWT_ISS`, `TB_JWT_AUDIENCE`. Values are not recorded. `TB_ALLOW_ANONYMOUS` remains a no-op for the UUID header. |

Pending, not done: deploy from `main` carrying the booking-return slice
(PR #288, `7f82f78`) with `--update-env-vars`. The flag
`TB_REACHABILITY_BOOKING_RETURN` stays off until the owner sets it. Steps
are in `PROJECT_STATUS.md`, "Owner return checklist", item 5. Until then
hosted runs `00019-nl7` without this code.

Google Maps keys (owner 2026-11-16): Isochrones API (Preview) is enabled
on the Cloud project. The owner keeps the Cloud key named
`New GMaps_API_Key` with Isochrones in its API restrictions; that key
ran the live trial. Hosted evidence (owner, 2026-11-16): on `00018-kjh`
with the flag on, Cloud Run logs show `reachability provider=google_isochrones
outcome=ok` for three What Now calls (02:51, 02:52 and 03:07 IST). So the
hosted `TB_GOOGLE_MAPS_API_KEY` is authorized for Isochrones. Logs show
the outcome only, not a Haversine comparison. Key values are never
recorded here.

Two What Now form sends at about 02:51 and 02:52 IST (owner 2026-11-16)
showed the generic client error even though Cloud Run returned HTTP 200.
Fixed on main by PR #260 (`2031480`): ChatScreen holds a listenManual on
the autoDispose itinerary controller while chat is open. CI proved the
guards fail without the fix (tests 4, 5, 7). Flutter-only; Cloud Run
revision unchanged (`00019-nl7`). Owner device check PASSED 2026-11-16 on
APK SHA256
`464f1479331f3a71f49da6783b57b7aaabb1f5be47c3776a0ae30ba1a6c9f388`
(release install on RZ8NA06XPCH). What Now returns options; Food intent
returns food/cafes only. Known UX (accepted, not a follow-up now): the
itinerary Ask bar opens chat with "What Now ?" and needs a second press
of the chat "What now?" chip before results appear. The Home trip-card
chat path and the What Now preference form both produce results.

SPEC-53 slice 1 on main (PR #266, `15ab8fe`). Owner device check PASSED
2026-11-16: chips send with the chip label as the user bubble; Something
to eat returns food/cafes; Indoors and Quick break return options when
the catalog has a fit; Low energy can honestly return retrieval_miss;
airplane mode shows "Not available offline" and queues nothing. Flutter
only; Cloud Run unchanged.

SPEC-56 slice 1 on main (PR #270, `c31fc22`). Owner device check PASSED
2026-11-16: online row `Saved on this device (just now)`; sheet shows
itinerary time and `Driver cards: 13 of 13 stops saved`; airplane mode
shows `Offline: showing saved trip (saved <age>)`; old dismissible
banner gone; offline Driver Card still opens. Sync Status may show
permanent outbox failures; that is analytics, not readiness, and is out
of this slice. Flutter only; Cloud Run unchanged.

Release posture: this is an owner-only field-test service, not a beta or public
launch. SPEC-43 records twelve security/privacy gaps that must close after the
Laos build and before another person receives an APK. The owner G0 APK now uses a Supabase anonymous JWT. Gap 11 body/depth
is on main (`2077d8d`); unlimited anon JWTs and spend
remainders stay. Production LLM processing of personal
trip data remains disabled until the redacting egress and
provider/region/retention controls pass.

Secret values are not recorded. Startup booleans (`llm_key_present`,
`supabase_configured`) live in Cloud Run logs, not in the public health
body. `/health` still reports process default `geo_fence=dubai_uae`; trip
`geo_region` is what scopes Laos Ask and itineraries.

The 2026-09-13 phone Ask screenshots show the deterministic Vientiane router
fallback. They prove region-safe fallback behavior, not a successful hosted
LLM call. LLM provider readiness remains unverified even if the startup
boolean was true. The grounded trip-scoped remainder in SPEC-25 requires both
provider reachability and retrieval-backed output; provider switching remains
later work.

SPEC-36 remains on main (PR #55). SPEC-38 phone pass is recorded in
`docs/AWAITING_VERIFICATION.md`. Laptop `.env` is still not the hosted
config.

### Laptop Android compile proof (2026-09-12)

Owner Windows, Flutter 3.44.8 stable, branch `feat/spec37-phone-field-test`
at `b248ce0` plus a locally generated `mobile/android/`:

- `flutter test` passed after deleting dummy `test/widget_test.dart`
- `flutter build apk --debug --dart-define=TB_API_BASE_URL=https://example.invalid`
  succeeded
- applicationId / namespace: `com.vneogi.travelbuddy`
- INTERNET present on the main manifest

This does not prove a hosted backend, a signed release APK, or phone
acceptance. Do not sideload that debug APK as the field artifact.

Security action: a Google Maps key was exposed outside `.env` during testing.
Rotate it in Google Cloud, retain API restrictions (not an Android application
restriction for Cloud Run server egress), replace the local value, and rerun
the safe smoke test below. Do not record the replacement key in this
repository.

## Check local variable presence without printing secrets

Run from the repository root in every new PowerShell:

```powershell
Get-Content .env | ForEach-Object {
    $line = $_.Trim()
    if ($line -eq '' -or $line.StartsWith('#')) { return }
    $eq = $line.IndexOf('=')
    if ($eq -lt 1) { return }
    Set-Item -Path "Env:$($line.Substring(0, $eq).Trim())" `
        -Value $line.Substring($eq + 1).Trim().Trim('"').Trim("'")
}

@(
    'TB_SUPABASE_URL',
    'TB_SUPABASE_KEY',
    'TB_LITELLM_API_KEY',
    'TB_ALLOW_ANONYMOUS',
    'TB_SUPABASE_JWT_SECRET',
    'TB_GOOGLE_MAPS_API_KEY',
    'TB_OPENWEATHER_API_KEY'
) | ForEach-Object {
    $value = (Get-Item "Env:$_" -ErrorAction SilentlyContinue).Value
    if ([string]::IsNullOrWhiteSpace($value)) { "MISSING $_" } else { "SET $_" }
}
```

Only `SET` or `MISSING` is printed. Never use `Get-ChildItem Env:` in a shared
transcript because it prints values.

## Provider smoke tests

PowerShell aliases `curl` to `Invoke-WebRequest`. Use `curl.exe`:

```powershell
$maps = curl.exe -s "https://maps.googleapis.com/maps/api/distancematrix/json?origins=19.885,102.135&destinations=19.892,102.142&mode=driving&departure_time=now&traffic_model=best_guess&units=metric&key=$env:TB_GOOGLE_MAPS_API_KEY" |
    ConvertFrom-Json
if ($maps.status -ne 'OK' -or $maps.rows[0].elements[0].status -ne 'OK') {
    throw "Google Maps smoke failed: $($maps.status)"
}
"Google Maps: OK; traffic seconds=$($maps.rows[0].elements[0].duration_in_traffic.value)"

$weather = curl.exe -s "https://api.openweathermap.org/data/2.5/forecast?lat=19.885&lon=102.135&appid=$env:TB_OPENWEATHER_API_KEY" |
    ConvertFrom-Json
if ([string]$weather.cod -ne '200') {
    throw "OpenWeather smoke failed: $($weather.cod)"
}
"OpenWeather: OK; forecast periods=$($weather.cnt)"
```

These commands print summaries rather than the full payload. The URL still
contains the key inside the local process, so do not enable verbose HTTP tracing.

## Recheck the hosted Supabase sentinels

Run in the Supabase SQL Editor:

```sql
WITH expected(migration, kind, object_name) AS (
  VALUES
    ('0011', 'column', 'venues_rag.embedding_model'),
    ('0012', 'table',  'venue_external_id'),
    ('0013', 'table',  'taxonomy_term'),
    ('0014', 'table',  'trip_node'),
    ('0014', 'table',  'trip_edge'),
    ('0018', 'column', 'user_tiers.identity_kind'),
    ('0019', 'signal', 'prompt_dismissed'),
    ('0020', 'signal', 'driver_card_shown'),
    ('0020', 'signal', 'name_confirmed'),
    ('0021', 'column', 'trip_node.node_kind'),
    ('0021', 'signal', 'booking_added'),
    ('0022', 'column', 'trip_node.names_local'),
    ('0024', 'signal', 'session_start'),
    ('0025', 'column', 'trip_states.version'),
    ('0025', 'table',  'trip_command')
),
objects AS (
  SELECT 'table' AS kind, c.relname AS object_name
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relkind = 'r'
  UNION ALL
  SELECT 'column', t.relname || '.' || a.attname
  FROM pg_attribute a
  JOIN pg_class t ON t.oid = a.attrelid
  JOIN pg_namespace n ON n.oid = t.relnamespace
  WHERE n.nspname = 'public' AND a.attnum > 0 AND NOT a.attisdropped
  UNION ALL
  SELECT 'signal', key FROM signal_type
)
SELECT e.migration, e.kind, e.object_name,
       (o.object_name IS NOT NULL) AS applied
FROM expected e
LEFT JOIN objects o USING (kind, object_name)
ORDER BY e.migration, e.object_name;

SELECT p.proname AS function_name,
       pg_get_function_identity_arguments(p.oid) AS args
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'public'
  AND p.proname IN ('hybrid_venue_search', 'commit_trip_command');
```

Every sentinel row must be true. Migration 0023 is present only when the
function arguments include `filter_geo_region text`. Migration 0025 is
present when `commit_trip_command` exists.