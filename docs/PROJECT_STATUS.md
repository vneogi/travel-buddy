# Travel Buddy -- Project Status

> Current state of the codebase. For which document owns which question,
> and how to resume after a pause, see docs/DOCUMENT_MAP.md.
> For commit history use `git log`.
> For the device-verification queue see docs/AWAITING_VERIFICATION.md.
> For engineering rules see docs/ENGINEERING_RULES.md.
> For how the people and agents around the code work, see docs/WAYS_OF_WORKING.md.
> Read that one before your first review or brief, not after.
> For which traveller and which cities, see docs/MARKET_STRATEGY.md.
> For the owner-to-store launch ledger, see docs/RELEASE_READINESS.md.
> For measured per-city data coverage, see docs/CORRIDOR_COVERAGE.md.
> For the schema and data-layer sequence, see docs/DATA_LAYER_ROADMAP.md.
> For hosted migrations and credential-backed provider status, see
> docs/HOSTED_STATE.md. That file is the only current ledger.
> For the phone-independent field-test delivery gate, see
> docs/specs/SPEC-37-phone-field-test-delivery.md.

## TL;DR

- Backend: FastAPI on Supabase (pgvector). db_provider resolves the backend at
  import time -- Supabase when creds are present, in-memory otherwise.
- Orchestrator: hand-rolled sequential pipeline in agents/state_machine.py
  (classify_intent -> check_cache -> venue_search -> apply_structural ->
  generate_response). NOT LangGraph -- langgraph is commented out in
  requirements.txt and the GraphState TypedDict is unused. SPEC-44 Phase D
  keeps that split: typed NLQ commands, HITL mutations, SPEC-29/35 alerts,
  and FastAPI provider ports rather than MCP or a multi-agent runtime.
- AI: LiteLLM paths exist (gpt-4o heavy, gpt-4o-mini light,
  text-embedding-3-small embeddings), but the 2026-09-13 hosted phone Ask
  evidence used the deterministic router fallback. Grounded deterministic
  trip Ask and its field-priority intents are on main. Live LLM-backed Ask is
  not verified or enabled for personal trip processing.
- Data as last loaded (hosted 2026-11-14): 146 venues including 38 Stone Town
  (`zanzibar_tanzania`) and 34 Nungwi (`nungwi_tanzania`), plus Dubai and the
  three Laos cities. Confirm with a count query against venues_rag rather than
  trusting these numbers.
- Signals: the registry in models/signal_types.py is the source of truth for
  which types exist. A drift guard test enforces it.
- Flutter: offline-first with a SQLite outbox, sync engine, and typed exception
  hierarchy. Signal emission is wired for most but not all registered types.
  Hearts persist across process death (verified Aug 30 on Windows).
  `session_start` emits from the app lifecycle (SPEC-30, `f8349a8`).
  Sync Status now awaits `syncOnce()` before reading counts.
- Migrations 0001 to 0027 are applied on the hosted database. Migrations
  0011-0018 were verified on device day 2026-08-17; 0019-0024 were verified
  from live schema sentinels on 2026-09-06; 0025 was verified in the SQL
  Editor on 2026-09-27; 0026 and 0027 were applied via MCP on 2026-11-15.
  Migration 0023 includes the live
  `filter_geo_region` RPC argument. 0015/0017 CHECKs remain NOT VALID until a
  deliberate VALIDATE after distinct-value review. See docs/HOSTED_STATE.md.
- Every file under data/ is ASCII-escaped, and a guard enforces it. Use
  scripts/format_venue_json.py to get a readable copy for curation and to
  re-escape on the way back in.
- Test health: run `pytest -q -ra`. Counts are deliberately not recorded here
  (R16). As of 2026-11-14 the default suite has no known failures (clock-hygiene
  PR #228), and the `postgres-proof` CI job is green (PR #227). The
  live-database tests in tests/test_supabase_integration.py skip when
  TB_SUPABASE_URL is unset; with credentials they ran green on device day
  2026-08-17. Any unexpected skip is a finding, not a pass (R8).

## Component Status

| Component | Status | Notes |
|-----------|--------|-------|
| Supabase persistence | LIVE | db_provider auto-resolves; falls back to in-memory |
| Migrations 0001-0010 | APPLIED | 0005 entity_ref generalization, 0007 RLS, 0008 hours JSONB, 0009 dish price, 0010 glossary |
| Migration 0011 | APPLIED (device day 2026-08-17) | Eight additive columns; OpenAPI gate cleared (no name_local dual column) |
| Migration 0012 venue_external_id | APPLIED (device day 2026-08-17) | Maps a venue to Wikidata, OSM, Google and Foursquare identifiers, unique on (source, external_id). Roadmap concern 2 |
| Migration 0013 taxonomy_term | APPLIED (device day 2026-08-17) | Versions the controlled vocabulary across ten taxonomies, seeded from the venue and dish data. Roadmap concern 6 |
| Migration 0014 itinerary normalisation | APPLIED (device day 2026-08-17) | Creates trip_node and trip_edge. node_id and edge_id are TEXT, which matches the 8-character hex IDs the application generates |
| Migration 0015 drift fixes | APPLIED (device day 2026-08-17) | price_band CHECK NOT VALID; names_local backfill; currency_code; embedding_model. VALIDATE deferred |
| Migration 0016 comment fixes | APPLIED (device day 2026-08-17) | Comments only; confirm pg_description ASCII in Step 7 |
| Migration 0017 venues_rag price_band | APPLIED (device day 2026-08-17) | NOT VALID CHECK; VALIDATE deferred until distinct-value read |
| Migration 0028 venue_signal (SPEC-59) | APPLIED 2026-12-02 | Empty table, switched off (VENUE_SIGNALS_LIVE = False); RLS enabled and forced; owner-gated |
| Migration 0029 consent ledger (SPEC-43 Gap 7) | APPLIED 2026-12-03 | consent_grant and consent_deletion_request empty; RLS enabled and forced; owner-gated |
| Migration 0018 anonymous identity | APPLIED (device day 2026-08-17) | identity_kind on user_tiers |
| Migrations 0019-0024 | APPLIED (verified 2026-09-06) | Signal rows for 0019/0020/0021/0024, trip_node columns for 0021/0022, and the 0023 seven-argument hybrid search RPC were observed live. Canonical evidence: docs/HOSTED_STATE.md |
| Migration 0025 | APPLIED (2026-09-27) | `trip_states.version`, `trip_command`, `commit_trip_command`. Bounded-input RPC raised `22023`. See docs/HOSTED_STATE.md |
| Venue loader | REPAIRED, CARRIES EVERY FIELD | Pure ASCII, vocabulary restored, geo_region inferred from the file wrapper. Payload built once in build_venue_record; insert and update derive from it so they cannot drift apart |
| Loader payload guard | DONE | A test asserts build_venue_record's key set equals VENUES_RAG_WRITE_COLUMNS, and build_dish_record does the same for venue_dish against VENUE_DISH_WRITE_COLUMNS. The earlier guards watched the declaration only, which is how four fields were dropped while the suite stayed green |
| External-id writer | DONE | upsert_venues writes venue_external_id for every venue carrying a verified name reference, and the test drives upsert_venues rather than the helper, which is the distinction that let the first attempt land as dead code |
| Localized names | PARTLY VERIFIED | Ten of 58 venues carry a name confirmed against Wikidata or OSM, with source and ref recorded. Three classes of wrong-script token are fixed. The remaining 48 stay source=generated |
| Curation round-trip | DONE | scripts/format_venue_json.py converts between the ASCII-escaped repo form and a readable UTF-8 copy under curation/, which is gitignored. Byte-identical round-trip is asserted |
| Signal capture (SPEC-01) | DONE | All registered types accepted, both backends |
| Offline queue (SPEC-02) | PARTIAL | SQLite signal outbox, sync engine and crash recovery are done. PR #23 (`dab16c0`) added resetAuthHalted() and HALTED (401). Hearts survive app kill (Aug 30 Windows). A separate typed mutation-command outbox is later: only after SPEC-44 Phase A and the matching online command, with explicit conflict reconciliation and no local reflow |
| Party context (SPEC-03) | DONE | Server-side stamping, both backends, migration 0003 applied |
| Observability (SPEC-05) | DONE | Ring buffer, request IDs, debug endpoint |
| Signal registry (SPEC-06) | DONE | models/signal_types.py plus drift test |
| Signal emission (SPEC-07) | IMPLEMENTED | SwapSheet wired: tap Swap opens real venue search, confirm sends the tapped stable venue ID plus reroute_accepted, dismiss sends reroute_rejected. Sep 5 Windows recheck verified the itinerary row changes to the chosen venue. Remaining: dish_loved, dish_ordered UI |
| Laos curation (SPEC-08) | DONE | 58 venues curated including Lao script. The wrong-script contamination is fixed: appended Chinese, Thai spelling of a Lao word, and a Thai-style consonant cluster |
| arrival_delta derivation | DONE | Server-derived from visited_confirmed vs scheduled_start |
| Docs hygiene guard | DONE | tests/test_docs_hygiene.py walks every markdown file outside build and vendor directories, and the SPEC-reference check also scans .py and .sql. Known non-ASCII files are allowlisted; the list may only shrink. The ASCII check itself still covers markdown only |
| Data format guard | DONE | Every data/ file is ASCII by byte count, venue and glossary files round-trip byte-identically, and Lao-script fields are checked for foreign script |
| Offline vault (SPEC-04) | CACHE FLOOR DONE; RESCUE REMOVED | PR #22 (`b7e10c3`) + PR #23 (`dab16c0`) shipped offline itinerary fallback and cached driver cards. Sep 5 owner decision retired the duplicate Hotel Rescue AppBar shortcut; driver-card action on hotel bookings remains. Offline maps are a post-Bangkok-factory measured prototype with an optional versioned artifact manifest, not a current vendor commitment |
| Anonymous identity (SPEC-09) | DONE (client + server); Gap 1 JWT on main | Device UUID remains a diagnostic id in secure storage. API credential is a Supabase anonymous JWT (`2460edf`, PR #78). Hosted Cloud Run still accepts the old Anonymous header until Gap 1 is deployed |
| Itinerary normalisation (SPEC-16) | IMPLEMENTED | Decompose and compose land in services/itinerary_normaliser.py, dual-write in both backends, round-trip equality asserted, wire format unchanged. node_id is stable across reschedules via state_json and now comes from models/ids.py. SPEC-30 (`f8349a8`) writes `trip_edge.observed_duration_minutes` from consecutive arrivals |
| Booking anchors (SPEC-10) | PARTIAL | Default hotel times, trip-first-day default date, and destination-local Edit wall time on main (PR #309, `831724f`); owner phone screenshots pass on the 831724f APK. Create/edit/delete on main (PR #20, PR #37). Provider-aware paste on main (`fc6926b`). Flight cutoff and hotel origin/return on main (`e7a0457`). Naive wall times are destination-local on main (`933c705`). Hotel stay display on main (`7b62818`). Named slots on create/corridor (`9173b23`). G0 field-fix on main (`2ab8d57`): slot-order packing, `GET /trip/{id}/swap_candidates/{node_id}`, one hotel card per night plus checkout copy. Create-then-book HITL reflow slice 1 is on main (PR #314, `5052d15`; brief
`GENIE_SPEC_10_BOOKING_HITL_REFLOW.md`, hotel-day rules in its Amendment 1). The stay-interval remainder is still open. Server-side document consent remains |
| Forced-choice preferences (SPEC-11) | SPECIFIED | Not implemented. Cold-start preference capture remains after field evidence; SPEC-40 interests are trip constraints, not a durable preference profile |
| Show driver cards (SPEC-12) | DONE (October slice) | Full-screen offline card from SQLite cache_place, FactView assert/ask/refuse tiers, geoRegion-threaded native script, driver_card_shown/name_confirmed signals. Laos card render passed Sep 5. Native `geo:` remains first choice; Windows falls back to an OpenStreetMap HTTPS hand-off, with visible coordinates last. No Fair Fare until sourced |
| Region and locale registry (SPEC-13) | SPECIFIED | Not implemented. Rising in priority: a city-onboarding pipeline needs it for bounding box, languages, currency and fare bands. Makes adding a city a row rather than a code change |
| Dietary model (SPEC-14) | IMPLEMENTED | Retirement landed. The app makes no dietary suitability claim. suitable_for is stripped from API responses, never presented or filtered on. Ingredient facts stay as facts with a food disclaimer at the point of the recommendation. halal-versus-pork risk closed |
| Trip checklist (SPEC-15) | SPECIFIED | Not implemented. Raw item text stays on the device; only a derived record syncs |
| Trust and verification (SPEC-17) | PARTIAL (disclosure slice) | GET /venues/search returns flat results; the Sep 5 repair derives sponsored_boost_applied from the RPC's positive score delta so Supabase cannot drop the disclosure with private bid fields. Windows evening 5 Sep: live Dubai search returned three boosted rows with both flags true. SwapSheet labels boosted results and explains ranking influence; positive UI observation still missing from that log. Full claims, registry, and staleness remain unimplemented |
| On-demand venue discovery (SPEC-18) | SPECIFIED | Not implemented. A traveller asks about where they are standing and the answer persists as a provisional venue, so the venue layer grows from real demand. Coordinate anchoring against OSM or Wikidata is mandatory before anything persists |
| Corpus mining (SPEC-19) | SPECIFIED | Not implemented. Extracts the operational knowledge no structured dataset carries, from openly licensed corpora only. This is the data source trip_edge never had. Google and TripAdvisor are excluded on licensing |
| City onboarding kit (SPEC-20) | SPECIFIED | Not implemented. Seeds a city's spine of 40 to 60 anchors, sourced identity first so provenance defaults to sourced rather than generated. SPEC-18 supplies the tail. validate_city refuses rather than warns |
| Client render contract (SPEC-22) | DONE (October slice) | PR #17 squash-merged as `1b9b1b3`. Envelope widget, five treatments, interruption budget, offline state, PromptDismissAdapter -> SignalService.emit(prompt_dismissed). Font cmap, ARB wiring, and screen migration deferred. Migration 0019 verified live 2026-09-06 |
| OSM upstream contribution (SPEC-21) | DECIDED IN PRINCIPLE | Not scheduled, and not on the October path. A decision record rather than a spec: confirmed commodity facts go back to OpenStreetMap under the traveller's own account, never behavioural derivations, never model output, never subjective fields. Depends on SPEC-17 for field_verified claims. It also flags that our ODbL exposure is on the consuming side and already live via SPEC-20 |
| Money as a dimension (SPEC-23) | SPECIFIED | Not implemented. The engineering contract under VISION section 20, and roadmap concern 7. A band and an amount are different things and both are needed; no amount is storable without its currency; a band is meaningless until anchored to a region, which is what makes price tolerance portable between cities; transport cost belongs on trip_edge; budget is revealed from rejections rather than asked for, with a volunteered hard cap honoured exactly; amounts are SPEC-17 claims on a weeks-scale horizon and degrade to a band when stale. Depends on SPEC-13, SPEC-16 and SPEC-17 |

| Identity lifecycle (SPEC-24) | PARTIAL (slices 1 to 3 and restore on main) | 2026-12-17 update: restore trips on a fresh install MERGED as PR #545 (`d6ed6fa`; brief #543, amendment #544; Flutter only, no server code, no migration). Tapping "Sign in with Google" on a phone known to have no trips (cached Home list present and empty, no featured trip, no `cache_trip` rows) now signs in as the Google account instead of linking; anything unknown takes the link path. `AccountSwitchController` acts only on a `signedIn` for a different user id inside the 10 minute link window, then halts sync, clears consent, deletes local rows, clears `ownedTripCatalog`, invalidates identity-scoped providers, resets the halt and restarts sync. A failed or cancelled restore shows "Sign-in did not finish. Nothing on this phone was changed." Tests RS1 to RS12. R17 #546-#550: each failed exactly the predicted tests (`-a` RS1, RS5, RS8; `-b` RS4; `-c` RS5; `-d` RS6; `-e` RS7), closed unmerged. CI found a Riverpod 2.6.1 quirk: `ref.invalidate` runs a debug-only assert that creates the provider, so one extra fetch happens in tests and debug builds, not in release; RS5 and RS9 were relaxed to match. Known edge cases, fix after the trip: sync is halted after the session change, so signals queued in that window may upload under the Google account; a mid-switch failure leaves sync halted with no message. `services/ask_anchor.py` is a Python port of `mobile/lib/features/ask/ask_anchor.dart`; change both together. 2026-12-06 update: slice 2 MERGED as PR #519 (`2ca5c6f`): "Sign in with Google" shown on Profile, links Google to the current anonymous user (same `user_id`), "Signed in with Google" after linking, and a notice only while a link is in progress when the Google account already belongs to another user. Slice 3 MERGED as PR #525 (`65d3232`): migration 0030 `merge_identity` (service role only; advisory locks; tier and quota take the maximum; moves the six direct user tables other than `user_tiers`; refuses already merged, same identity, missing target, tombstoned target; rolls back on conflict) and `services/identity_merge.py`; no route and no caller yet. Deviations from the slice 3 brief: no `identity_link` table (every new table must be classified for data rights, and both classes broke); each merge is an `event_log` row `identity_merged` with unique `merge_id` and `source_user_id`. The owner-run move script was dropped (owner abandoned the old Zanzibar trip). R17 #526-#531: each failed as predicted, two in real Postgres. CI's zero-skip check still covers only the SPEC-44 Postgres file. Next: slice 4, the phone merge for a second device. Earlier notes: Google first, Apple later (owner). Slice 1, Google sign-in plumbing with the entry point hidden, MERGED as PR #513 (`2195ed1`; separate `GoogleSignInAuth` interface; redirect `com.vneogi.travelbuddy://login-callback/` with a manifest intent filter; R17 drafts #514-#516: each failed exactly as predicted, closed unmerged). Owner amendment PR #512 (`0e31bc8`): link first (Supabase identity linking keeps the same `user_id`); merge only when the Google account already belongs to another user. Owner set up the Google OAuth client, the Supabase Google provider, the redirect URL and manual linking. Slice 2 (linking, button shown) brief is PR #517, not yet merged. Original row follows. Not implemented, and the design is deliberately settled ahead of the build. Sign-in itself is nearly free because Supabase Auth owns the provider flow and security.py already verifies the token; the work is what happens to the anonymous history. Owns credential aliases, the anonymous-to-account merge, multi-device, and sign-out. Merge direction is fixed one way, which extends the upgrade-on-sight rule already live on identity_kind. Union rather than dedupe; tier and quota both resolve to the maximum, since taking the minimum makes sign-in a way to refill the daily reroute allowance |
| Ask Anything surface (SPEC-25) | PARTIAL (grounded, broad, durable trip Ask on main) | 2026-12-06: "closest" no longer routes to opening hours, and "nearest"/"closest" with a place word are distance questions like "best" (PR #506, `b9a233c`; no anchor gives "I can measure distance from a stop or hotel on a trip with a map location. Open a trip, then ask again."; server code, so the phone sees it only after a hosted redeploy). Initial grounding (`30a4270`), field-priority intents, and identity-scoped device-local thread history are on main through Phase C (`7d825c0`, PR #72). History/New conversation and typed envelope round-trip are implemented; reopened proposals are display-only. Trip-optional Ask slice 1 backend (PR #333, `2da033c`, `POST /api/v1/ask`) and slice 2 Flutter entry (PR #338, `5b00b61`: Home Ask bar, `/ask` screen, region picker) on main; phone check needs a hosted deploy carrying #333. No-trip thread persistence, production LLM processing, budget enforcement, and catalog-backed place prompts remain |
| Home surface (SPEC-26) | IMPLEMENTED (snapshot) | GET /trips now returns featured_trip: active trip (or earliest upcoming) with actionable stop (no state_json, no full nodes). Dart HomeSnapshot parses and caches it. Home renders Now/Up next card above trip list. Offline cache renders same card with cache age. Full SPEC-22 migration remains |
| App lifecycle and data rights (SPEC-27) | SPECIFIED | Not implemented. Owns push transport for candidates produced by capabilities such as SPEC-35, with tokens that survive the SPEC-24 merge and delivery through the SPEC-22 interruption budget enforced server-side. Also owns deletion/export under DPDP and GDPR and a minimum supported client that blocks writes but never reads |
| Trip inspiration (SPEC-28) | DECIDED, NOT SCHEDULED | Opt-in, delayed, region-level public trip snapshots as inspiration. No live people/location, DMs or comments in v1. Requires identity, deletion/export and moderation gates |
| Context alerts (SPEC-29) | DONE (phase 1) | PR #25 squash-merged as `aedbc03`. 27 Sep phone card named OpenWeather with a current source age on hosted Cloud Run. Forecast-day drill-down and an attributed external forecast link are recorded remainders. Alerts never mutate or consume reroute quota |
| Retention instrumentation (SPEC-30) | DONE | PR #32 (`f8349a8`) added `session_start` and the `trip_edge` observed-duration writer. PR #34 (`83c825f`) added durable node outcomes, active/past confirmation UI, outcome-aware targeting, and explicit cancel confirmation. Flutter CI and owner Windows full suite green |
| Date-scoped itinerary (SPEC-31) | DONE | Grouping under date headers is on main (PR #36, Windows Sep 4 6A). Test 6C is canceled; the dedicated rescue shortcut and selection helpers are removed. Date grouping and the hotel booking's driver-card action remain |
| Real Laos trip creation (SPEC-32) | VERIFIED (one-city slice) | Sep 5 Windows run created a real catalog-backed Luang Prabang itinerary with no Dubai fallback. Multi-city Laos corridors remain outside this slice |
| Proactive itinerary notifications (SPEC-35) | PHASE A + A2 DONE | PR #50 (`ccfa41e`) added `GET /trip/{id}/notifications`, region-local catalog 09:00, and provider-backed departure candidates. PR #52 (`1379da8`) added the in-app Flutter banner, identity-scoped cache, local dismissal, and weather-card stacking gate. Meal previews remain suppressed until dish provenance exists. No background GPS, LLM, mutation or push |
| Laos corridor trip (SPEC-36) | IMPLEMENTED (PR #55, `1f2c43d`) | One northbound Laos corridor on main. Owner Windows Oct 2-8 create and later-city swap 2026-09-06. Heads-up spam is SPEC-29/35, not this slice |
| Phone-independent field-test delivery (SPEC-37) | DONE (PR #57, `f6f2f0c`) | 2026-09-13: Cloud Run revision `travel-buddy-00003-5bc` in `asia-south1` serving `https://travel-buddy-196190001420.asia-south1.run.app`. Signed release APK from `f6f2f0c` installed on the owner's Android phone. Owner reported online plus airplane-mode pass (ICT times, maps label, compact warnings, cached itinerary). Details in docs/AWAITING_VERIFICATION.md |
| Active trip mode (SPEC-38) | DONE (PR #59, `fefc4ec`) | 2026-09-14: Cloud Run `travel-buddy-00004-62g`. Signed APK installed. Owner reported Oct 2-9 corridor (32 stops), LP Oct 6-9, Up next entry, visible cancel, airplane driver card. Single-city start/end dates deferred. Details in docs/AWAITING_VERIFICATION.md |
| PDF itinerary intake (SPEC-39) | DEFERRED | No implementation brief. PDF/OCR, Day Sheet, and print-pack work remain outside the current sequence |
| Guided Create Trip foundation (SPEC-40) | DONE (PR #61, `ebdea52`) | Five-step destination/date-range/party/interests/review flow backed by deterministic multi-day catalog selection. Post-merge CI and owner Flutter tests passed. Hosted deploy and phone acceptance are not yet repeated for this SHA |
| Hours-aware scheduling and staged ranking (SPEC-41) | PHASE A COMPLETE (`d1fde14`, `7f25042`) | Create, corridor, and swap refuse known-closed or walking-unreachable target slots; day packing uses per-pair deterministic walking time and later opening windows; swap search/apply share reachability; locked non-hotel anchors remain reachable; cached `max_days` is guaranteed across weekdays and valid interest profiles |
| Flexible trip span and sparse day editing (SPEC-42) | PARTIAL (`adc99d2`, merged `17e58ac`; Ask-to-Add `0344b4b`; Move `e51513e`; empty-day Add `b6ddecf`; uncatalogued `05d917e`; off-span cards PR #309 `831724f`; unknown-time windows PR #326 `df5c10c`; cancel restores PR #343 `081626a`; booking refused in a window PR #349 `55c208d`) | Catalog-derived date caps removed; generation fills at most five starter days and empty dates render. Thin typed Ask-to-Add, Move, empty-day catalog Add, trip-private uncatalogued Add, unknown-time excursion windows, cancel-restores-skipped, and booking-refused-in-window are on main. Hosted/phone not done for the #343 and #349 SHAs. Uncatalogued nodes cannot enter the shared catalog without review |
| Security, privacy and data governance foundation (SPEC-43) | PARTIAL (Gaps 1, 6, 2, 9 ownership+schemas+GPS+derived metadata, 12 navigation privacy, 5 backup+SQLCipher+masked booking code (PR #357 `59bf840`), 7 fail-closed ingest, 8 identity cache+HMAC+canaries+context+purge, 10 ring+422, 11 body/depth+rate+spend on main; hosted G1 live) | Gap 1 JWT `2460edf` hosted on `00014-sbm`. Gap 6 `c65261c`. Gap 2 0026 `0b8125f` (not hosted). Gap 9 ingest ownership `163a14c` (PR #81). Gap 9 closed schemas `fb72545` (PR #98). Gap 9 ranking isolation `9b49fd0` (PR #101). Gap 9 trip-place `cafba3c` (PR #103). Gap 12 HTTPS `6f1dab8` (PR #82). Gap 12 cache keys `290f821` (PR #85). Gap 12 chat URLs `14ce56d` (PR #89). Gap 12 ATS `be89128` (PR #92). Gap 12 trip-route ownership `f486079` (PR #95). Gap 5 backup `1672759` (PR #105). Gap 5 SQLCipher `9cb2324` (PR #107). Gap 5 leftover-open `1de6ff2` (PR #110). Gap 7 fail-closed ingest `e3eaa81` (PR #112). Gap 8 identity cache `62927dd` (PR #114). Gap 10 ring redaction `fbe96f6` (PR #117). Gap 11 body/depth `2077d8d` (PR #119). Gap 9 GPS `08253cb` (PR #122). Gap 9 derived metadata `4265403` (PR #125). Gap 11 rate `c70296c` (PR #128). Gap 11 spend `e7c89b5` (PR #131). Owner G0 APK `76d7e9be...` on `1aa405c` after `pm clear`. Gap 10 422 stripping `04169f9` (PR #134). Gap 8 HMAC `5a9f684` (PR #137). Gap 8 canaries `895045a` (PR #140). Gap 8 trip/date/source-version `606626e` (PR #142). Gap 8 active purge `8fab43b` (PR #145). Remainders: Armor/Play Integrity; `derived_feature` table; Gap 8 SQL path. Hosted 0026 not applied |
| Backend integrity and future-readiness foundation (SPEC-44) | PHASE A ON MAIN (PR #67, `9a7b9d9`) | Atomic trip/party/graph writes, optimistic version, durable command_id replay, typed conflicts, and hosted 0025. A4/A5, Flutter command queue, and SPEC-43 remain out of this slice |
| On-trip visible surface (SPEC-45) | PHASE A + FIELD TRUST HYGIENE ON MAIN | Phase A chrome is on the field APK. Phase B field trust hygiene is on main through the post-field merge sequence: capped alerts, current-day/kind-specific outcomes, dead Review removal, and honest empty-swap refusal. Operational place detail is on main (PR #363, `5fcc518`). Transfer cards and Rescue remain later |
| What Now foreground context (SPEC-46) | PHASE A ON MAIN (PR #73, `d1df944`) | Deterministic no-GPS What Now inside trip-scoped Ask: temporary time/energy/walking/intent, trip-position or region-anchor, shared `fits_next_lock`, inspectable reasons, named unknowns, display-only details. Owner Windows analyze infos-only; What Now widgets and full Flutter suite green. Hosted deploy, APK, and phone use not done. Phase B GPS only after SPEC-43 |
| Data operations workbench (SPEC-47) | SPECIFIED; AFTER SPEC-43 + SPEC-17 | Protected internal observation review, conflicts, freshness, and versioned release manifests. Contribution prompts stay off until this exists. Operating model: `docs/DATA_FLYWHEEL_OPERATING_MODEL.md` |
| Glanceable timeline (SPEC-48) | SLICE 1 ON MAIN (PR #278, `91f8220`) | NOW / UP NEXT strip under the offline row; client-only and offline-safe; a hotel stay is never NOW. Device check pending (owner device pause). Connectors wait for a trusted per-leg duration source |
| Driver handoff and Tanzania language (SPEC-49) | PARTIAL | F2 `sw`-then-`en` priority (`982bb48`, PR #231). Show-to-driver mode on main (PR #276, `ff37439`); device check pending. Swahili landmark data waits for the owner on site |
| Inspectable swap comparison (SPEC-50) | SLICE 1 ON MAIN (PR #282, `7c1f62c`) | Client-only Now/Option/Area/Vibes/Checks panel; Next option never mutates; pinned outside the panel scroll. Device check pending (owner device pause) |
| Unified trip creation (SPEC-51) | PARKED (design answered 2026-11-16) | One Create a trip flow; corridor becomes a preset inside it. After the December trip |
| Existing-trip date markers (SPEC-52) | SLICE 1 ON MAIN (PR #285, `fdc3ffa`) | Accessible label on occupied days; boundary, overlap and cached-list tests. Device check pending. Activity span versus create-form dates remains an owner decision |
| Situation chips (SPEC-53) | SLICE 1 ON MAIN (PR #266, `15ab8fe`) | Four What Now presets in chat. Device check PASSED 2026-11-16 |
| Temporary party context (SPEC-54) | PARKED (design answered 2026-11-16) | Phone-only, cleared on sign-out, expires end of the destination-local day; slice 1 energy and indoors only |
| Transfer between destinations (SPEC-55) | PARKED (design answered 2026-11-16) | Departing trip owns the record; free text on an existing booking type, no migration |
| Offline readiness indicator (SPEC-56) | SLICE 1 ON MAIN (PR #270, `c31fc22`) | Honest "saved on this phone" row and sheet from real cache state. Device check PASSED 2026-11-16 |
| Arrival Armor (SPEC-57) | SLICE 1 + AMENDMENTS 1/2 ON MAIN (PR #292; ferry data #394; display #399 `da359fb`; empty `flat_fares` #398). Not phone-tested (next APK). No fare cards yet. | Booking-tap captain HUD; next-hotel Driver Card; official option shows without bands; sourced flat-fare cards when owner adds them (dated sources only; no formula; no fare-paid prompt before consent) |
| Paste-your-plan import (SPEC-58) | SLICES 1a AND 1b MERGED: backend PR #375 (`fbc4c0a`), SPEC-42 plain stops PR #382 (`bb8fafe`), Flutter paste-your-plan PR #388 (`2ee351d`, 2026-11-26). Not yet phone-tested (next APK). | Paste a chatbot, agent or blog plan; confirm each catalog match; unmatched stops become trip-private plain rows. Name-match endpoint, one batch import command, `start_empty` create flag. Owner decisions 2026-11-23/24. Plain stops with no coordinates: server to allow them on non-empty days with no travel check, labelled 'Not in our catalog, travel time not checked' (SPEC-42 amendment 2026-11-24; backend merged PR #382) |

Migration numbers are assigned when a spec is implemented, not when it is
written. SPEC-11, SPEC-13, SPEC-14 and SPEC-15 each claimed a number, and the
numbers were taken by other work while they sat unimplemented.

## What is Next (Priority Order)

### Update 2026-12-17 (read first)

- Owner deployed hosted `travel-buddy-00025-ntr` (100% traffic) from `main` `552e767` (`GET /api/v1/health` 200, `venues_loaded` 146; carries trip Chat Ask anchor PR #536, `fef5b44`; no migration applied, migration 0030 still unapplied).
- Owner built the field APK from `main` `552e767` (`app-release.apk`, 79.7 MB, SHA-256 `5653a9fc8bf500b4898bbfb2d621e15ca62f1f44ecc5f7abb21fe1dce2ca758c`; carries restore on a fresh install PR #545, `d6ed6fa`) and installed it on `49261FDKD001JM` (`adb install -r`: Success). Recorded in `docs/HOSTED_STATE.md`, `docs/ANDROID_BUILD.md`, and `docs/AWAITING_VERIFICATION.md`.
- Remaining for the owner before the freeze: phone checks on `49261FDKD001JM` (trip Chat "closest market" and "best museum", Home "Ask about a place" "nearest museum", `pm clear` fresh-install restore, and offline sanity).
- SPEC-24 slice 4 (merge two accounts) stays parked until after the trip. After the freeze: bug fixes only.

### Update 2026-12-16

- Owner deployed hosted `travel-buddy-00024-kc2` from `7a0cb34` (carries Ask "closest" and distance, PR #506) and installed field APK `f052f5f1...` on `49261FDKD001JM`. Recorded in `docs/HOSTED_STATE.md`, `docs/ANDROID_BUILD.md`, and the dated finding in `docs/AWAITING_VERIFICATION.md`.
- Passed on the phone: API Host correct; no Sign Out; "Sign in with Google" then "Signed in with Google"; "closest market" no longer routes to opening hours; "nearest beach" and "best beach" give the plain refusal.
- Gap found: in the trip Chat, "closest market" and "nearest museum" always answer "Open a trip, then ask again", even with a trip open, because the in-trip Chat path never sends an anchor (`near`). Only the Home "Ask about a place" screen builds one. Owner decision 2026-12-16: the server picks the starting point from the trip's own stops, with the same rule as "Ask about a place", and says plainly when no stop or hotel has a map location. Brief: `docs/briefs/GENIE_TRIP_CHAT_ASK_ANCHOR.md` (server only; needs a hosted redeploy, no APK). MERGED as PR #536 (`fef5b44`; brief #534; `services/ask_anchor.py`, tests TA1 to TA14). R17 #537-#541: each failed the predicted tests; #540 also failed TA7 (the midnight clock cases depend on the local day) and #539 also failed `android-compile` on a Maven download limit. Owner check after the hosted redeploy: in the trip Chat, "closest market" gives the km list when the trip has a started stop with a map location today or, before the trip, a hotel with a map location; otherwise the plain sentence "I can't find a stop or hotel with a map location to measure from right now." Ranking questions ("best museum") in the trip Chat are now sorted by distance when an anchor exists.
- Still open: the km list on "Ask about a place"; the same trips as before sign-in (no before list recorded); and a read-only check that the Zanzibar trip on Home is the new one.
- Migration 0030 is still not applied to hosted (slice 4 has no caller yet).
- Owner decision 2026-12-16 (final window before the Tanzania freeze, about 24 hours from 18:45 IST): build "restore trips on a fresh install" so a lost, reset or replacement phone can reach the account's trips (brief `docs/briefs/GENIE_SPEC24_RESTORE_FRESH_INSTALL.md`; Flutter only, no merge, no migration). SPEC-24 slice 4 (merging two accounts that both have trips) is parked until after the trip. After the freeze: bug fixes only. Order for the owner: hosted redeploy from `main` (carries #536), then the restore slice, then the final APK, then the pm clear restore check. 2026-12-17: the restore slice is MERGED (PR #545, `d6ed6fa`). Remaining for the owner: hosted redeploy from `main` (carries #536), final APK from `main` at or after `d6ed6fa`, the pm clear restore check, then the two pending trip Chat and Ask phone checks.

### Update 2026-12-06

- Merged today: PR #500 to #502 (hosted 00023-8b6, APK `14c9b9b`, phone checks A to F
  recorded), #503 and #506 (Ask "closest" fix and nearest/closest distance), #504 and #507
  (Sign Out hidden), #505, #511, #512 and #513 (SPEC-24 slice 1 and link-first amendment),
  #517 and #519 (SPEC-24 slice 2, linking with the button shown, `2ca5c6f`), #524 and #525
  (SPEC-24 slice 3 merge core, `65d3232`).
- Zanzibar trip: on the server as `trip_states` row `1ced4061...` (region
  `zanzibar_tanzania`, created 2026-11-28) under the pre-sign-out identity `cc03574e...`.
  Owner decision (later 2026-12-06): abandon it and create a new Zanzibar trip; no move
  script. Keep the row; do not delete it without the owner.
- Needs a hosted redeploy: PR #506 (Ask routing is server code). Needs an APK: PR #507
  (Sign Out hidden) and PR #519 (Google button and linking).
- Migration 0030 (`merge_identity`) is on `main` but must not be applied to hosted until
  slice 4 gives it a caller.
- Branch cleanup 2026-12-06: 28 merged or finished R17 branches deleted, then the slice 2
  and slice 3 work and sabotage branches (restore list kept by the planning agent).
  Standing owner rule: the planning agent deletes stray branches without asking; see
  `docs/WAYS_OF_WORKING.md`.

### Open items, 2026-11-15 to 2026-12-04 (single list)

Trip dates: Zanzibar (Stone Town) 26-28 Dec 2026, Nungwi 29 Dec 2026 to
2 Jan 2027. This window ends about three weeks before departure. This is
the only open-items list; other docs point here.

Owner return checklist (PENDING, in order). Written 2026-11-17 for the
owner's device and laptop pause (about four days from 16 Nov). Each step
names its owner. Nothing here is Genie work unless a step fails and a fix
brief is written. The Genie queue holds `docs/briefs/GENIE_SPEC45_PLACE_DETAIL.md`
(2026-11-23; SPEC-45 operational place details, Flutter only, fields already on
the node). MERGED as PR #363 (`5fcc518`, owner "merge", 2026-11-23): first
CI hung in `flutter test` (test 5, Driver card), and the fix (`7d7eb76`,
Driver card reads `tripId` from the router location) is what landed. R17
drafts #368-#370 closed; each failed exactly its expected tests. Phone
check for Driver card and Open in Maps is part of the next APK. Next spec
(owner, 2026-11-23): paste-your-plan import, SPEC-58, brief
`docs/briefs/GENIE_SPEC58A_IMPORT_BACKEND.md` (slice 1a MERGED as PR #375, `fbc4c0a`; Genie's first preflight stopped on the missing name lookup and the spec was revised 2026-11-24; slice 1b Flutter MERGED as PR #388, `2ee351d`; from the Nov
2026 competitive read in `docs/MARKET_STRATEGY.md`). Latest Genie
slices on
main: SPEC-43 client privacy remainders (PR #357, `59bf840`; booking reference
masked by default; optional signals not queued; no FLAG_SECURE, owner decision);
SPEC-42 booking refused inside an active excursion window (PR #349,
`55c208d`; backend plus the booking-sheet message fix); SPEC-42 cancel restores
skipped stops (PR #343, `081626a`); SPEC-25 trip-optional Ask slice 2 (PR #338,
`5b00b61`).

1. Laptop, owner (Windows, PowerShell 5.1): `git pull` `main` to at least
   `ca4fc9e`. Run `docs/briefs/LAPTOP_VERIFY.md` steps 0 to 8 as far as
   time allows, with its hard stops. Write a dated finding in
   `docs/AWAITING_VERIFICATION.md`. Recommended before the APK: `main` has
   moved past the 2026-11-15 field APK (`5a4be12`), including SPEC-48, 50,
   52, 57 and the booking-return slice (PR #288). Progress 2026-11-21:
   step 3 (backend pytest) is green on Windows after test fixes PR #301,
   #302 and #303; see the dated finding. Other steps not yet reported.
2. Field APK, owner (Windows): follow `docs/ANDROID_BUILD.md` sections 1
   to 5 from `main`. Built 2026-11-21 from `30f38a0` (SHA-256 `79ac36dc...`)
   and again from `831724f` (SHA-256 `f39afc43...`, PR #309), both installed
   on `RZ8NA06XPCH` (adb install -r: Success). The Cloud Run
   revision is still open in `ANDROID_BUILD.md`. Original instructions follow. Dart-defines are `TB_API_BASE_URL`,
   `TB_SUPABASE_URL` and `TB_SUPABASE_ANON_KEY`. Use the anon key only,
   never the service_role key. Reuse the keystore from the earlier field
   APKs so upgrades keep the same signing key. Do not create a new one. Record the commit
   SHA and APK SHA-256 in a new table in `ANDROID_BUILD.md`, in the same
   format as the 2026-11-15 entry (planning agent lands the docs PR).
3. Install, owner (phone): `adb install -r`, then disconnect USB. The
   phone already runs `5a4be12` (2026-11-15), which is newer than
   `1de6ff2`, so no `pm clear` is needed for an upgrade. Only if an older
   build was installed: `adb shell pm clear com.vneogi.travelbuddy` first.
   That also clears the local anonymous identity, so check that the Nungwi
   and Zanzibar trips still show, and recreate them if they do not.
   Profile > API Host must show the Cloud Run hostname.
4. Phone checks, owner, one APK (each result goes in
   `AWAITING_VERIFICATION.md`, dated, with commit and APK SHA):
   - SPEC-49 Show to driver: enter, exit back to the card, Open in Maps.
   - SPEC-48 NOW / UP NEXT strip on the itinerary. A hotel stay is never NOW.
   - SPEC-50 swap comparison: pick an unlocked stop, Swap, pick an option,
     Next option moves on, Confirm and Cancel behave as before, a locked
     booking has no Swap, largest font size still scrolls.
   - SPEC-52 date markers: TalkBack or VoiceOver reads "covered by another
     trip" on an occupied day; the markers still show in airplane mode.
   - SPEC-57 Arrival armor: on a Zanzibar trip with a flight booking,
     the flight's menu shows "Arrival armor"; the screen opens in airplane
     mode, shows "No verified fare or tip sheet for this hub yet.", and
     "Open driver card for hotel" opens the next hotel's card. A hotel
     booking has no Arrival armor item.
   - SPEC-25 trip-optional Ask (needs the hosted deploy in step 5, which
     carries PR #333): Home shows "Ask about a place" between the featured
     trip and Create Trip; it opens the Ask screen with the most recent
     trip's region picked. Ask about a named venue and get a sourced answer;
     ask "what's next" and get the Start a trip button; airplane mode shows
     "Not available offline" and sends nothing.
   - SPEC-42 cancel restores skipped stops (needs the hosted deploy in
     step 5, which carries PR #343): add a morning excursion that skips two
     stops, confirm, then cancel it; both stops return and the reply names
     them. With a locked booking later placed over one skipped stop, cancel
     restores the other and names the clash.
   - SPEC-42 booking inside an excursion (needs the hosted deploy in step 5,
     which carries PR #349): with a morning excursion on the day, add a tour
     booking inside its window; the sheet shows "Cancel the excursion first,
     then add the booking." and nothing is saved. Add a hotel in the same
     window: it is accepted. Edit only the notes of an existing booking: it
     saves.
   - SPEC-25 Ask ranking and distance: "best restaurant" PASSED on 2026-12-06 (APK `14c9b9b`,
     hosted 00023-8b6). Still to check: with a trip open, ask "best museum": the caption says
     closest to your stop or hotel, by straight-line distance, and each line ends with about
     N km. After the next hosted redeploy (carries PR #506): "closest market" gives a market
     list, not opening hours; "nearest museum" with a trip open gives the km list; "nearest
     museum" with no trip open gives "I can measure distance from a stop or hotel on a trip
     with a map location. Open a trip, then ask again." Ask for a beach: a plain refusal.
   - SPEC-43 consent gate (#480, no screen): hearts still show as loved, dish taps and reroutes
     still work, and none causes an error; nothing optional is queued, because no grant can be
     made yet. Sign Out is hidden from the next APK on (PR #507); do not sign out on a phone
     that holds real trips.
   - SPEC-24 (APK from `main` at or after `2ca5c6f`): Profile shows "Sign in with Google";
     after linking it shows "Signed in with Google" and Home shows the same trips as before.
   - SPEC-53 and SPEC-56 device checks were recorded as OK on 16 Nov.
     Re-check only if this APK changes those screens.
5. Isochrones booking return, owner (hosted; only when you choose):
   deploy from `main` with `--update-env-vars` (never `--set-env-vars`)
   and keep every env name. Check health, then record the new revision in
   `docs/HOSTED_STATE.md`. Hosted was `00019-nl7` on 2026-11-16 (from
   `bbf8872`), was `00022-pxb` from 2026-11-30, and is `00023-8b6` since 2026-12-06 from `14c9b9b` (`docs/HOSTED_STATE.md`), which carries Ask ranking and distance (#440, #451), the consent routes (#472) and consent deletion execution (#487). The next deploy carries the Ask "closest" fix (#506). The first deploy after 00019 carried PR #288, the SPEC-25
   `POST /api/v1/ask` route (PR #333), and the SPEC-42 cancel-restore path
   (PR #343). The flag still
   defaults to off in code. Then set `TB_REACHABILITY_BOOKING_RETURN=on`
   with `--update-env-vars`, run
   What Now on a Zanzibar trip with a locked non-hotel booking later the
   same day (within two hours), and look for
   `reachability provider=google_isochrones direction=to outcome=ok` in
   the Cloud Run logs. Set it back to `off` with `--update-env-vars` if
   anything looks wrong. The Isochrones provider slice 1 is already live
   (hosted since `00018-kjh`, carried into `00019-nl7`); this step only adds
   the booking return.
6. Owner decision, not Genie's: keep the trip summary on activity span
   (current F3 choice), or switch to create-form dates (needs
   `TripSummary` and server projection changes). Default is no change.
7. Owner on site, during the trip (extends trip-critical item 6):
   verify bar and key-venue hours, and Swahili names and landmarks.
   Also record sourced curb fares and 2-3 scam notes for Zanzibar
   Airport and the Stone Town ferry (date + source) so SPEC-57
   `arrival_hubs.json` can be filled without invented amounts.
8. Parked until after the trip (unchanged): SPEC-51, SPEC-54, SPEC-55,
   UX-57 and UX-58, SPEC-48 connectors, SPEC-49 landmarks.

Trip-critical (before 26 Dec):

1. DONE 2026-11-15: Cloud Run redeployed from `main` `74fa028` as
   `travel-buddy-00016-hbx` (100% LATEST, health healthy, 146 venues).
   Includes the SPEC-41 bar afternoon-only rule (`668bb6f`, PR #225).
   Recorded in `HOSTED_STATE.md`.
2. DONE 2026-11-15 (owner phone): Nungwi and Zanzibar trips recreated
   against `00016-hbx`. Day screens show no bar in Morning (Cholo's Beach
   by Bento on 31 Dec is Afternoon). Stone Town / Nungwi venues look
   correctly scoped.
3. DONE 2026-11-15: F2 Swahili driver-card client priority on main
   (`982bb48`, PR #231). Tanzania regions prefer `sw` then `en`. Owner
   Windows Flutter for the F2 suite was green (analyze infos only).
   Swahili landmark data pass remains owner on-site (item 6).
4. DONE 2026-11-15: F3 existing-trip date markers on main (`1cb9318`,
   PR #238). Create-trip and corridor pickers mark occupied days without
   blocking overlaps; Review shows a non-blocking note. Owner Windows
   Flutter for the F3 and related suites was green; R17 sabotage failed
   as expected. Activity-span remainder remains (TripSummary not widened).
5. DONE 2026-11-15: field APK from `main` `5a4be12` installed on
   `RZ8NA06XPCH` (SHA256 `aa0021c2...`; ledger in `ANDROID_BUILD.md`).
   F3 date markers confirmed on phone. Driver card still shows "Local
   name not available" until Swahili landmark data (item 6).
6. Owner on site: verify bar and key-venue opening hours, and Swahili
   names/landmarks (F2 data pass, SPEC-12 provenance). Can be done during
   the trip.

Owner-only:

- DONE 2026-11-15: `rolbypassrls` confirmed true for `postgres` and
  `service_role`. Hosted 0026 (`spec43_g2_rls`) applied the same day
  (MCP history `20261114204050`); FORCE RLS verified; Cloud Run health
  still healthy. Durable tombstone / erase-route hook can proceed.
- Non-owner testers (G1) are not in this window; SPEC-43 plus SPEC-24/27
  remain.

Client bug, closed (2026-11-16): What Now / Ask generic error when chat
was opened from Home. Fixed in PR #260 (`2031480`): ChatScreen holds a
listenManual on the itinerary controller. Device check PASSED 2026-11-16
(APK SHA256 `464f1479...c9f388`): options returned; Food intent filtered
to food/cafes. Accepted UX note: itinerary Ask bar still needs a second
"What now?" press inside chat; not a fix brief for now.

SPEC-53 slice 1 on main (PR #266, `15ab8fe`); owner device check PASSED
2026-11-16. SPEC-56 slice 1 on main (PR #270, `c31fc22`); owner device
check PASSED 2026-11-16 (saved row, offline row, 13/13 driver cards,
offline Driver Card). Next Genie brief: SPEC-49 Show-to-driver.

Frontend, after the trip core: F1 single create entry (needs SPEC-36 and
SPEC-26 amendment first); SPEC-07 dish UI; SPEC-22 font/ARB/screen
migration; SPEC-43 client remainders still open: consent screen only (Gap 7 UI; owner and
counsel to settle wording; the phone consent gate is on main, PR #480), iOS, ProGuard, Gap 4 Flutter leave.
Screenshot and task-switcher blocking (FLAG_SECURE) deferred by owner decision
2026-11-23. Booking-code masking and the optional-signal gate are on main (PR #357).

Backend, open but not trip-critical: Gap 4 durable tombstone on main (#254; 0027 applied on hosted 2026-11-15),
retention R1 on main (#295; R2 Supabase backend and any hosted run await owner decisions), zip/PDF; Gap 9 `derived_feature`; Gap 8 unused SQL cache path;
Gap 10 log-bucket retention; Gap 11 gateway and Play Integrity; SPEC-27
and SPEC-24 (G1 dependencies); SPEC-10
lodging pins (parked until real bookings); SPEC-25 trip-optional Ask follow-ups (no-trip
thread persistence, LLM, budget enforcement); SPEC-46 Phase B
(after SPEC-43); SPEC-45 place detail and transfer cards; optional bar
start-time floor.

DONE 2026-11-16: Isochrones trial on main (`dacfc77`, PR #243). Owner
live nine-call compare recorded in
`docs/briefs/ISOCHRONE_TRIAL_OWNER_RUN.md`. Material disagreement in
Stone Town and Nungwi; network reachability earns an implementation
slice (`docs/decisions/NETWORK_REACHABILITY.md`). Optional enrichment on
Haversine; offline/Preview fallback stays Haversine. Not trip-critical
for December. Owner keeps `New GMaps_API_Key` with Isochrones.
DONE (slice 1): provider, cache, spend circuit and What Now walking filter
on main (PR #248, `90b2fb5`). Hosted flag on from `00018-kjh`, carried into
`00019-nl7` (`docs/HOSTED_STATE.md`). DONE (slice 2): booking-return check for What Now on main (PR #288,
`7f82f78`); second flag `TB_REACHABILITY_BOOKING_RETURN` defaults to off.
Not yet on Cloud Run (`00019-nl7`); owner enables after deploy with
`--update-env-vars`.


Penciled UI/UX package (owner 2026-11-15; love the recommendations; not
trip-critical). Full draft:
`docs/briefs/UI_UX_IMPLEMENTATION_SPECS_2026-11-15.md`. Owning spec
files SPEC-48..SPEC-59 are in `docs/specs/` (SPEC-57 on 2026-11-17; SPEC-58 on 2026-11-23; SPEC-59 venue signals on 2026-11-30).

Owner device window closes 2026-11-16 night for about four days.
Resequence (2026-11-16): land Genie work behind CI now; batch phone
checks when the owner returns. SPEC-53 and SPEC-56 device checks both
PASSED 2026-11-16.

SPEC-49 Show-to-driver on main (PR #276, `ff37439`); SPEC-48 NOW/UP NEXT
strip on main (PR #278, `91f8220`); SPEC-50 swap comparison on main
(PR #282, `7c1f62c`); phone checks wait for owner return.

SPEC-50 slice 1 on main (PR #282, `7c1f62c`); phone check waits for
owner return.

SPEC-52 slice 1 on main (PR #285, `fdc3ffa`); phone check waits for
owner return.

Isochrones slice 2 on main (PR #288, `7f82f78`); flag off until owner
deploy + `--update-env-vars`.

SPEC-57 Arrival Armor slice 1 on main (PR #292, `b8a6ac3`); phone check
waits for owner return. Fare and scam content waits for owner on-site data.

Booking defaults and off-span cards on main (PR #309, `831724f`; brief
`docs/briefs/GENIE_BOOKING_DEFAULT_TIMES_AND_OFFSPAN_CARDS.md`): hotel
12:00 check-in and 11:00 check-out with no clock picker; bookings outside
the trip span render as cards; new bookings open on the trip's first day;
the Edit sheet shows destination-local time. Owner phone screenshots on the
831724f APK are recorded in `AWAITING_VERIFICATION.md` (Nov 21, booking
fixes). SPEC-25 trip-optional Ask is on main in two slices: slice 1 backend
`POST /api/v1/ask` (PR #333, `2da033c`) and slice 2 Flutter entry (PR #338,
`5b00b61`, brief `GENIE_SPEC_25_TRIP_OPTIONAL_ASK_FLUTTER.md`). Owner decisions
2026-11-22: an Ask bar on Home opens a no-trip `/ask` screen; its region picker
defaults to the region of the most recently updated trip (no trips: no default,
pick first); "Start a trip" on a trip-only question opens `/trip/create`;
messages live in screen state only. One existing test (`spec26_home_snapshot_test`)
needed a taller test surface because the new card pushed the offline note off
the 800x600 surface. The SPEC-57 Arrival Armor brief was re-sent to Genie on
2026-11-22 by mistake (slice 1 is already on main, PR #292); Genie stopped, and
the brief is withdrawn. SPEC-42 cancel restores skipped stops is on main
(PR #343, `081626a`, brief `GENIE_SPEC_42_CANCEL_RESTORES_SKIPPED.md`):
cancelling an excursion restores the stops it skipped (tagged at confirm);
a stop that now clashes stays skipped and is named; reply uses singular and
plural wording. Excursions added before #343 are not restored. Phone check
needs a hosted deploy carrying #343. SPEC-42 booking refused inside an active
excursion window is on main (PR #349, `55c208d`; owner decision 2026-11-23: refuse,
hotels exempt; the booking sheet shows the server message). Phone check needs a hosted deploy carrying #349. SPEC-42 unknown-time
excursions slice 1 is on main (PR #326, `df5c10c`; brief
`GENIE_SPEC_42_UNKNOWN_TIME_EXCURSIONS.md` Amendment 1).
SPEC-10 hotel coordinates slice 2 is on main (PR #320,
`ff8334c`, brief `GENIE_SPEC_10_HOTEL_CATALOG_MATCH.md` Amendment 1): a title-only
hotel edit keeps traveller-supplied coordinates. The catalog has no lodging
rows, so December hotel coordinates wait on owner data (names and pins). SPEC-10 slice 1 (HITL reflow) is on main (PR #314, `5052d15`).
Parked 2026-11-22 (owner): the lodging-pin data slice (one exact-name pin per
real hotel, offline, no vendor) waits until the final December bookings exist;
the drafted brief was never started and no branch exists. The trip wipe is also
parked: current trips are test data, and the owner will ask for a clean slate
(hosted trips plus the phone cache) in a few weeks. Address or hotel
autocomplete from a places API is a later, explicit-lookup idea only (see
`UX_BACKLOG.md`); no geocoding on save.
SPEC-43 Gap 4 retention R1 is on main (PR #295, `c566e09`): planner,
dry-run-first bounded executor, in-memory backend. R2 is on main (PR #299,
`9fe69ac`): Supabase retention backend over an injected client, parity with
the in-memory backend; not wired to any route, scheduler, CLI, or flag; no
migration or index. Owner approved the windows on 2026-11-19 (365-day
signals, 24-hour cache). The hosted-run question is deferred: it must be
decided before production, mass user exposure, or a Play/App Store listing
(SPEC-43 launch gate). Dry-run report on main (PR #494 `37cd442`, 2026-12-05): `scripts/retention_report.py`,
owner-run, counts what the windows would delete and has no delete path. Next retention
step (owner-gated): any delete or scheduled entry point, and indexes for a hosted run.

Test fixes from the owner Windows run are on main: loopback-only socket
guard (PR #301, `a569470`), PyJWT floor 2.15.1 for the JWKS unknown-kid
cooldown (PR #302, `0e0c1c4`), and route fixtures that skip the app
lifespan so venues are not re-seeded per test (PR #303, `332e3db`).

Parked items stay parked until after the trip or an owner decision.

Park until after the trip or until design answers exist:

- SPEC-51 unified create (design answered 2026-11-16; low trip relevance).
- SPEC-54 temporary party/energy (design answered 2026-11-16; after the trip).
- SPEC-55 inter-city transfer (design answered 2026-11-16; build after the trip).
- UX-57 / UX-58 (need owning specs first).
- SPEC-48 connectors (no trusted per-leg duration source yet).
- SPEC-49 landmarks (needs on-site owner data).

Device-check batch when the phone returns (one APK from then-current
main): SPEC-49, 48, 50, 52; Isochrones slice 1 already on; slice 2 flag-on smoke only after deploy + TB_REACHABILITY_BOOKING_RETURN=on.

Earlier draft order from the package (superseded by the queue above for
the pause):

1. SPEC-48 glanceable timeline + connectors (connectors wait).
2. SPEC-53 situation chips -- DONE slice 1 (PR #266, device check 2026-11-16).
3. SPEC-50 inspectable swap comparison (client-first).
4. SPEC-51 unified create entry (owns F1; needs SPEC-36/26 amendment).
5. SPEC-49 remainder: "Show to driver" + on-site Swahili landmarks
   (client `sw`/`en` priority already on main).
6. SPEC-52 remainder: activity-span vs create-form dates on TripSummary
   (markers already on main as F3).
7. SPEC-54 temporary party/energy (client-local first; SPEC-43 before
   any server persistence).
8. SPEC-55 inter-city transfer card (booking-confirmed only; no invented
   trains).
9. SPEC-56 offline readiness indicator (report real cache state; no
   "100% offline pack" claim).

Genie briefs cite the owning spec file and its first slice. Guiding constraints in the draft match the product
thesis (server-authoritative mutations, sourced claims, SPEC-43 gates).

Hosted/ops: Cloud Run behind `main` (bar rule; Gap 4 slices 15-19, not
trip-relevant). 0026 applied 2026-11-15. CI Postgres image is third-party
`valazj/postgis_pgvector:0.1.1`; an in-repo image would remove that
dependency later.

### Post-field reset (evidence recorded Oct 11)

Interim R5 relocate of VALID_DISH_CONTAINS landed in PR #15 (d061222). Device
day is closed and the Windows laptop ran the product matrix on Aug 27-28.
All repository migrations through 0025 are verified on hosted Supabase; do not
reopen or reapply them without a new migration. Remaining device work must be
named explicitly: Profile/Skip exact errors and any unrecorded Anonymous E2E.
Durable hearts passed on Windows Aug 30. Google Maps Distance Matrix and
OpenWeather credentials returned successful real responses on Windows Sep 6;
see docs/HOSTED_STATE.md for the credential-safe checks.

The owner field trip is complete. It proved offline itinerary utility and
exposed that live orchestration is not yet built: alert flood, stale prompts,
generic outcome copy, sparse swaps, rigid scheduling, missing Add/Move, and
ungrounded practical help. The 65-turn Laos and 73-turn China Gemini threads
make one durable, broad, trip-scoped Ask surface the primary P1. What Now and
Rescue are structured Ask modes; accepted advice may become only a typed,
confirmed Add or Move.

Current order:

1. P0 trust hygiene and the grounded, broad, durable SPEC-25 trip Ask are on
   main.
2. Deterministic SPEC-46 What Now Phase A is on main (PR #73, `d1df944`).
   Owner Windows Flutter gates green; hosted/phone not repeated for this SHA.
3. Thin typed Ask-to-Add (PR #74, `0344b4b`), thin typed Move
   (PR #75, `e51513e`), empty-day catalog Add (PR #76, `b6ddecf`), and
   trip-private uncatalogued Add (PR #77, `05d917e`) are on main.
   SPEC-43 Gaps 1, 6, 2, 9 ownership+schemas, 12 HTTPS, cache keys,
   chat URLs, ATS, and trip-route ownership are on main (`fb72545`,
   PR #98). Ranking isolation `9b49fd0` (PR #101). Gap 5 backup
   `1672759` (PR #105). Gap 5 SQLCipher `9cb2324` (PR #107).
   Hosted Gap 1 and owner G0 APK are live (`00014-sbm`,
   `1aa405c`). Leftover-open wipe `1de6ff2` (PR #110). Gap 7
   fail-closed ingest `e3eaa81` (PR #112). Gap 8 identity
   cache `62927dd` (PR #114). Gap 10 ring redaction `fbe96f6`
   (PR #117). Gap 11 body/depth `2077d8d` (PR #119).
   Gap 9 GPS `08253cb` (PR #122). Gap 9 derived metadata
   `4265403` (PR #125). Gap 11 rate `c70296c` (PR #128).
   Gap 11 spend `e7c89b5` (PR #131).
   Gap 10 422 stripping `04169f9` (PR #134).
   Gap 8 HMAC `5a9f684` (PR #137). Gap 8 canaries
   `895045a` (PR #140). Gap 8 trip/date/source-version
   `606626e` (PR #142). Gap 8 active purge `8fab43b`
   (PR #145). Gap 10 IAM part A `56ebc00` (PR #148).
   Gap 10 IAM part B `17fb0e4` (PR #150). Gap 10 error-ring
   TTL `12588c2` (PR #153). Gap 3 itinerary DTO `dd0e6d3`
   (PR #156). Gap 3 outbound redact `d35895a` (PR #159).
   Gap 3 cache-embed `b59c50d` (PR #162). Gap 3 fallback pin
   `8d8b28b` (PR #165). Gap 4 inventory `cd28bf3` (PR #170). Gap 4 erase plan
   `f387c55` (PR #172). Gap 4 erase execute `4d85cd7`
   (PR #174). Gap 4 in-memory wipe `7ceab2e` (PR #176).
   Gap 4 Supabase erase backend `54c3c8d` (PR #178).
   Gap 4 erase route `2764280` (PR #180).
   Gap 4 Auth identity delete `ea5c0b3` (PR #182).
   Gap 4 erase token denylist `4f22d1d` (PR #184).
   Gap 4 in-process cache purge `004ed6a` (PR #186).
   Gap 4 export plan `2fa9074` (PR #188).
   Gap 4 export execute `fde1ae6` (PR #190); in-memory export backend `0026c76` (PR #192); Supabase export backend `f7802ad` (PR #196); HTTP export route `16945be` (PR #199).
   Zanzibar owner packs: Stone Town `c147290` (PR #203), Nungwi `f39e41f` (PR #206).
   Owner hosted load (38 Stone Town + 34 Nungwi venues), Cloud Run `00015-x8d`,
   and APK rebuild from `206122a` done 2026-11-14 (SHA256 `c7f212497b75ab8b82fe29fb0ef434d994d7928ef517bd105aea3cddf84868ce`); device checks passed.
   Three owner UX findings (single create entry, Swahili driver card, trip
   markers in the date picker) are recorded in `UX_BACKLOG.md`.
   Gap 4 rate-limit route tests `108c815` (PR #211).
   Gap 4 GET export rate-limit `039ea70` (PR #214).
   Gap 4 in-memory tombstone `ff954bf` (PR #217).
   Gap 4 nested export document `9956111` (PR #220).
   Gap 4 export route document `290a7ca` (PR #222).
   SPEC-41 bar afternoon-only `668bb6f` (PR #225).
   Test clock hygiene `1ee63e2` (PR #228).
   CI postgres-proof image `d0abb2f` (PR #227).
   Full pytest green; no known failures. `postgres-proof` green.
   No Genie brief queued. Frontend F1-F4 deferred. Next Gap 4
   remainders: durable tombstone / erase-route hook (blocked on 0026
   + `rolbypassrls`), retention, zip/PDF download.
   Unknown-time
   excursions stay later.
4. Patch the Laos must-do/decision-cell data gaps. Target 3-5 feasible options
   in common cells, not an arbitrary 100 venues per city.
5. SPEC-43 before any non-owner APK; then a narrow external corridor pilot with
   minimum SPEC-17/47 controls. Learned influence remains zero.
   Owner G0 checkpoint APK is on the phone (`1aa405c` /
   `76d7e9be...` vs `00014-sbm`) after `pm clear`. Rebuild from
   `1de6ff2` to overlay leftover plaintext without `pm clear`.
   Gap 9 GPS `08253cb` (PR #122). Gap 9 derived metadata
   `4265403` (PR #125). Gap 11 rate `c70296c` (PR #128).
   Gap 11 spend `e7c89b5` (PR #131).
   Gap 10 422 stripping `04169f9` (PR #134).
   Gap 8 HMAC `5a9f684` (PR #137). Gap 8 canaries
   `895045a` (PR #140). Gap 8 trip/date/source-version
   `606626e` (PR #142). Gap 8 active purge `8fab43b`
   (PR #145). Gap 10 IAM part A `56ebc00` (PR #148).
   Gap 10 IAM part B `17fb0e4` (PR #150). Gap 10 error-ring
   TTL `12588c2` (PR #153). Gap 3 itinerary DTO `dd0e6d3`
   (PR #156). Gap 3 outbound redact `d35895a` (PR #159).
   Gap 3 cache-embed `b59c50d` (PR #162). Gap 3 fallback pin
   `8d8b28b` (PR #165). Gap 4 inventory `cd28bf3` (PR #170). Gap 4 erase plan
   `f387c55` (PR #172). Gap 4 erase execute `4d85cd7`
   (PR #174). Gap 4 in-memory wipe `7ceab2e` (PR #176).
   Gap 4 Supabase erase backend `54c3c8d` (PR #178).
   Gap 4 erase route `2764280` (PR #180).
   Gap 4 Auth identity delete `ea5c0b3` (PR #182).
   Gap 4 erase token denylist `4f22d1d` (PR #184).
   Gap 4 in-process cache purge `004ed6a` (PR #186).
   Gap 4 export plan `2fa9074` (PR #188).
   Gap 4 export execute `fde1ae6` (PR #190); in-memory export backend `0026c76` (PR #192); Supabase export backend `f7802ad` (PR #196); HTTP export route `16945be` (PR #199).
   Zanzibar owner packs: Stone Town `c147290` (PR #203), Nungwi `f39e41f` (PR #206).
   Owner hosted load (38 Stone Town + 34 Nungwi venues), Cloud Run `00015-x8d`,
   and APK rebuild from `206122a` done 2026-11-14 (SHA256 `c7f212497b75ab8b82fe29fb0ef434d994d7928ef517bd105aea3cddf84868ce`); device checks passed.
   Three owner UX findings (single create entry, Swahili driver card, trip
   markers in the date picker) are recorded in `UX_BACKLOG.md`.
   Gap 4 rate-limit route tests `108c815` (PR #211).
   Gap 4 GET export rate-limit `039ea70` (PR #214).
   Gap 4 in-memory tombstone `ff954bf` (PR #217).
   Gap 4 nested export document `9956111` (PR #220).
   Gap 4 export route document `290a7ca` (PR #222).
   SPEC-41 bar afternoon-only `668bb6f` (PR #225).
   Test clock hygiene `1ee63e2` (PR #228).
   CI postgres-proof image `d0abb2f` (PR #227).
   Full pytest green; no known failures. `postgres-proof` green.
   No Genie brief queued. Frontend F1-F4 deferred. Next Gap 4
   remainders: durable tombstone / erase-route hook (blocked on 0026
   + `rolbypassrls`), retention, zip/PDF download.

Defer Travelogue/Passport, maps/offline tiles, social, gamification, PDF,
cross-trip memory, OTA promotion, and another city until this loop works.

1. Device day -- **CLOSED** 2026-08-17. Brief: docs/briefs/DEVICE_DAY.md.
   Dubai raw dump 6bfa1c6; migrations 0011-0018 applied; Laos reloaded;
   live pytest ran green with TB_SUPABASE_URL (five Supabase integration
   tests included); dubai_dishes=0. Loader-valid
   data/dubai_uae.json remains a follow-up (not Oct-spine blocking).
2. SPEC-09 client half -- **DONE** PR #16 (`7173a3f`). Record any remaining
   `TB_ALLOW_ANONYMOUS=true` E2E gap explicitly; laptop access is no longer the
   blocker.
3. SPEC-22 client render contract -- **DONE** PR #17 (`1b9b1b3`). October
   slice only; SPEC-17 backend still stubbed. Migration 0019 was verified live
   2026-09-06; Flutter verification is tracked by current CI and the Windows
   runbook.
4. Itinerary signal, auth-gate, and Flutter CI -- **DONE** PR #18
   (`ce8fedb`). Flutter job green; owner laptop `flutter analyze
   --no-fatal-infos` (infos only) and `flutter test` green on `d7eb853`.
   Planning-agent handoff: docs/HANDOFF_PLANNING_AGENT.md.
5. SPEC-12 driver card UI with one-tap confirm -- **DONE** PR #19
   (`a2da64a`). Full-screen offline card on FactView / ConfirmAffordance /
   cache_place, driver_card_shown & name_confirmed signals (migration 0020
   verified live 2026-09-06).
6. SPEC-10 booking anchors -- **DONE** PR #20 (`f6328e9`). Immovable
   locked nodes on timeline, scheduler hard conflict rules, on-device text
   extractor, AddBookingSheet, and booking_added signal in migration 0021
   (verified live 2026-09-06).
7. SPEC-04 October cache floor -- **DONE** PR #22 (`b7e10c3`). Offline
   itinerary reads from SQLite cache_trip and pre-cached place data remain.
   The same PR shipped a rescue shortcut that the owner retired Sep 5; its
   code removal is complete.
   Post-spine hardening merged in PR #23 (`dab16c0`): geoRegion threading
   to driver card (native script resolves; no fare is claimed), authHalted reset
   and UI status card, and robust hotel matching.
   **All 7 items on the October field-test spine are complete & hardened!**

### Pre-field-test instrumentation gate (added Aug 2026)

The seven-item spine proves the *engine* works on the trip. SPEC-30 is complete:
PR #32 records `session_start` and observed edge duration; PR #34 adds durable
node outcomes and explicit cancel-target confirmation. That is instrumentation,
not a validated retention curve: one field-test trip still cannot prove
Seed-shaped cohorts.

- **Sponsored-placement disclosure (SPEC-17 decision 15).** SwapSheet now
  labels boosted search results. Full SPEC-17 (claims, registry, staleness)
  and affiliate revenue remain gated.

### Immediate pre-trip sequence

1. SPEC-36 Laos corridor trip -- **DONE** PR #55 (`1f2c43d` from `f44cdc6`).
2. SPEC-37 phone-independent field-test delivery -- **DONE** PR #57
   (`f6f2f0c`). Cloud Run `travel-buddy-00003-5bc` plus signed APK; owner
   phone pass 2026-09-13. Briefs:
   docs/briefs/GENIE_SPEC_37_PHONE_FIELD_TEST.md.
3. SPEC-38 Active Trip Mode -- **DONE** PR #59 (`fefc4ec`). Cloud Run
   `travel-buddy-00004-62g` plus signed APK; owner phone pass 2026-09-14.
4. SPEC-40 Guided Create Trip foundation -- **DONE** PR #61 (`ebdea52`).
   Party, interests, and single-city start/end feed deterministic catalog
   creation. Post-merge CI and owner Windows Flutter gates passed.
5. SPEC-41 hours-aware scheduling and swap -- **PHASE A DONE**.
   Phase A1 (`2d703f4`) added `check_slot`; Phase A2 (`377125e`) now
   refuses known-closed create/swap candidates and scopes hours warnings.
   A3a (`d1fde14`) schedules later same-day windows and computes cached,
   seven-weekday, interest-safe advertised capacity. A3b branch head
   `7f25042` adds deterministic walking transit, city/day boundaries,
   apply-time retry, and locked-anchor reachability.
6. SPEC-10 provider-aware paste -- **DONE on main** (`fc6926b`). Agoda beside
   Booking.com, honest partial extraction, redacted fixtures. Flutter UI
   UNVERIFIED.
7. SPEC-10 flight cutoff and hotel daily anchor -- **DONE on main**
   (`e7a0457`, from `6cb7c05`). Scheduler and swap enforce the 150-minute
   pre-flight wall and hotel morning origin / 21:00 return. Named-slot
   packing is on main (`9173b23`); create-then-book HITL reflow remains.
   Do not call SPEC-10 complete.
8. Destination-local booking times and configured-env guards -- **DONE on
   main** (`933c705`, from `1cd7c6a` + `1757daf` + `ca3074f`). Naive ISO is
   destination-local; `WeatherProvider(api_key="")` stays unconfigured;
   swap copy is canned after breaker and no-candidate refusal.
9. SPEC-25 grounded trip-scoped Ask -- **DONE on main**: initial grounding
   (`30a4270`), Phase B field intents (`84a10f0`, PR #71), and Phase C
   device-local durable threads (`7d825c0`, PR #72). Trip-optional Ask,
   production model processing, and place prompts remain.
9a. SPEC-46 What Now Phase A -- **DONE on main** (PR #73, `d1df944`).
    Deterministic no-GPS candidates in the durable Ask thread. Owner Windows
    Flutter analyze infos-only; What Now widgets and full suite green.
    Hosted/phone not done. Phase B GPS waits for SPEC-43.
9b. Thin typed Ask-to-Add -- **DONE on main** (PR #74, `0344b4b`). Live
    What Now cards confirm one catalog venue via `add_activity` plus
    `preferences.mode=ask_to_add`. Bare `add_activity` is refused.
    History stays display-only. Hosted/phone not done.
9c. Thin typed Move -- **DONE on main** (PR #75, `e51513e`). Overflow
    Move sends `move_activity` to an explicit date and named slot.
    Same `node_id`. Locked/booking 409 before quota; other refusals
    422 with no write. Hosted/phone not done.
9d. Empty-day catalog Add -- **DONE on main** (PR #76, `b6ddecf`).
    Empty dates expose keyed `Add activity`. Slot picker lists at most
    five catalog candidates from a shared evaluator; confirm is
    `add_activity` plus `mode=direct_add`. 422 refusals write nothing.
    Owner Windows analyze infos-only; focused and full Flutter suites
    green. Hosted/phone not done.
9e. Trip-private uncatalogued Add -- **DONE on main** (PR #77, `05d917e`).
    Empty-day sheet can confirm a place not in the catalog via
    `add_activity` plus `mode=uncatalogued_add`. Null `venue_id`,
    `place_source=trip_private`, required dwell, no catalog write.
    Owner Windows analyze infos-only; focused and full Flutter suites
    green. Hosted/phone not done.
9f. SPEC-43 Gap 1 anonymous JWT -- **DONE on main** (PR #78, `2460edf`).
    Startup `signInAnonymously`; Bearer-only `ApiClient`; JWKS then
    HS256 then debug. `Authorization: Anonymous <uuid>` is always 401.
    Owner Windows at `fb40bbe`: analyze infos-only; focused
    `spec43_g1_anon_jwt_test.dart` plus api_client and device_identity
    green; full suite +610 green. Hosted deploy not done. Gap 11
    unlimited anon JWTs remain.
9g. SPEC-43 Gap 6 sign-out -- **DONE on main** (PR #79, `c65261c`).
    Ordered halt, wipe including outbox, signOut, new anonymous JWT,
    provider invalidate, `go('/')`. Owner Windows at `377f7d8`:
    focused G6 +7 green; full suite +617 green. Analyze infos-only on
    the compile-fix SHA. R17 sabotage was not executed on the laptop;
    the named outbox test exists. Hosted/phone not done.
9h. SPEC-43 Gap 2 RLS -- **DONE on main** (PR #80, `0b8125f`).
    Migration 0026 FORCE RLS, revoke anon/authenticated, grant
    service_role, trip_states owner policies. `cached_responses` is
    service_role-only (no owner column). Genie pytest was green; run
    `pytest -q -ra` for the current count.
    Hosted apply waits on `rolbypassrls` for `postgres` and
    `service_role` (SECURITY DEFINER `commit_trip_command`). Two-JWT
    PostgREST proof is after apply.
9i. SPEC-43 Gap 9 signal ownership -- **DONE on main** (PR #81,
    `163a14c`). Present `trip_id` must be owned; unknown/foreign is a
    per-item reject. Derive services re-check. Genie focused ownership
    tests green; R17 named test failed then restored. No Flutter in
    this slice. Closed schemas / poisoning remain.
9j. SPEC-43 Gap 12 HTTPS -- **DONE on main** (PR #82, `6f1dab8`).
    Release `assertSecureTransport` fails closed unless API and
    Supabase URLs are https with a host. Debug keeps
    `http://10.0.2.2:8000`. Owner Windows: analyze infos-only;
    focused `spec43_g12_https_test.dart` green; R17 named test failed
    with returned null then restored +7. Cache keys, chat query
    strings, and platform ATS XML are not this merge.
9k. SPEC-43 Gap 12 cache keys -- **DONE on main** (PR #85, `290f821`).
    `cache_trip` / `cache_place` composite PK includes
    `identity_scope`. Version 9 drops unscoped rows. Writes refuse
    empty / `anonymous:` / `account:`. Owner Windows: focused cache
    +6, itinerary +9, session_start +8, node_outcome +6, G6 +7.
    R17 named test failed with user-b reading user-a JSON, then
    restored +6. Chat URLs landed as `14ce56d`. ATS landed as
    `be89128`.
9l. SPEC-43 Gap 12 chat URLs -- **DONE on main** (PR #89, `14ce56d`).
    Itinerary Ask uses `chatRoutePath` plus `ChatRouteExtra`. Router
    ignores query `q`. Owner Windows: analyze infos-only; full
    `flutter test` green; R17 named test failed with `q` in the URI
    then restored green. ATS landed as `be89128`.
9m. SPEC-43 Gap 12 ATS -- **DONE on main** (PR #92, `be89128`).
    Release `network_security_config.xml` forbids cleartext. Debug
    and profile overlay allow only `10.0.2.2`, `localhost`, and
    `127.0.0.1`. iOS `Info.plist` sets `NSAllowsArbitraryLoads`
    false. Owner Windows: analyze infos-only; full `flutter test`
    green; R17 named test failed on `cleartextTrafficPermitted="true"`
    then restored green. Trip-route ownership landed as `f486079`.
9n. SPEC-43 Gap 12 trip-route ownership -- **DONE on main**
    (PR #95, `f486079`). `redirectForTripOwnership` sends a loaded
    catalog's foreign `/trip/<id>` (chat/card too) home. Create and
    successful `getTrip` add the id first. Gap 6 sign-out clears.
    Owner Windows: analyze infos-only; full `flutter test` green;
    R17 named test failed with null instead of `'/'` then restored
    green. Lock-screen waits on OS push.
10. SPEC-42 uncap / sparse-span foundation -- **PARTIAL on main**
    (`adc99d2`, merge `17e58ac`; empty-day Add `b6ddecf`; uncatalogued
    `05d917e`; unknown-time windows PR #326 `df5c10c`; cancel restores
    PR #343 `081626a`; booking refused in a window PR #349 `55c208d`).
    Catalog date caps are gone. No known SPEC-42 follow-up remains.
11. SPEC-10 hotel stay display -- **DONE on main** (`1f251a3`, merge
    `7b62818`). Dual check-in/out on hotel cards; multi-night coverage
    reuses one node_id; catalog name-match fills coords only when both
    lat and lng are absent. Owner Windows flutter analyze had 0 errors;
    full flutter test was green.
12. SPEC-41 named day slots -- **DONE on main** (`f1feb17`, merge
    `9173b23`). Flexible cards show Morning/Lunch/Afternoon/Dinner.
    Locked hotel/flight times stay exact.
12a. G0 field-fix -- **DONE on main** (`db754d9`, merge `2ab8d57`).
    `pack_day` iterates SLOT_ORDER; lunch/dinner stay food-typed;
    swap sheet lists server-filtered candidates and preserves
    `slot_name`; corridor hotel cards expand once with nights and
    checkout copy. Owner Windows `flutter test` was green on
    `db754d9` (2026-09-24). Create-then-book HITL reflow remains.
13. SPEC-44 Phase A backend integrity -- **DONE on main** (PR #67,
    `9a7b9d9`). Hosted 0025 applied 2026-09-27. Cloud Run `00014-sbm`.
    A4/A5, Flutter command queue, and SPEC-43 remain.
14. SPEC-43 security, privacy, and data governance -- **PARTIAL**. Gaps
    1, 6, 2, 9 ownership+schemas, 12 HTTPS, 12 cache keys, 12 chat
    URLs, 12 ATS, and 12 trip-route ownership are on main. Gap 7
    fail-closed ingest `e3eaa81` (PR #112) is on main. Gap 10
    ring redaction `fbe96f6` (PR #117) is on main. Gap 11
    body/depth `2077d8d` (PR #119) is on main. Gap 9 GPS
    `08253cb` (PR #122) is on main. Gap 9 derived metadata
    `4265403` (PR #125) is on main. Gap 11 rate `c70296c`
    (PR #128) is on main. Gap 11 spend `e7c89b5`
    (PR #131) is on main. Gap 10 422 stripping `04169f9`
    (PR #134) is on main. Gap 8 HMAC `5a9f684`
    (PR #137) is on main. Gap 8 canaries `895045a`
    (PR #140) is on main. Gap 8 trip/date/source-version
    `606626e` (PR #142) is on main. Gap 8 active purge
    `8fab43b` (PR #145) is on main. Gap 10 IAM part A
    `56ebc00` (PR #148) and part B `17fb0e4` (PR #150)
    are on main. Gap 10 error-ring TTL `12588c2`
    (PR #153) is on main. Gap 3 itinerary DTO `dd0e6d3`
    (PR #156) is on main. Gap 3 outbound redact `d35895a`
    (PR #159) is on main. Gap 3 cache-embed `b59c50d`
    (PR #162) is on main. Gap 3 fallback pin
    `8d8b28b` (PR #165). Gap 4 inventory `cd28bf3` (PR #170). Gap 4 erase plan
    `f387c55` (PR #172). Gap 4 erase execute `4d85cd7`
    (PR #174). Gap 4 in-memory wipe `7ceab2e` (PR #176).
    Gap 4 Supabase erase backend `54c3c8d` (PR #178).
    Gap 4 erase route `2764280` (PR #180).
    Gap 4 Auth identity delete `ea5c0b3` (PR #182).
    Gap 4 erase token denylist `4f22d1d` (PR #184).
    Gap 4 in-process cache purge `004ed6a` (PR #186).
    Gap 4 export plan `2fa9074` (PR #188).
    Gap 4 export execute `fde1ae6` (PR #190); in-memory export backend `0026c76` (PR #192); Supabase export backend `f7802ad` (PR #196); HTTP export route `16945be` (PR #199).
    Zanzibar owner packs: Stone Town `c147290` (PR #203), Nungwi `f39e41f` (PR #206).
    Owner hosted load (38 Stone Town + 34 Nungwi venues), Cloud Run `00015-x8d`,
    and APK rebuild from `206122a` done 2026-11-14 (SHA256 `c7f212497b75ab8b82fe29fb0ef434d994d7928ef517bd105aea3cddf84868ce`); device checks passed.
    Three owner UX findings (single create entry, Swahili driver card, trip
    markers in the date picker) are recorded in `UX_BACKLOG.md`.
    Gap 4 rate-limit route tests `108c815` (PR #211).
   Gap 4 GET export rate-limit `039ea70` (PR #214).
   Gap 4 in-memory tombstone `ff954bf` (PR #217).
   Gap 4 nested export document `9956111` (PR #220).
   Gap 4 export route document `290a7ca` (PR #222).
   SPEC-41 bar afternoon-only `668bb6f` (PR #225).
   Test clock hygiene `1ee63e2` (PR #228).
   CI postgres-proof image `d0abb2f` (PR #227).
   Full pytest green; no known failures. `postgres-proof` green.
   No Genie brief queued. Frontend F1-F4 deferred. Next Gap 4
   remainders: durable tombstone / erase-route hook (blocked on 0026
   + `rolbypassrls`), retention, zip/PDF download.
    Complete remaining
    gaps before any non-owner APK, production LLM processing of
    personal trip data, or the planned December public launch.
15. After SPEC-43, implement the SPEC-13 registry, minimum SPEC-17 claim store,
    and SPEC-20 city factory. Bangkok proves the pack; do not ingest another
    country through hardcoded exceptions.
16. Add SPEC-44 recommendation decision telemetry only for consented subjects.
    Learned ranking remains at zero influence until exposure data, held-out
    evaluation, safety slices, and rollback pass.

### Deferred after the phone gate

- Multi-night hotel stay presentation is on main (`7b62818`, field-fix
  `2ab8d57`). Named-slot packing is on main (`9173b23`, field-fix
  `2ab8d57`). Remaining is create-then-book HITL reflow, not a second
  stay UI.
- Corridor span vs the real Oct 2-9 PDF (closed for the corridor path: 8-day
  2/2/4 create is live). SPEC-40 owns single-city start/end dates.
- Full SPEC-17 trust and verification, then SPEC-18/19/20. Catalog-backed
  place prompts remain a bounded SPEC-25 follow-up.
- SPEC-11 forced-choice capture and any learned personalization remain after
  field evidence. SPEC-41 starts with deterministic content-based ranking.
- Inspiration, similar-trip retrieval, and LLM itinerary generation remain
  after SPEC-41. An LLM may explain solver output; it does not schedule.
- SPEC-39 PDF/OCR/Day Sheet remains deferred; Agoda paste does not reopen it.
- SPEC-42 remainders: none known after PR #349. Uncap, empty-date render,
  Ask-to-Add, typed Move, empty-day catalog Add, trip-private uncatalogued
  Add, unknown-time windows (PR #326), cancel-restores-skipped (PR #343) and
  booking refused inside an active window (PR #349) are on main. Only after those online commands and SPEC-44 Phase A exist
  may SPEC-02 queue typed commands offline; conflicts are not resolved
  locally.
- Remaining signal/UI polish.
- Full SPEC-04 remainder only if field evidence supports it. Offline maps wait
  until Bangkok proves the city factory, then begin as a measured device
  prototype with no preselected tile, renderer, or storage vendor.
- Trip-less Ask and richer Home.
- SPEC-24 identity lifecycle and SPEC-27 data rights are implementation
  dependencies inside the SPEC-43 release foundation, not work that may slip
  past the first non-owner build.
- SPEC-44 Phase A is on main (`9a7b9d9`) with hosted 0025. Remainders
  are A4/A5 and the Flutter command queue. Model, vector, graph, and
  service extractions stay deferred until measured evidence.
- Thailand, Vietnam, Cambodia, and Philippines packs wait for SPEC-13/17/20
  under SPEC-44's city-platform contract. Bangkok is the acceptance case, not a
  temporary registry and loader exception.
- Swappable LLM providers are permitted only through SPEC-43's approved
  provider, region, retention, and egress contract.

The Dubai raw snapshot is already durable at
`data/dubai_uae_raw_snapshot.json` (`6bfa1c6`). Do not rerun the closed export.
A loader-valid `data/dubai_uae.json` remains a post-gate follow-up.

The one task that cannot be done by an agent is judging whether a
transliterated venue name is what the signage actually says. A script test
catches Chinese where Lao belongs; it cannot catch a wrong vowel inside
otherwise correct Lao, and two such errors are known to exist. That is why the
driver card asks the traveller to confirm rather than asserting.

## Known Risks and Open Issues

Full detail is in docs/AWAITING_VERIFICATION.md.

| Issue | Severity | Detail |
|-------|----------|--------|
| Destination-specific date caps make real trips impossible to enter | Closed on main (`17e58ac`) | Create no longer rejects a stay because the catalog fills fewer days. User-facing "Up to N days" copy is gone. Remaining bound is the 90-day sanity limit. Empty-day catalog Add and uncatalogued Add are on main |
| Activity cards have no place-detail response | Medium, retention surface | A card tap should open an offline detail sheet/page with grounded short description, attributed photo when available, and sourced/fresh insider tips. VISION defines the product direction; SPEC-17 governs claims and review extraction |
| Generated schedules expose false precision and ignore remaining-day shape | Closed on main (`9173b23`, field-fix `2ab8d57`) | Flexible cards show named slots. Create/corridor pack morning then lunch then afternoon then dinner. Create-then-book HITL reflow remains; travel-day occupancy at create still has no bookings to consume |
| Hotel stay can shift local date and collapse to one timestamp | Closed on main (`7b62818`, field-fix `2ab8d57`) | Destination-local conversion was `933c705`. Dual Check-in/Check-out, one card per covered night, nights-plus-checkout copy, and hotel coords landed with stay-display plus the field-fix |
| Real booking paste recall is not release-grade | Medium | Owner's Agoda email and flattened PDF text did not yield useful fields in the old APK. Keep paste best-effort; expand a consented redacted field corpus, then native share/PDF/OCR. A forwarding mailbox waits for SPEC-43 controls |
| Advertised Laos `max_days` can exceed hours-packable capacity | Closed A3a (`d1fde14`) | Capacity now uses the same incremental `pack_day` planner across every start weekday and valid interest profile, with a bounded catalog fingerprint cache that invalidates on hours, dwell, identity, and ranking changes |
| Known-closed or unreachable venues can be scheduled and offered by swap | Closed SPEC-41 Phase A (`377125e`, `d1fde14`, `7f25042`) | Create, corridor, swap search/apply, and affected-node validation share structured destination-local hours and deterministic walking eligibility; apply retries the next candidate; city/day boundaries and locked non-hotel anchors are preserved |
| Swap copy and empty weather key leak through configured `.env` | Closed on main (`933c705`) | Empty constructor key stays unconfigured. Swap canned copy runs after breaker and `no_candidates`, so a failed swap cannot say it applied |
| Trip-scoped Ask grounding and durable history | Closed on main (`30a4270`, `84a10f0`, `7d825c0`); new slices still need hosted/phone validation | Deterministic catalog, trip, rules, and field intents are grounded; device-local history is durable. Trip-optional Ask and production LLM processing remain blocked or unimplemented |
| What Now Phase A (no GPS) | Closed on main (`d1df944`, PR #73); hosted/phone not done | Structured prefs, trip-position or region-anchor, shared lock helper, display-only details. Offline refuse matches SPEC-25 (user row only, no sendEvent). Phase B GPS is not this slice |
| Thin typed Ask-to-Add | Closed on main (`0344b4b`, PR #74); hosted/phone not done | One confirmed What Now catalog candidate becomes one new node. Apply reuses region, infrastructure, duplicate, known dwell, hours, and `fits_next_lock`. Bare add_activity is refused. Uncatalogued nodes are not this slice |
| Empty-day catalog Add | Closed on main (`b6ddecf`, PR #76); hosted/phone not done | Shared evaluator lists and applies one catalog venue onto an empty date/slot. Missing dwell is never filled with 90. Confirm 422 before persist. Flutter sheet is online-only. The catalog missing-lat `_make_node` crash remains |
| Trip-private uncatalogued Add | Closed on main (`05d917e`, PR #77); hosted/phone not done | Confirm-only `uncatalogued_add`. Null venue_id, trip_private source, required dwell, catalog unchanged. Matching catalog names refuse. Flutter never sends coordinates (empty-day only) |
| Thin typed Move | Closed on main (`e51513e`, PR #75); hosted/phone not done | One flexible node moves to an explicit date and named slot. Same node_id. Occupied slot, wrong type, lock, and cross-city dates refuse. Neighbours without coordinates can still succeed (walk skipped); that remainder is recorded, not this merge |
| SPEC-43 gap 1: self-issued anonymous UUID is a replayable account credential | Closed on main (`2460edf`); hosted on `00014-sbm` | App and API reject `Anonymous <uuid>` and require a JWKS-verified Bearer JWT. Owner G0 APK 2026-10-31. Gap 11 still allows unlimited anon JWTs |
| SPEC-43 gap 2: RLS and public grants are not comprehensive | Closed on main (`0b8125f`, PR #80); hosted 0026 not applied | 0026 FORCE RLS + revoke + service_role grant. Party WITH CHECK (true) replaced. FastAPI still uses service_role (BYPASSRLS). Confirm rolbypassrls before hosted apply. Two-JWT PostgREST proof after apply |
| SPEC-43 gap 3: personal trip fields can cross the LLM boundary | DTO + outbound + cache-embed on main (`b59c50d`, PR #162); fallback pin on main (`8d8b28b`, PR #165) | Allowlisted node/venue keys. Light complete, API embeddings, and semantic-cache embeddings redact booking needles. Completions pinned to the tier's configured model. Embedding failure logs class name only `704c503` (PR #168). Gap 3 closed |
| SPEC-43 gap 4: export, deletion, and retention are unimplemented | Inventory through HTTP export route on main (`16945be`, PR #199); server erase+export spine closed for flat JSON | Slice 14: `GET /api/v1/me/export` caller-only. Stone Town (`c147290`, PR #203) and Nungwi (`f39e41f`, PR #206) packs on main. Gap 4 remainders: nesting/document, GET rate-limit, tombstones, retention, Flutter leave |
| SPEC-43 gap 5: offline trip and booking data is plaintext and backup policy is implicit | Backup+SQLCipher+leftover-open on main | Backup `1672759`. SQLCipher `9cb2324`. Leftover `open_failed` wipe `1de6ff2` (PR #110). Overlay on a pre-SQLCipher store not yet phone-proven. Later: masking, FLAG_SECURE, iOS file protection |
| SPEC-43 gap 6: sign-out does not revoke or clear the prior identity | Closed on main (`c65261c`, PR #79). Phone check 2026-12-06: Sign Out works but strands the trips on the old `user_id`. Sign Out button HIDDEN until accounts exist (PR #507, `8a2275c`, `kShowSignOut = false`; controller kept; R17 drafts #508-#510: each failed as predicted, closed unmerged) | Halt sync, DELETE all local tables including outbox, GoTrue signOut, then mint a new anonymous JWT. Profile button keyed `profile_sign_out`. Access tokens may live until exp (no denylist). |
| SPEC-43 gap 7: behavioral consent is a pass-through stub | Server fail-closed ingest on main (`e3eaa81`, PR #112); server consent ledger and routes on main (PR #472 `56479c1`; migration 0029 applied); phone consent gate on main (PR #480 `886752c`, in-memory state, no UI) | Optional types queue only under an active grant on the phone and are rejected without one on the server. Withdrawal now deletes the user's sent signal rows of that purpose and completes the request (PR #487 `cb5c349`); a failed delete retries on the next withdrawal, with no scheduler. Remainders: consent screen (PARKED 2026-12-05: the phone only signs in anonymously and the server refuses consent to anonymous identities, decision A, so the switch could not turn on until account sign-in SPEC-24 exists or the owner reverses decision A; one-switch copy approved 2026-12-05 and kept by the planning agent), age-band destamp. Hosted still on 00022-pxb: consent routes and deletion execution need a redeploy |
| SPEC-43 gap 8: semantic cache can cross user boundaries | Identity+HMAC+canaries+context+purge on live in-memory cache (`8fab43b`, PR #145) | Entries keyed by identity+region+venue+trip+local date+source version. HMAC of query, not plaintext. Restricted responses refused. Expired rows deleted on check/store. Remainder: unused Supabase cache path |
| SPEC-43 gap 9: trip-linked signals lack ownership and poisoning controls | Ownership+schemas+rate+place+GPS+derived metadata on main (`4265403` PR #125) | Ingest rejects foreign trip_id, unknown keys, per-place floods, off-itinerary place_ref, and impossible/far GPS on visit/skip. arrival_delta stamps server_derived method_version/sample_size. pack_day ignores loves. Remainder: `derived_feature` table |
| SPEC-43 gap 10: errors and provider failures can retain sensitive values | Ring redaction + 422 strip + IAM A/B + 24h TTL on main (`12588c2`, PR #153) | Canaries become `REDACTED` in the ring. Client 422 keeps only type/loc/msg. Unset admin token 404s the ring. Configured token requires `X-Debug-Admin-Token`. Expired ring rows are deleted on record/recent/count. Remainder: GCP log-bucket retention |
| SPEC-43 gap 11: general request and provider-spend abuse controls are absent | Body/depth+rate+spend on main (`e7c89b5`, PR #131) | 256 KiB body cap, JSON depth 8, 30/identity plus 60/IP per minute, and in-process USD circuit ($5 process / $1 identity per day). Remainders: gateway, Play Integrity |
| SPEC-43 gap 12: release HTTPS and private mobile cache isolation are incomplete | HTTPS+cache+chat+ATS+deep-link on main (`f486079` PR #95); lock-screen remains | Release HTTPS fail-closed. Caches identity-scoped. Chat extra-only. ATS forbids release cleartext. Foreign trip routes redirect. Lock-screen waits on OS push |
| Create conflates trip span with auto-fill capacity | Closed on main for span vs fill (`17e58ac`); catalog Add `b6ddecf`; uncatalogued `05d917e` | Wider spans are accepted; at most five starter days are generated; empty dates render and can take a catalog or trip-private Add. Unknown-time excursions remain later |
| Range create persists trip and party in two writes | High before multi-device or non-owner scale | A failure between writes can leave an orphan trip. SPEC-44 Phase A makes trip, party, normalized graph, compatibility projection, and command record one transaction before normalized reads or multi-device use |
| Trip graph dual-write is non-transactional and blob-authoritative | High before SPEC-16 read cutover | Supabase replaces nodes and edges through separate calls while `get_trip` still reads `state_json`, so partial row writes can remain hidden. SPEC-44 requires crash-injection rollback proof, shadow-read equality, and a rollback window before rows become authoritative |
| Trip mutation is last-write-wins | High before account linking or multiple devices | Mutation carries no expected trip version, so concurrent devices can silently overwrite newer state. SPEC-44 adds monotonic versioning, typed conflict, refresh/retry, and durable command idempotency |
| Recommendation outcomes lack exposure context | High before a tester cohort or learned ranking | Signals alone cannot reveal which candidates were feasible, excluded, displayed, sponsored, or scored under which policy. SPEC-44 adds privacy-scoped decision records before learned influence; missing historical exposure cannot be reconstructed |
| Embedding spaces are not enforced end to end | Medium before re-embedding or corpus Ask | Provider/model columns exist, but mixed-space query prevention and resumable migration do not. Production provider failure may create synthetic vectors. SPEC-44 requires explicit embedding-space identity, lexical fallback, fail-closed writes, and dual-space rollback |
| City onboarding remains a code change | High before Bangkok | Region, language, currency, bounds, advertisement, seed, and client defaults remain mirrored; loader bounds default non-Dubai cities to Laos. SPEC-44 sequences SPEC-13, minimum SPEC-17, and SPEC-20 before a second-country pack; Bangkok must pass the common refusal pipeline without an exception |
| reroute_accepted.replacement_ref is inverted | Closed PR #18 (`ce8fedb`) | Client helper replacementRefForSwap matches node_id and changed venue key. Production `_swap` calls it |
| Supabase session gate softlocks the app | Closed PR #18 (`ce8fedb`) | app_router calls redirectForAuth; anonymous device needs no session. Owner E2E with dart-defines still in LAPTOP_VERIFY Step 8b |
| observed_duration_minutes writer | Closed PR #32 (`f8349a8`) | Consecutive arrivals update `trip_edge.observed_duration_minutes`. Dual-write preserves the value. Transport cost on the same table is still unwritten (SPEC-23) |
| The five Supabase tests have never run | Closed Aug 17 2026 | Live device-day pytest with TB_SUPABASE_URL set; tests/test_supabase_integration.py included. Run pytest -q -ra to confirm |
| Non-Laos local dish names remain unbackfilled | Low | 0015's names_local backfill is correctly scoped to the three Laos regions, so any Dubai dish carrying a name_local keeps a null names_local rather than a wrong language tag. That is the right trade, but it leaves a second pass owed once the Dubai rows are exported and their language confirmed |
| No hosted application target | Closed 2026-09-14 | Cloud Run `travel-buddy-00004-62g` at `https://travel-buddy-196190001420.asia-south1.run.app` from main `fefc4ec`. Health 200. Signed APK uses that URL. Laptop `.env` is still not the hosted config |
| Signal provenance was silently unwritten until today | Low | _compute_provenance computed clock skew and its return was discarded, while both backends defaulted provenance to a constant. So clock_skew_seconds was never persisted for any signal and SPEC-02 Part C was unmet in the live write path. Fixed and guarded by a test that drives the ingest endpoint rather than the storage layer. Recorded because the gap was invisible for months: nothing failed, the column had a default, and the only symptom was analytics that could not exist |
| The scheduler is money-blind | Medium | services/scheduler.py contains no reference to price, cost, budget or fare, and no model carries traveller spend capacity, so affordability cannot be ranked on at all. The only price in config is Stripe subscription pricing, which is our revenue rather than the traveller's spend. Specified as SPEC-23 and roadmap concern 7; the cost of delay compounds with venues, regions and trips simultaneously. The venues_rag.price_band half of this row was closed by 0017 |
| Sponsored placement is undisclosed in the client | Closed (SwapSheet slice) | GET /venues/search now flattens results and sets sponsored_boost_applied from a real ranking contribution. SwapSheet shows Sponsored plus Paid placement influenced this ranking. Ranker boost, seed is_sponsored, and Pro "no sponsored results" still exist; remaining SPEC-17 work (claims, registry) still gates affiliate |
| The price_band vocabulary is declared in three places and linked by one test | Low | 0017 constrains venues_rag.price_band, which was the last unconstrained one, but a CHECK duplicates the taxonomy rather than referencing it. What actually binds them is test_venues_rag_price_band_check_matches_taxonomy, which parses both files and compares sets. That guard is hardcoded to one filename, so a fourth price_band CHECK added later is unguarded, and 0005 still declares the superseded vocabulary including premium. The claim in 0017 that any future table is now taxonomy-aligned is not true as written |
| price_band CHECK is added but not validated | Low | 0015 adds the CHECK as NOT VALID so it cannot abort, which means existing rows are never checked against it. New and updated rows are. The VALIDATE CONSTRAINT statement is present but commented out; run it after reading the distinct live price_band values |
| node_id carries 32 bits of entropy | Low | generate_node_id truncates a UUID to 8 hex characters, and node_id is a primary key with foreign key references from trip_edge. Collision probability is not negligible at scale. Both generators now live in models/ids.py, so widening it is a one-line change plus a backfill decision |
| The ASCII convention for code is enforced narrowly, by design | Low | Two guards landed in 1c9988f rather than a blanket file scan. SQL is checked only inside COMMENT ON bodies, which is where non-ASCII reaches the database, and a companion test fails if any COMMENT ON statement escapes the extraction regex, so dollar-quoting cannot silently bypass it. Python is checked in comments and docstrings via tokenize and ast, with string literals exempt because a degree sign in a temperature format is correct code. The narrow guard immediately found an em-dash in an applied migration that a survey of the same files had missed. Remaining exposure: .dart is not covered, and non-ASCII in Python string literals is permitted by choice |
| Live schema contains manual edits of unknown extent | Low | 0011 applied after OpenAPI dump; no name_local dual-column. Residual hand-edit risk is historical; new columns are migration-declared |
| Dubai venue data has no loader-valid source file | Medium | Durability: dubai_uae_raw_snapshot.json (6bfa1c6). Live dubai_dishes=0. Owed: loader-valid dubai_uae.json (null 0011 fields + vocabulary) |
| OSM licence position unexamined | Medium | SPEC-19 mines OpenStreetMap and SPEC-20 seeds venues_rag from it, which plausibly makes venues_rag a derivative database under ODbL and attaches share-alike to it if it is ever distributed. Recommendations generated on top are most likely a produced work, needing attribution only. Nobody qualified has looked at either question. Recorded in the SPEC-21 decision record; it needs advice before a city is onboarded from OSM at scale, not after |
| The dietary safety layer has no data source | RESOLVED BY DESCOPING | In OSM, diet:halal covers 20 of 6611 central Bangkok POIs and diet:vegetarian about two percent; Dubai is the best case at six and seven percent. A safety filter with no trustworthy input converts caution into misplaced confidence, so the claim is retired rather than sourced. See the SPEC-14 decision record |
| halal plus pork passes the allergen check | CLOSED BY RETIREMENT | SPEC-14 landed: the app no longer makes any dietary suitability claim. suitable_for is stripped from API responses and never presented or filtered on. The fix is silence, not a rule -- adding LABEL_EXCLUDES_ALLERGENS would have made a wrong answer look considered |
| Most localized names remain unverified | Medium | Forty-eight of 58 stay source=generated. Two known errors are a wrong vowel inside otherwise valid Lao, which no codepoint guard can detect. The driver card's confirm affordance is the mitigation |
| Lao order phrase may say fry, not spicy | Medium | The papaya salad phrase reads bo phat lai, not bo phet lai -- stir-fry rather than spicy, one missing vowel. Needs a native speaker, not a script check. Three of four hot dishes carry no moderating phrase at all, and the raw-meat laap has no cooked-request phrase |
| opening_hours null on all Laos venues | RESOLVED | Device-day reload: 58/58 opening_hours_structured populated |
| hybrid_venue_search geo_region param | CLOSED 2026-09-06 | Live signature has the 0023 seventh argument `filter_geo_region text`; owner SQL export recorded in docs/HOSTED_STATE.md |
| price_local units documented, AED rows still suspect | Low | No Dubai venue_dish rows live (count 0). AED magnitude question is moot until dishes are curated |
| Raw-safety guard keys off English prose | Low | The guard that flags an uncooked dish looks for the word raw in the description, so rewording a description silently disables a safety check. Key it off a structured field |
| seniors overcorrected | Low | Set on 40 of 58 venues, roughly two thirds, so it cannot discriminate. mobility_limited is 17 of 58, which is plausible rather than overcorrected -- an earlier version of this table attributed the two-thirds figure to the wrong tag |
| Vientiane has zero massage_spa | Low | Suspect. This was reported by a warning function that was broken until recently, so re-check it against the data rather than trusting the earlier report |
| VALID_DISH_CONTAINS in the wrong file | RESOLVED | Moved into config/dietary.py in PR #15 (d061222). Loader imports the canonical object; identity and set-equality guards in tests/test_valid_dish_contains.py |
| Full Offline Vault was over-scoped for October | Low | Resolved in docs Aug 14: SPEC-04 shrunk to a thin hotel-card rescue entry; venue card is SPEC-12 on SPEC-02 cache. Left here so an old CONSUMER_SURFACE quote is not re-elevated |

## How to Run

### Backend (local)

    git pull origin main
    pip install -r requirements.txt
    cp .env.example .env   # fill in Supabase and OpenAI creds
    uvicorn main:app --reload

### Tests

    pip install -r requirements-dev.txt
    pytest -q -ra

Install the dev requirements first. The pytest config names a warning class in
`filterwarnings`, and pytest 8.4.0 shipped without that class, so on that one
release pytest errors before collecting anything.

### Load venues (Laos)

The loader infers the region from the file wrapper, so `--geo-region` is
optional. A dry run needs no credentials.

    python scripts/load_venues.py data/laos_luang_prabang.json data/laos_vang_vieng.json data/laos_vientiane.json --dry-run

For a real load, set OPENAI_API_KEY, TB_SUPABASE_URL and TB_SUPABASE_KEY, then
drop `--dry-run` once the dry run reports zero errors.

    python scripts/load_dish_glossary.py data/laos_dish_glossary.json --dry-run

### Curate a venue file

Files under data/ are ASCII-escaped so tooling cannot silently drop characters.
To edit the local-script fields by hand:

    python scripts/format_venue_json.py --to-readable data/laos_vientiane.json
    # edit curation/laos_vientiane.json in an editor that shows Lao
    python scripts/format_venue_json.py --to-repo curation/laos_vientiane.json

### Flutter

    cd mobile
    flutter pub get
    flutter analyze
    flutter test

### PowerShell smoke test (Windows only)

    .\scripts\smoke-test.ps1