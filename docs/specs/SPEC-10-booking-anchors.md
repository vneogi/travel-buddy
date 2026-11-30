# SPEC-10: Manual Booking Anchors

> Amended by SPEC-55 (transfer between destinations), 2026-11-16.

> Status: PARTIAL. Create/edit/delete on main (PR #20, PR #37). Provider-aware
> paste on main (`fc6926b`). Flight cutoff and hotel origin/return on main
> (`e7a0457`). Destination-local booking wall times on main (`933c705`, from
> `1cd7c6a`). `pack_day` flight/hotel wiring, multi-night UI, dual check-in/
> checkout display, hotel geocode, and server-side document consent remain.
>
> Resequenced to follow SPEC-16. A booking anchor is a locked node. Once nodes
> are rows rather than keys inside a JSON blob, this spec is a few columns and a
> scheduler rule; built against the blob first, it gets built twice.
>
> No migration number is claimed here. Numbers are taken at implementation time,
> because pre-allocating them turns a change of priority into a renumbering
> exercise.

## Goal

Let the user record bookings (flight, hotel, train, tour) as immovable anchors,
so the engine plans around the trip that actually exists. Unlocks "early flight
tomorrow, take a cab back" and "best food near your hotel".

## Design: import is the primary path, manual entry is the floor

An earlier draft of this spec treated manual entry as first-class and import as a
later luxury. That is backwards. Four fields per booking, times half a dozen
bookings, lands on the user at the moment they are busiest, and a trip whose
anchors are half-entered is worse than one with none because the scheduler
plans confidently around a false picture.

So the order is:

1. **Forwarded confirmation email.** The majority of bookings made online arrive
   as structured-enough email. This is the highest-yield path.
2. **PDF or screenshot.** Covers app-only bookings and printouts.
3. **Manual entry.** Four fields: booking type, date and time, place, plus
   optional code and notes. This is the floor, not the aspiration, and it must
   stay because target markets genuinely have unparseable bookings -- paper
   tickets, Lao-language SMS, a photo of a hotel voucher.

Every import path must degrade into manual entry with the fields it managed to
extract pre-filled, never fail closed.

**Direct platform APIs do not solve this.** Booking.com, Trip.com and their peers
expose affiliate and inventory APIs, which exist so you can sell their stock.
They are not "read this user's reservations" APIs. Integrating them is a revenue
decision, not an import mechanism, and conflating the two has already cost one
round of discussion. Record it here so it is not re-proposed.

## Extraction runs on the device wherever it can

A boarding pass, a hotel voucher and a train ticket are the most sensitive
documents this app will ever handle. They carry names, codes and sometimes card
or passport fragments, which is why the privacy rules below exist at all. So the
preferred implementation of the email, PDF and screenshot paths is extraction on
the device, with only the derived anchor fields leaving it.

This is not aspirational. Shots Studio, an open-source Flutter app, already turns
a folder of screenshots into a structured archive using a small on-device model,
and this is an easier task than that one: a short document, a fixed vocabulary,
and a handful of fields to find.

Where on-device extraction is not viable, because the device is old or the format
defeats the local model, server-side extraction requires explicit per-import
consent, the document is deleted as soon as the fields are extracted, and it is
never retained as training data. `import_source` records which path ran, not the
document it read.

This is the SPEC-15 rule applied to a higher-stakes document: keep the raw thing
on the device, sync only what was derived from it.

## Data model: reuse the node

A booking is a locked node with extra metadata:

| Field | Type | Default |
|---|---|---|
| node_kind | enum | activity |
| booking_type | enum/null | null |
| confirmation_code | string/null | null |
| booking_notes | string/null | null |
| import_source | enum/null | null |

All fields MUST have defaults, for the deserialization reason that bit UserTier.
`import_source` records which path produced the booking (`email`, `pdf`,
`screenshot`, `manual`), because an anchor extracted by a parser deserves less
trust than one a human typed, and the scheduler should be able to tell.

## Privacy: confirmation_code

- Never log `confirmation_code`.
- Prefer client-side only. The scheduler needs time and place, not the code.
- Do not collect passenger names. The app stays free of that class of PII.
- An imported email may contain far more than the booking. Extract the four
  fields and discard the rest; do not retain the source document.

## Scheduler behaviours

1. Hard time constraint: a 07:00 flight means nothing scheduled after roughly
   04:30 the night before.
2. Hotel as daily geographic anchor, for morning departure and evening return.
3. Flex buffers, 30 to 45 minutes ahead of tours, for transit.
4. Multi-city transitions. A train changes `geo_region` mid-trip, which argues
   for region being a property of the node rather than the trip.

## Signal: booking_added

Registry entry in `models/signal_types.py` plus the migration that seeds
`signal_type`, in the same commit, or the drift guard fails (R5). `value_json`
carries `{booking_type, import_source}` -- never the code, never a place name
that could identify an individual reservation.

## Tests

- A booking node is never moved by `reschedule_and_validate`
- A flight truncates the preceding evening
- A trip serialised before this spec still deserializes -- the important one
- `confirmation_code` appears in no log line, asserted by grep over captured logs
- A hotel affects first and last node times for each day it covers
- Each import path yields a booking whose `import_source` is set correctly
- A malformed import degrades to a partly filled manual form rather than raising
- The on-device path extracts a booking with no network call, asserted by failing
  the test if the import opens a socket
- The server-side fallback refuses to run without recorded consent

## Acceptance

- [x] node_kind, booking_type, confirmation_code, booking_notes, import_source on
      the node, all defaulted
- [x] Old trip JSON loads, with a test that proves it
- [x] Booking nodes locked and unmovable
- [x] Flight constrains the preceding evening; hotel acts as a daily anchor
      (scheduler + swap on main `e7a0457`; `pack_day` still deferred)
- [x] `confirmation_code` absent from schedule warnings and add_booking logs
      (tests on that merge; planning agent did not re-run pytest)
- [x] `booking_added` in the registry and migration 0021; drift guard green
- [x] Text paste plus manual entry shipped end to end, degrading to manual entry
- [x] Text extraction runs on the device, proven by the no-network test
- [ ] Server-side fallback gated on per-import consent, deleting the document once
      the fields are out
- [x] UI: entry form plus visually distinct locked booking nodes
- [x] Create-slice suite green from `origin/main`
- [x] Existing booking can be reopened and edited without changing `node_id`
- [x] Existing booking can be deleted after explicit confirmation
- [x] Edit/delete never consume reroute quota or route reservation data to an LLM

## Remainder: provider-aware booking paste

Status: IMPLEMENTED on main (`fc6926b`). This is text paste, not SPEC-39
PDF/OCR. Flutter display of found/missing fields is UNVERIFIED without the
Windows SDK.

The on-device parser now has Booking.com and Agoda adapters plus a generic
labelled-field fallback. Unknown providers degrade to the generic parser and
then the manual floor. This remains text paste, not SPEC-39 PDF/OCR.

### Provider and fallback model

Start with a closed adapter registry:

- `booking_com`;
- `agoda`;
- generic labelled-field fallback.

Adding a provider adds an adapter and redacted fixtures; it does not rewrite the
generic parser. Provider detection is a hint, not permission to invent fields.
Unknown providers always degrade to the generic parser and then the manual
floor.

Airbnb and Expedia are the next named hotel-provider adapters after field
evidence supplies redacted fixtures. They are not aliases for Agoda or
Booking.com, and they are not claimed supported by the first slice. Existing
flight-format parsing remains independently regression-tested; hotel hardening
must not broaden a flight rule until it starts consuming hotel footer text.

Normalize Unicode, whitespace, forwarded-email prefixes, label separators, and
common date/time forms before extraction. Label aliases include `check-in`,
`check in`, `arrival`, `check-out`, `checkout`, `departure`, `booking ID`,
`confirmation`, and separators such as colon, number sign, equals, and `is`.

### Partial extraction is a valid result

Extraction returns a quality for each field:

- `full`: a provider or labelled rule found an unambiguous value;
- `partial`: a plausible value requires user confirmation;
- `unknown`: the source did not contain the field.

These are internal parser qualities, not percentages shown to the traveller.
The UI pre-fills full and partial values, marks what was found, and leaves
unknown fields empty. It must say which hotel fields are still needed and may
ask the traveller to paste the section containing the property and dates.

A footer containing only a booking ID can fill the code. It cannot produce a
hotel name, check-in, or check-out. The parser never promotes a footer,
self-service sentence, greeting, passenger name, or ID-bearing sentence into
`venue_name`.

The booking type does not silently remain Flight when the paste was not
classified. A parse with no useful fields does not claim an email import
succeeded.

### Privacy and observability

This slice remains on-device and makes zero network calls. Raw paste never
enters logs, analytics, signals, booking notes, or model prompts. Redacted test
fixtures contain no live confirmation code, passenger name, address, payment
detail, or account link.

`import_source` continues to describe the transport (`email`, `pdf`,
`screenshot`, `manual`). If provider identity is persisted or measured, it uses
a separate non-PII `import_provider`; it is not encoded into
`import_source`.

Telemetry may record provider class, full/partial/unknown outcome, and a bitmask
of fields filled. It never records the extracted values or source text.

### Redacted corpus and release measurement

Maintain a committed, sanitized golden corpus grouped by provider and source
shape. Every fixture declares the expected booking type and expected value or
explicit absence for each output field. Sanitization replaces all live names,
codes, addresses, links, payment details, and account identifiers while
preserving layout and labels needed by the parser.

Report exact-match results per field and provider, including:

- correct value;
- honest missing field;
- wrong value;
- wrong booking type;
- parser exception.

The release gate is zero wrong synthetic values and zero exceptions across the
golden corpus. A supported provider may still return an honest partial result
when the source omits a field. Adding corpus volume cannot be replaced by one
large end-to-end success percentage because a false hotel name is materially
worse than an unfilled optional field.

### Provider-aware tests and acceptance

Landed on main with `fc6926b`. Tick marks record that implementation, not a
new pytest run by the planning agent.

- [x] Existing Booking.com fixture still extracts type, venue, check-in,
      check-out, and region
- [x] At least one redacted Agoda confirmation extracts the same available
      fields
- [x] An Agoda footer-only fixture produces an honest partial result
- [x] `booking ID is VALUE` extracts the code without swallowing punctuation
- [x] Unknown provider and malformed text never throw
- [x] Missing name or dates remain empty rather than receiving defaults
- [x] A footer or booking ID sentence never becomes `venue_name`
- [x] The UI displays found and missing fields before save (code on main;
      Flutter UNVERIFIED)
- [x] Provider adapters and the generic fallback share one normalized output
      contract
- [x] Sanitized corpus reports exact-match outcomes per field and provider
- [x] Golden corpus contains zero invented values and zero parser exceptions
- [x] Extraction opens no socket
- [x] Raw text and confirmation code are absent from logs and signals

### Field perfection and future import channels

The Sep 18 old-APK field session did not extract useful fields from the owner's
real Agoda email or pasted PDF text. Synthetic/redacted fixtures prove parser
behavior, not sufficient real-world recall. Keep paste available as a
best-effort assist, but do not present Agoda or PDF text paste as perfected
until a consented, sanitized corpus of real layouts passes per-field review.

Future hardening should proceed in this order:

1. collect owner-supplied, redacted examples from Agoda, Booking.com, Trip.com,
   Airbnb, Expedia, airlines, rail, and tours;
2. preserve layout during share/import instead of relying only on flattened
   clipboard text;
3. add native PDF/screenshot share intake and on-device OCR under SPEC-39;
4. consider a forwarding address only after SPEC-43 defines sender
   authentication, consent, regional processing, retention/deletion, abuse
   controls, and confirmation-code redaction.

A forwarding mailbox is an ingestion service, not a shortcut around privacy.
It must extract into the same typed booking draft, show every field for human
confirmation, retain no raw message beyond the declared processing window, and
never let an LLM persist an anchor without HITL.

## Remainder: pack_day flight and hotel constraints

Deferred. Scheduler `reschedule_and_validate` and swap `_is_swap_reachable`
on main (`e7a0457`) enforce the 150-minute pre-flight cutoff and hotel
morning origin / 21:00 local return. `pack_day` does not take bookings;
create/corridor still pack as if no hotel origin and no next-morning flight.
Do not describe SPEC-10 as complete while this is true.

When `pack_day` is wired, it must occupy SPEC-41 remaining slots from the
booking plus buffer, not place four earliest-fit city stops on an arrival or
departure day. A 15:00 inter-city arrival plus hotel check-in leaves evening
plus dinner. An early-evening landing leaves dinner only. A whole-day booked
tour leaves dinner only. Conservative defaults apply until HITL intent restores
a remaining slot.

## Decision: default hotel times (owner, 2026-11-21)

Phone test: the booking sheet defaulted check-in and check-out to the phone
clock (about 02:00), because the time picker started from "now". The owner
does not want a clock picker for hotels yet.

- A hotel check-in is the chosen date at 12:00 and a hotel check-out is the
  chosen date at 11:00, as destination-local wall time (same convention as
  above). The sheet shows the two dates only; no time picker opens for a
  hotel.
- A new hotel defaults to check-in at 12:00 on the starting date and
  check-out at 11:00 on the next day.
- Editing an existing hotel keeps its stored times until the traveller picks
  a new date for that endpoint; the new date then gets the default time.
- A pasted confirmation that carries explicit times keeps those times. The
  defaults apply to manual entry only.
- Non-hotel bookings (flight, train, tour) keep the date and time picker,
  because the time matters for the day. A new one starts at 12:00 on the
  default date, not at the current clock time.
- Default date: a new booking opens the calendar on the trip's first day
  (selected), in the trip's month, not on today. The traveller can pick any
  other day. First day = the creation start date, else the earliest corridor
  segment start, else the earliest node's destination-local date, else
  tomorrow.
- Editing a booking shows and saves destination-local wall time, the same
  time the card shows. The Edit sheet must not show UTC clock times (phone
  test: card 25 Dec 02:02, Edit sheet 24/12 23:02).
- Early check-in and late check-out are not modelled. A hotel that allows a
  different time is a later field, not this slice.

## Remainder: stay interval semantics and post-arrival intent

Naive booking ISO without an offset is destination-local wall time on main
(`933c705`). Owner Windows: Oct 2 18:02 Vientiane hotel rendered 18:02 on 2 Oct,
not 01:02 on 3 Oct. Dual timestamps, checkout visibility, and hotel geocode
remain.

Hotel geocode decision (owner, 2026-11-21 and 2026-11-22): catalog and
bundled data only, no geocoding on save. A title-only hotel edit keeps
supplied coordinates (PR #320, `ff8334c`). The venue catalog has no lodging
rows, so real hotels get coordinates from a small offline lodging-pin file
(exact name, region, owner long-press coordinates), never from venue rows.
That slice is parked until the final December bookings exist. A places-API
lookup is a later explicit action in the booking sheet only (`UX_BACKLOG.md`).

A hotel is an interval with named check-in and check-out, even if the current
compatibility model stores it as one node plus duration. The UI shows both
values and renders coverage on every local date without duplicating the
booking identity. Editing either endpoint recomputes covered dates, morning
origin, evening return, and affected flexible nodes.

Bookings define what is possible, not what the traveller wants immediately
afterward. Remaining SPEC-41 slots are computed first from booking time plus
buffer and hotel check-in. Intent may only choose among slots that remain:

- after arrival: rest/check in, keep the time open, or use remaining evening
  slots (show plus dinner, or dinner only);
- before departure/check-out: pack/transfer buffer, keep the time open, or
  allow a remaining hotel-near morning slot;
- the conservative default is the lighter remaining set until the traveller
  confirms more;
- all flexible nodes affected by the choice are proposed as one reviewed
  reflow and persist only after HITL confirmation.

Acceptance for this remainder includes:

- destination-local check-in and check-out round-trip without a UTC day shift;
- both endpoints are visible and editable;
- a stay appears across all covered local dates with one stable booking ID;
- add/edit/delete recomputes affected hotel constraints before persistence;
- the traveller can choose recovery/departure intent and preview the reflow;
- dismissing the proposal leaves the itinerary unchanged.

### Slice 1 (HITL reflow; Genie brief 2026-11-21)

Create-then-book: after a persisted `add_booking` or a schedule-changing
`edit_booking`, if any flexible node on an affected local day sits in a
slot outside the conservative remaining set, return a closed
`booking_reflow` proposal. Persist skipped flexible nodes only on
`confirm_booking_reflow`. Dismiss is no event. Thin existing nodes only;
do not call `pack_day` or invent venues. Booking save stays immediate.
Brief: `docs/briefs/GENIE_SPEC_10_BOOKING_HITL_REFLOW.md`.

### Amendment 2026-11-29: move to the next day

Owner decision (2026-11-29). The reflow proposal gains a fifth intent,
`move_next_day`. Extra flexible nodes move to the same slot on the next trip
day instead of being skipped. If that slot is taken, the holder moves one day
later in the same slot, and so on until a free slot (an automatic reorder,
like swap). Every step reuses `apply_move` predicates. A node whose chain
fails, passes the trip end, or crosses a city is skipped as before and its
chain does not move. The intent is offered only when a following same-city
trip day exists, and is then the default. Still HITL: the sheet shows every
move and skip; confirm sends the expected plan and the server refuses with
409 if the plan changed. No slot changes, no new venues, no earlier days.
Brief: `docs/briefs/GENIE_SPEC10_MOVE_NEXT_DAY.md`.

Status: BUILT, PR #414 (`77e45f4`), hosted on `travel-buddy-00021-tqx`.
Owner approved one test extension (M8, option A): in
`tests/test_spec10_booking_hitl_reflow.py` the expected values that depend on
the new default changed. `move_next_day` is now first in `intents` and the
default whenever a following same-city day exists, and the proposal gains the
`move_plan` key. No other existing expected value changed.

Known limitation (brief as written): a chain can move a stop into a next-day
slot that the same booking squeezes, for example a hotel check-out day right
after its check-in day. In a fully packed trip such chains run past the trip
end and fall back to skip. Not fixed; revisit if a phone test shows it.

### Amendment 2026-11-29: ferry booking type

Owner decision (2026-11-29). A fifth booking type `ferry`, a travel anchor that
behaves like `train` everywhere `train` is treated as travel (reflow, day
slots, Arrival armor hub). No migration: `booking_type` is free text, and the
normalised `node_type` column stores a ferry as `train` (its closed list is
`activity`, `flight`, `hotel`, `train`, `rest`, `transit`). Existing trips keep
working: bookings saved as `train` stay `train` (including the Stone Town
ferry hub, which lists both types), and the traveller can change the type with
the existing edit path. Default duration 120 minutes, same as `train`, a
starting value the traveller can change. No fares, routes or operators. Brief:
`docs/briefs/GENIE_FERRY_BOOKING_TYPE.md`.

Status: BUILT, PR #433 (`9ae1be2`), hosted on `travel-buddy-00022-pxb`.

## Remainder: edit and delete existing bookings

This is a separate structural-mutation slice after SPEC-31. Date grouping and
booking mutation share a screen but not a failure model; mixing them makes
locked-node and privacy review harder.

### API

Keep `POST /trip/event`. Add:

```text
edit_booking
delete_booking
```

Both require `target_node_id`. The target must exist and have
`node_kind == "booking"`; otherwise return a typed 404/409 rather than mutating
an activity.

Do not reuse `add_booking`: it creates a new `node_id`. Do not reuse
`cancel_activity`: locked cancel correctly refuses and skip-in-place is not
deletion.

Edit/delete are structural events but are not reroutes:

- no daily reroute quota,
- no heavy-model route,
- canned deterministic response,
- no trip-state dump to an LLM.

### Edit

Patch only the booking fields supplied by the client. Preserve:

- `node_id`,
- `node_kind == "booking"`,
- `is_locked == true`,
- fields omitted from the patch.

If start or duration changes, reinsert the same node into chronological order
and run `reschedule_and_validate`. A hotel remains a background anchor. Return
hard-conflict warnings through the existing response shape.

The edit form reuses AddBookingSheet in an explicit edit mode, prefilled from
the target node. It must allow an already-started booking date to remain
selected; the create form may continue to prevent accidental past dates.

### Delete

Delete removes the booking node, then reschedules the remaining itinerary. It
does not mark the node skipped and does not call locked cancel.

The client names the booking in an explicit destructive confirmation. Dismiss
and Keep make zero event calls. Confirm sends exactly one `delete_booking` for
the displayed `node_id`.

### Privacy and signals

No lifecycle signal is required for this bounded slice. If later added, it must
carry only booking type and import source, with Python registry and a migration
in one commit. It must never include confirmation code, notes, place name, or
raw source text.

No log, model prompt, or error detail may contain `confirmation_code`.

### Tests

- edit preserves `node_id` and lock,
- omitted fields survive a partial edit,
- time edit reorders the same node,
- hotel edit remains a background anchor,
- delete removes rather than skips,
- non-booking target refuses,
- missing target refuses,
- edit/delete do not consume reroute quota,
- router classifies both deterministic/light and never invokes the LLM,
- confirmation code is absent from logs and model input,
- edit form prefills all current fields,
- delete Keep/dismiss makes zero calls; confirm sends the displayed node ID,
- SPEC-30 locked outcome behavior remains unchanged.

### Explicitly out

- `trip_stay`,
- check-in/check-out columns,
- multi-night UI redesign,
- `day_index`,
- date grouping,
- Laos creation,
- PDF/screenshot/email-provider ingestion.
- MCP Gmail or calendar ingest. If that connector lands later, it is a
  SPEC-10/SPEC-43 ingest path that emits the same structured booking
  fields. It is not an agent tool for the solver, maps, or Ask.
