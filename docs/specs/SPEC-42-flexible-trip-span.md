# SPEC-42: Flexible Trip Span and Sparse Day Editing

> Status: PARTIAL. Uncap and empty-date rendering merged as `17e58ac`
> (branch head `adc99d2`). Thin typed Ask-to-Add from What Now merged as
> `0344b4b` (PR #74). Thin typed Move merged as `e51513e` (PR #75).
> Empty-day catalog Add merged as `b6ddecf` (PR #76). Trip-private
> uncatalogued Add merged as `05d917e` (PR #77). Unknown-time excursion
> windows slice 1 on main (PR #326, `df5c10c`; Morning/Afternoon/Whole day,
> review before skip; Move and swap refuse window nodes). Cancelling an
> excursion restores the stops it skipped on main (PR #343, `081626a`;
> brief `GENIE_SPEC_42_CANCEL_RESTORES_SKIPPED.md`). A booking inside an
> active excursion window is refused, and the booking sheet shows why (PR #349,
> `55c208d`; brief `GENIE_SPEC_42_BOOKING_OVER_WINDOW.md`). Hosted/phone not
> done for these SHAs.
>
> Amended 2026-11-24: plain stops (no coordinates, trip-private) may be
> placed on non-empty days with no travel check (backend merged PR #382,
> `bb8fafe`). See the section
> "Amendment 2026-11-24: plain stops on non-empty days". Brief:
> `docs/briefs/GENIE_SPEC_42_PLAIN_STOPS_BUSY_DAY.md`.
>
> Depends on SPEC-31 date-scoped rendering, SPEC-40 guided creation, and
> SPEC-41 feasibility-first scheduling. Starter generation is still at most
> five days; that is fill capacity, not a user-facing trip-span cap.
>
> 11 Oct 2026 field evidence strongly validates Add and Move: the owner needed
> to move lunch to dinner, defer stops after heat/rain/fatigue, and add locally
> discovered venues and detours. Catalog Ask-to-Add and typed Move are on
> main. Empty-day catalog Add (`b6ddecf`, PR #76) and trip-private
> uncatalogued Add (`05d917e`, PR #77) are on main. Unknown-time
> excursion windows slice 1 is on main (PR #326, `df5c10c`). These mechanics are
> table stakes, not the product moat.

## Goal

Let the traveller choose the dates of the trip they are actually taking without
forcing every calendar day to contain a generated itinerary.

Trip duration and generated content density are separate:

- the selected inclusive start/end range defines the trip container;
- initial generation populates at most five starter days;
- every other date remains a visible, valid empty day;
- the traveller can add an activity directly to an empty day or move an
  existing flexible activity between days.

The catalog being able to fill five days is not a reason to reject a ten-day
trip.

## Product decisions

### No catalog-derived date cap

The create UI does not disable or reject a date range because a region has
fewer venues than the number of selected calendar days.

There is no user-facing destination-specific maximum such as "up to 2 days" or
"maximum 2 days for this destination." The destination list and date picker do
not advertise, disable, or reject dates using catalog capacity. A traveller may
select the trip they are actually taking even when only part of it can be
auto-filled.

A high, documented API safety bound may still protect against malformed,
accidental multi-year, or abusive payloads. It is not calculated from venue
capacity, is not shown as destination advice, and returns a validation error
rather than silently shortening the trip. This is an infrastructure guard, not
a product maximum.

### At most five generated starter days

Initial generation selects:

```text
populated_day_count = min(5, trip_calendar_days, feasible_content_days)
```

For a range longer than five days, populated starter days are distributed
deterministically across the span rather than silently shortening the trip.
The first and last day are included when at least two days can be populated.
Intermediate days are spread as evenly as practical.

The review step states:

- total trip dates;
- how many days will receive starter suggestions;
- that remaining days will stay empty and editable.

Generation may produce fewer than five populated days when SPEC-41 cannot find
enough feasible, unique venues. It never duplicates a venue, schedules a
known-closed venue, or fabricates filler to make the day look complete.

### Empty days are first-class

Every calendar date in the trip span renders under SPEC-31, including dates
with no nodes. An empty day is not an error or missing-data state.

Empty-day treatment provides:

- `Add activity`;
- optional short copy that the day is intentionally open;
- no warning, retry, or failure styling.

The empty-day action is available online. Only after SPEC-44 Phase A may the
SPEC-02 future command outbox queue an explicit, already-confirmed Add or Move
with `command_id` and `expected_version`. It cannot perform local structural
reflow against stale data. The cached itinerary stays authoritative until the
server accepts the command; a conflict becomes an explicit reconciliation
item.

### Decision: nodes outside the span (owner, 2026-11-21)

A traveller may book a flight the day before the first trip date (a late
arrival, time at the airport, hotel check-in the next day). Phone test: that
flight showed in the UP NEXT strip but had no card, because the date list is
built only from the span start to the span end.

- A node whose destination-local date is before the span start, or after the
  span end, renders as a normal card under its own date header. Pre-span
  dates appear before the first span date, in date order; post-span dates
  appear after the last span date, in date order.
- Only dates that have a node are added outside the span. Empty dates outside
  the span are not invented, so a booking ten days early adds one extra
  header, not ten.
- The span itself does not change. The UP NEXT strip is unchanged.
- A multi-night hotel keeps appearing on every covered date, including any
  that fall outside the span.
- This applies to the single-city path and to each corridor segment.

### Direct add

`Add activity` starts from the selected local date. The traveller may choose a
named SPEC-41 slot (`morning_tour`, `lunch`, `afternoon_evening_tour`,
`dinner`) rather than a clock time.

Candidate search and apply both use SPEC-41:

- destination-local structured hours;
- neighbouring activity and locked-booking reachability;
- the candidate's dwell time;
- no repeat where the active trip contract forbids one;
- deterministic ranking inside the feasible set.

If no candidate fits, return a typed honest refusal and keep the day empty.

A grounded SPEC-25 recommendation may propose Add. An uncatalogued place may
become a trip-private node after explicit confirmation, with the minimum
identity and source needed to render it honestly. It does not enter the shared
catalog, ranking pool, or another traveller's results until the SPEC-17/47
review lifecycle accepts it.

### Decision: unknown-time excursion windows (owner, 2026-11-22)

A trip-private Add may take a window instead of a clock time: Morning
(`morning_tour` and `lunch`), Afternoon (`afternoon_evening_tour`), or Whole
day (`morning_tour`, `lunch`, `afternoon_evening_tour`; dinner is kept). The
card shows the window label, not a clock time. If the window covers flexible
stops already on that day, a review sheet lists the stops that would be
skipped and nothing changes until the traveller confirms. A booking inside
the window refuses the add. Move and swap refuse a window node (code
`window_node`); cancel stays allowed. Brief:
`docs/briefs/GENIE_SPEC_42_UNKNOWN_TIME_EXCURSIONS.md`.

### Decision: cancel restores skipped stops (owner, 2026-11-22)

Cancelling an excursion restores the stops that excursion skipped,
automatically, with the same `node_id`s. The reply says so (singular and
plural wording). A stop that now clashes with a locked booking or another
window stays skipped and is named. Only stops tagged at confirm time are
restored; booking reflow and ordinary cancels are not. Excursions added
before PR #343 have no tag and cancel as before. On main as PR #343
(`081626a`). The booking-over-window follow-up is closed by the decision below.

### Decision: booking inside an active excursion (owner, 2026-11-23)

A non-hotel booking (add, or an edit that changes time, duration or type)
whose span overlaps an active excursion window is refused with
`booking_refused` and a message to cancel the excursion first. Hotels are
exempt. Edge-touching spans do not overlap. Bookings that already overlap
are left alone, and edits that change none of those fields (compared by
value, since the sheet resends every field) are allowed. The booking sheet
must show the server's refusal text, not its generic save error (brief
Amendment 1). On main as PR #349 (`55c208d`).
Brief: `docs/briefs/GENIE_SPEC_42_BOOKING_OVER_WINDOW.md`.

### Move between days

A flexible activity can move to another date/time inside the trip span. The
operation preserves `node_id`, loved/outcome state, and venue identity.

Locked booking anchors cannot move through this action. Moving a flexible node
reruns SPEC-41 feasibility for the target slot and affected neighbours before
persistence. A failed move leaves the original itinerary unchanged.

Moving is not swapping:

- move changes the date/time of the same node;
- swap changes the venue in a slot;
- add introduces a new node.

Each receives its own typed event and tests.

Common field shortcuts include `later today`, `tomorrow`, and changing a meal
slot such as lunch to dinner. The server still resolves these into an explicit
target date/slot, reruns feasibility, previews the effects, and requires
confirmation. It never silently reflows the rest of the day.

## API evolution

SPEC-40 currently advertises `max_days_by_region` and rejects a range above that
catalog-derived maximum. This later phase replaces that meaning without
breaking old cached clients.

The options response should advertise separate concepts, for example:

```json
{
  "create_trip_options": {
    "max_auto_populated_days": 5,
    "trip_span_sanity_days": 90
  }
}
```

Names and the final sanity value are implementation decisions, but one field
must not represent both trip span and catalog fill capacity.

Old clients may continue to apply the old maximum. New clients use the
decoupled fields. The server accepts the wider span only after sparse-day
serialization and rendering are supported end to end.

Creation context continues to preserve the exact posted local start and end
dates. Empty days need not be stored as fake nodes; they are derived from that
inclusive span.

## Determinism

Given the same span, catalog, bookings, interests, and feasibility inputs:

- the same local dates are selected for starter content;
- the same ordered venue IDs are chosen;
- the same dates remain empty.

No model call chooses populated days, venues, or times.

## Signals and personalization

Direct add and move are high-quality preference signals because they express
what the generated plan lacked. Signal payloads use stable trip/node/venue
references and local day position, never free-text notes or booking details.

Signals may later re-rank the SPEC-41 feasible set. They cannot weaken hours,
reachability, lock, region, or trip-boundary constraints.

## Tests

- a trip longer than catalog capacity is accepted within the sanity limit;
- creation context preserves the full inclusive range;
- a ten-day range produces at most five populated dates and ten rendered date
  sections;
- first and last dates are populated when at least two feasible starter days
  exist;
- distribution is deterministic for the same inputs;
- unpopulated dates contain no synthetic nodes and render `Add activity`;
- a node dated before the span start or after the span end renders as a card
  under its own date, and no empty dates are invented outside the span;
- insufficient content leaves additional days empty rather than returning
  `over_capacity`;
- direct add searches and applies against the selected local date and slot;
- no-fit direct add returns a typed refusal and leaves storage unchanged;
- moving preserves `node_id`, venue identity, loved state, and outcome;
- moving a locked booking is refused before persistence;
- a failed feasibility check leaves the source node unchanged;
- old cached options and trips still deserialize;
- create, add, and move do not require an LLM.

## Acceptance

- [ ] Trip span and auto-populated-day capacity are separate API concepts
- [ ] A valid long trip is not rejected because the catalog fills only five days
- [ ] Destination cards and the date picker show no catalog-derived day maximum
- [ ] Initial generation populates no more than five deterministic dates
- [ ] Every date in the inclusive span renders, including empty days
- [ ] A booking dated outside the span renders as a card (brief
      `GENIE_BOOKING_DEFAULT_TIMES_AND_OFFSPAN_CARDS.md`)
- [x] Empty days provide a direct Add activity action (`b6ddecf`, catalog path)
- [ ] Flexible activities can move across dates without changing `node_id`
- [ ] Locked bookings remain immovable
- [ ] Add and Move use SPEC-41 feasibility before persistence
- [ ] Sparse trips survive API fetch, cache, offline rendering, and restart
- [ ] Existing SPEC-40 clients and one-day create remain compatible
- [ ] Full Python and Flutter suites are green from `origin/main`

## Amendment 2026-11-24: plain stops on non-empty days

Owner decision (2026-11-24, from SPEC-58 slice 1a, PR #375): a trip-private
plain stop with no coordinates (`venue_id` null, `place_source`
`trip_private`) may land on a day that already has other stops. Today it is
refused `reachability` on any such day, because the neighbour walk cannot be
measured. The owner chose to allow it.

Rules:

1. A plain stop is placed at the later of its slot floor and the previous
   stop's end. No walking term is added. Time overlap with any existing stop
   still refuses `reachability` (overlap is time, not travel).
2. A plain stop before a locked booking fits only if its end is no later
   than the lock's start. No walk to the lock is checked.
3. No travel check is made for a plain stop. The UI labels it "Not in our
   catalog, travel time not checked" (Flutter slice, not in this amendment).
4. A catalog stop, or any stop with coordinates, whose walk leg touches a
   coordinate-less stop stays refused (`reachability`). An unknown walk is a
   refusal, never a pass. This is the existing fail-closed rule.
   What Now is advisory: it keeps labelled unknown-walk candidates and never
   claims they fit (brief Amendment 1, A1.1).
5. No code path may raise on a missing coordinate. A call site with an
   unknown leg refuses or omits the candidate. Walking helpers keep raising
   for direct misuse; callers must guard.
6. No schema, field, endpoint or dependency change. Plain stops are
   identified by existing fields.
7. A time-window plain add (`time_window`) is unchanged by this amendment.

Consequence for SPEC-58 import: a catalog item that follows a plain item in
the same batch is refused `reachability`; a plain item may follow a plain item.

## Amendment 2026-11-29: Add activity on every day

Owner phone test (2026-11-29): only one activity could be added to a day.
Cause: the Add activity action exists only on an empty day, so after the first
add (or on a day that holds only a multi-night hotel) there is no way to add
another. The server already accepts an add on a day with stops when the slot is
free. Decision (owner, option A): every day section gets a trailing Add
activity row, and the Add sheet marks the slots already taken (Morning, Lunch,
Afternoon, Dinner; one flexible stop per slot, so up to four a day plus
bookings). Flutter only, no migration. Several stops in the same slot is
parked: it would change the slot rules of SPEC-41 and needs its own design
and a Cloud Run redeploy. Brief: `docs/briefs/GENIE_ADD_ACTIVITY_ANY_DAY.md`.

Status: BUILT, PR #429 (`3bccf1e`), client only.
Limitation: a day with all four slots taken cannot take a "No fixed time"
window add from the Add sheet, because that path starts from a slot choice;
the traveller moves or skips a stop first.

## Explicit non-goals

- filling every day with four activities;
- unlimited unvalidated payload size;
- moving locked bookings;
- offline structural replanning; the later SPEC-02 command outbox may defer an
  explicit Add/Move to the server but does not solve locally;
- free-text itinerary generation;
- similar-trip inspiration;
- collaborative planning;
- transport or hotel import redesign.
