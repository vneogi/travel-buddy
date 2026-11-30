# SPEC-59: Venue signals (ratings) provisioning, switched off

> Status: SPEC WRITTEN 2026-11-30. Brief: `docs/briefs/GENIE_VENUE_SIGNAL_TABLE.md`.
> Provisioning only: a table and a flag. Nothing reads the table and nothing
> is shown to travellers until the owner turns it on in a later slice.

## Why

Owner (2026-11-30): ratings matter to the product, because it is meant to be
hyper-local with unique places and data, and later a sponsored placement
platform. The backend should be ready now; the feature goes live later.

## Decisions (owner, 2026-11-30)

1. Ratings come from first-party sources: our own curation and, later, our
   travellers' ratings. Not copied from Google. (Google Maps Platform terms
   generally restrict storing Places content such as ratings; this must be
   checked before any third-party source is used, and any such source is a
   separate owner decision.)
2. Provisioning now, behind a code flag that is off. No reader, no UI, no Ask
   change, no ranking change.
3. Sponsored placement already has columns (`venues_rag.is_sponsored`,
   `bid_weight`) and a disclosure rule (SPEC-17 point 15). A sponsor-campaign
   table (advertiser, region, dates, budget) is NOT part of this spec; it is a
   separate owner decision.

## Rules

1. One row per venue and source: an aggregate, not individual reviews. No
   traveller column. Individual traveller ratings are a later table with its own
   SPEC-43 classification (erase, export, consent).
2. Closed source set: `first_party_curation`, `first_party_users`. Adding a
   source is a spec change.
3. Every row carries a `licence_ref` (where the number came from and on what
   terms) and an `observed_at` time.
4. Rating is 0.0 to 5.0 (one decimal) or null; review count is 0 or more or
   null. Null means not available (R6); never fill a default.
5. Privileges follow migrations 0026 and 0027: ENABLE and FORCE row level
   security, revoke from PUBLIC, anon and authenticated, grant to
   service_role only.
6. The code flag `VENUE_SIGNALS_LIVE` is False. While it is False, no service
   or router reads the table. Turning it on is an owner decision with its own
   spec amendment (display, trust tier, sponsored disclosure).
7. When ratings do go live, Ask may only say what the row says, with its source
   (SPEC-25 point 4, SPEC-17). A sponsored boost is always labelled (SPEC-17
   point 15).

## Out of scope

Collecting ratings, showing ratings, ranking by rating, sponsor campaigns,
any Google or third-party call.

## Amendment 2026-11-30: curation loader

Owner choice (2026-11-30): get first-party curation ratings into the table
now. The writer is an offline script run by the owner with the service key,
not an HTTP route (no new attack surface before the SPEC-43 consent and admin
work). It validates every row first, dry-runs by default, writes only with an
explicit flag, always writes the source `first_party_curation`, matches venues
by exact name inside one region, and never fills a default or ships sample
ratings. One module under `services/` may mention the table, and it never
reads it. The flag stays off and nothing is shown to travellers. Brief:
`docs/briefs/GENIE_VENUE_SIGNAL_LOADER.md`. A traveller-ratings writer
(`first_party_users`) is a later slice with its own SPEC-43 classification.
