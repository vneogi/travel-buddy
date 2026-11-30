# SPEC-25: The Ask Anything Surface

> Amended by SPEC-53 (situation chips), 2026-11-16.

> Status: PARTIAL. Grounded trip-scoped Ask, the field-priority intents, and
> durable identity-scoped device-local threads are on main through SPEC-25
> Phase C (`7d825c0`, PR #72). Owner Windows Flutter analysis and the full
> Flutter suite passed for the merged slice. Trip-optional Ask is on main as a
> deterministic backend route (PR #333, `2da033c`) and a Home entry plus `/ask`
> screen (PR #338, `5b00b61`); its phone check waits for a hosted deploy.
> Production LLM processing, no-trip thread persistence, and the full contract
> below are not implemented.
>
> Depends on SPEC-17 for the response envelope, SPEC-18 for the discovery path,
> and SPEC-22 for how any of it is rendered. It does not depend on SPEC-18 being
> finished: the intent router can return a refusal for the discovery intent and
> still be correct.
>
> SPEC-43 security amendment: the grounded owner-only slice may be completed
> before the security foundation, but production LLM processing of personal
> trip data remains disabled until one redacting allowlist gateway, private
> cache isolation, provider/region/retention approval, and abuse budgets pass.
>
> SPEC-44 architecture amendment: Ask becomes a retrieval-first query service
> after intent classification rather than sharing structural mutation. Bounded
> conversation context, explicit preferences, behavioral features, and catalog
> claims are separate memory planes. No generic traveler-memory blob is created.
>
> 27 Sep 2026 field addendum: one entry point is not the same as one
> disposable conversation. Phase C now persists trip-scoped threads and typed
> Ask envelopes in identity-scoped device-local SQLite, with History and New
> conversation affordances. Reopened proposals are display-only. Place details
> may also show a
> small set of catalog-backed suggested questions. These suggestions must use
> deterministic retrieval or cache when facts already exist; rendering or
> reopening them never invokes a model. A free-text follow-up uses the normal
> cache, budget, grounding, and SPEC-43 egress gates.
>
> 11 Oct 2026 cross-trip field amendment: 65 Laos and 73 China Gemini turns
> showed that the primary job is a durable, broad, trip-scoped conversation,
> not a narrow place-fact box. It must remember explicit trip changes and
> completed stops; answer today/tonight, nearby food/work, etiquette,
> transport, payment, booking, and comparison questions; and convert accepted
> advice only into typed, confirmed commands. What Now and Rescue are
> structured result modes of this surface. "Broad" describes the traveller's
> input, not permission for ungrounded generation.

## Goal

One durable way in for a free-text question from anywhere in an active trip,
with bounded trip context and history, that cannot become a bypass around the
trust contract. Trip-less Ask remains a later discovery surface, not the
current priority.

## What exists today

Free text already reaches the engine, through `POST /api/v1/trip/event`, which
carries a `message` string and uses the current deterministic event router. It
also requires a `trip_id` and an `EventType`.

That single requirement is the whole problem. Every intelligent path in this
backend is reachable only through a trip, so a search box on a home screen has
nowhere to post, and a question asked while standing in front of a restaurant
before any trip exists cannot be asked at all. SPEC-18's central scenario -- I am
here, is this place worth it -- is exactly that question.

The trip-scoped composer now has deterministic retrieval over catalog, trip,
and practical-rule facts. Phase B adds the field intents `TODAY_TONIGHT`,
`NEARBY_OPTION`, `PRACTICAL_RULE`, and `COMPARE`; Phase C adds device-local
durable threads and message history. Production LLM processing, trip-less Ask,
and catalog-backed place-detail prompts remain later work. Trip-optional Ask
slice 1 (backend, deterministic, no LLM, no GPS, unique venue-name match in the
question) is on main (PR #333, `2da033c`). Slice 2, the Flutter entry, is on
main (PR #338, `5b00b61`, brief `GENIE_SPEC_25_TRIP_OPTIONAL_ASK_FLUTTER.md`).

Decisions (owner, 2026-11-22) for trip-optional Ask:

- Entry is an Ask bar on Home that opens a no-trip `/ask` screen.
- The screen's region picker lists the server's supported regions and
  defaults to the region of the most recently updated trip; with no trips
  there is no default and the user picks first.
- A trip-only question (`fallback_reason: "no_trip"`) shows "Start a trip",
  which opens `/trip/create`.
- Offline: refuse immediately, never enqueue (same as the trip chat).
- No `trip_id`, GPS, LLM, or budget enforcement on this route; messages live
  in screen state only. No-trip thread persistence is later work.

The current heavy response path can also serialize booking references, notes,
times, and coordinates from itinerary nodes. Grounding does not authorize that
transfer. SPEC-43 defines the outbound DTO and fields that may never cross the
model or embedding boundary.

## Remainder: grounded trip-scoped Ask

Fix the existing trip composer before adding trip-less Ask. This is a bounded
phase on the current `POST /api/v1/trip/event` path; it does not require the
trip-optional endpoint.

### Retrieval precedes generation

Resolve the trip region and current or next relevant node, then retrieve the
available catalog facts for that venue and question. Later sources may include
SPEC-19 claims, but this phase can use the curated venue and dish records that
already exist.

The answer is constructed from retrieved claims. Empty retrieval produces an
immediate hedge or refusal. It never gives the model a blank context and asks it
to improvise a local fact.

Natural-language query is not a second product. Route it through:

```text
free-form question
-> closed intent
-> grounded retrieval or approved provider
-> structured answer, hedge, or refusal
-> optional typed command proposal
-> explicit confirmation
```

Plan changes become structured trip events (`SWAP_NODE`, `ADD_NODE`,
`MOVE_NODE`, `ADD_BOOKING`, or their accepted equivalents) and never persist
from the Ask response body. There is no free-form tool loop and no silent
auto-reflow.

The first field-priority intents are:

- place identity and location;
- saved opening-hours context, with an explicit staleness/verification hedge;
- known dish and ingredient facts;
- what is current or next on this trip;
- today/tonight and next-step execution around locked anchors;
- nearby food, coffee/work, low-effort, indoor, and social options;
- sourced practical rules such as temple etiquette, arrival connectivity,
  transport, payment, and booking channels;
- comparison of a bounded set of grounded options;
- What Now/Rescue/Hungry requests returning a short feasible candidate set;
- out of scope.

Each intent may ship only with an authoritative retrieval source, deterministic
constraint handling where relevant, and a defined refusal or handoff. Live
opening status, prices, cash acceptance, safety, dietary suitability, and
unrecorded venue details are not inferred from model knowledge.

### Canned fallback is a named state

The response distinguishes:

- grounded deterministic answer;
- grounded model-phrased answer;
- cache hit;
- no configured key;
- retrieval miss;
- budget or breaker refusal;
- model error fallback.

The traveller need not see implementation names, but tests and observability
must distinguish these paths. A generic "check with the venue" message cannot
silently count as a grounded success.

Hosted state records only whether the model key is present and whether a safe
smoke reached the configured provider. It never records the key. A successful
provider call still does not pass acceptance unless the answer is grounded in
retrieved trip data.

### Cost controls

Apply exact public-fact cache, an approved identity/context-scoped private cache,
the separate per-identity Ask budget, and the circuit breaker before any model
call. Anonymous identities receive the lower budget. Record model, token count,
estimated cost, latency, cache status, fallback reason, region, source IDs,
prompt version, and model-policy version without logging the question or any
secret by default. Semantic similarity is not sufficient cache scope for a
private answer.

Use deterministic templates whenever retrieved data already answers the
question. A light model may classify an ambiguous intent or phrase retrieved
facts. The expensive route remains limited to a separately specified discovery
capability.

### Durable threads and suggested questions

The device-local subset landed in Phase C (`7d825c0`): travellers can retain
and reopen trip threads, keep multiple messages in a thread, start a New
conversation, and revisit rendered response envelopes without rerunning
retrieval. Broader identity, export, deletion, and retention integration still
follows SPEC-27 and SPEC-43.

The durable contract remains:

- persist the user question, rendered response envelope, source references,
  created time, and trip/place context under the owning identity;
- list recent trip threads and reopen a thread without rerunning retrieval or
  generation;
- keep multiple questions in one thread so a later follow-up has explicit,
  bounded context;
- record explicit changes to hotel, transport, party, completed stops, and
  selected alternatives in their owning typed trip records; conversation
  history may reference that state but is never its authoritative store;
- include history in SPEC-27 export, deletion, retention, and offline-clear
  behavior; never put booking references or unrestricted itinerary JSON into
  the thread record;
- cache the rendered grounded answer needed for offline revisit, while live
  follow-up refuses immediately when disconnected.

Place-detail prompts are authored intents, not open-ended generated copy.
Examples include saved hours, known dishes, address/landmark, and what follows
this stop. Show a prompt only when its required catalog fields exist. Tapping a
prompt records `ask_info`, resolves from deterministic retrieval or an existing
cache entry, and opens or continues the place thread. It does not consume a
model budget merely because it is displayed or tapped.

### Interim trust contract

Until the full SPEC-17 claim registry lands, trip-scoped Ask may return curated
catalog values with source class and a `hedge` or `defer` treatment. It cannot
assert live opening status, price, cash acceptance, or safety. The final
response type still moves toward the SPEC-17 envelope; a free prose string is
not the long-term contract.

### Grounded trip-scoped acceptance

- [ ] Key unset or provider failure returns a named fallback without a 500
- [ ] Retrieval miss returns a hedge/refusal and invokes no generation model
- [ ] A catalog-backed question cites the retrieved venue or dish source
- [ ] Laos trip context cannot produce Dubai venue content
- [ ] Repeated question and context hit cache with zero model calls
- [ ] Exhausted Ask budget invokes no model
- [ ] Cost and fallback telemetry is emitted without question text or secrets
- [ ] Offline mode answers from cache or refuses immediately; it never queues
- [ ] Hosted smoke proves key presence and one grounded answer or honest refusal
- [ ] The deterministic canned fingerprint is not accepted as grounded success
- [ ] A prior trip thread can be reopened without another model call
- [ ] Thread deletion, export, retention, and offline clear follow SPEC-27
- [ ] Suggested place questions render only for available catalog facts
- [ ] Tapping a deterministic suggestion invokes no model

## Why this is not just a text field

An open text box wired to a language model is two things at once: the most
natural interface this product could have, and an unbounded surface for both cost
and ungrounded claims. The two failure modes are worth naming before the design.

The cost one is familiar and this repo already has the machinery for it, built
around the trip path -- semantic cache, circuit breaker, reroute throttle,
asymmetric routing. None of it is reachable from a path that does not exist yet,
so it has to be wired deliberately rather than inherited.

The trust one is more dangerous because it is invisible. SPEC-17 exists so that
no fact reaches a traveller without provenance and a tier. A chat box is the
single easiest place to lose that, because a model will fluently answer "does it
take cash" and the answer will look exactly like a fact we verified. If the box
is allowed to return prose, every guarantee in SPEC-17 is optional in practice.

## Design decisions

1. **One endpoint, and the trip is optional.** A single ask endpoint takes the
   question plus a context object: trip if there is one, coarse location if
   permitted, region, locale, party. Questions asked inside a trip go through the
   same path, so there is one code path to reason about rather than two that
   drift.

2. **The intent set is closed and small.** Place question, plan change, search,
   practical or logistical question, and out of scope. Each maps onto a capability
   that already exists or is already specified -- discovery under SPEC-18, the
   existing trip event path, venue search, corpus knowledge under SPEC-19 -- and
   the router's only job is to choose. An open-ended assistant has no acceptance
   criteria and therefore can never be finished; a closed set can be tested
   exhaustively and extended deliberately.

3. **A plan change with no trip is refused with a reason, not improvised.** The
   honest answer is that there is nothing to change yet, and the useful response
   is an offer to start a trip. Inventing a trip to satisfy the request is how a
   product loses the user's model of what it is doing.

4. **Every answer is a SPEC-17 envelope. There is no prose channel.** The
   response carries values with tier and provenance, and the client renders them
   through the SPEC-22 treatments like any other fact. Where the model knows
   something we cannot source, the tier is `hedge` or `refuse` -- never `assert`.
   This is the decision that keeps the box from quietly becoming a chatbot, and
   it should be enforced by the response type rather than by review.

5. **Guardrails are applied before the model call, not around it.** Cache lookup
   first, then the per-identity budget, then the circuit breaker, and only then
   the model. A budget checked after the spend is an accounting record.

6. **The ask budget is its own budget, and anonymous gets less.** It is not the
   reroute quota; a question is not a replan and sharing a counter would make both
   meaningless. An anonymous identity is free to create in unlimited numbers, so
   it gets the smaller allowance, and signing in raises it. That is also the
   first honest reason we can give a user for making an account, which SPEC-24
   decision 2 asks for.

7. **Classification uses the cheap model; only the discovery path may reach the
   expensive one.** Most questions are answerable from data we hold. Routing
   everything to a large model because the box looks like chat is how the unit
   economics disappear.

8. **Offline, the box stays and answers what it can, immediately.** Where the
   intent resolves against cached data it is answered from cache. Where it does
   not, it says so at once. It does not queue. A question queued now and answered
   three hours later, once the user has walked away and decided, is worse than an
   immediate honest no -- and it teaches people the box is unreliable rather than
   that the network was.

9. **The classified intent is a signal; raw question text is not retained by
   default.** What somebody types unprompted can contain booking references,
   health information, another person's data, or any other secret. The closed
   intent and bounded non-text context may be recorded under the appropriate
   SPEC-43 purpose. Raw text remains in the short-lived conversation plane and
   is discarded after response unless a separately specified, explicit,
   revocable research contribution flow is approved. Any retained research text
   follows SPEC-27 export/deletion and is excluded from logs and general caches.

10. **Classification does not wait on the answer.** The routing decision is fast
    and the client can show what kind of question it thinks was asked while the
    answer resolves. A single opaque wait is the difference between an interface
    that feels alive and one people stop using on a slow connection.

11. **NLQ maps to typed commands, not an agent graph.** Classify, retrieve,
    then either a grounded `ASK_FACT` answer or a structured mutation
    proposal on the existing trip-event path. Informational Ask does not
    write itinerary rows. A mutation proposal is shown as a confirmation
    sheet; only traveller confirmation plus the deterministic event path
    persist it. SPEC-44 Phase D owns the split; this spec owns the Ask
    command.

## Tests

- The endpoint answers with no trip in context, and the same question inside a
  trip takes the same path
- Every intent in the closed set has a routing test, and an unroutable question
  returns the out-of-scope refusal rather than a best guess
- A plan-change question with no trip returns the refusal with an offer, asserted
  on the response rather than on a log line
- No response can be constructed without a tier and provenance, proven by a
  negative test rather than by inspection
- A repeated question is served from the semantic cache with no model call,
  asserted on the call count
- The budget is consumed before the model call, proven by a test where the budget
  is exhausted and the model client is asserted never to have been invoked
- An anonymous identity hits its ceiling earlier than a signed-in one
- With the network down, a cache-answerable question answers and a
  non-answerable one refuses immediately without enqueuing
- Each ask may emit a purpose-authorized closed intent signal without raw query
  text; declining optional analytics emits neither signal nor outbox row
- Raw question text expires with bounded conversation context and never enters a
  global semantic cache

## Acceptance

- [ ] Ask endpoint with trip as optional context
- [ ] Closed intent set, each intent routed to an existing capability
- [ ] NLQ classifies to a typed command; Ask never persists; mutations use HITL
- [ ] Response type structurally incapable of carrying an unsourced value
- [ ] Cache, budget and breaker all applied ahead of the model call
- [ ] Separate ask budget, lower for anonymous identities
- [ ] Cheap model classifies; expensive model reachable only via discovery
- [ ] Offline behaviour implemented as answer-or-refuse, never queue
- [ ] Purpose-authorized closed intent recorded without raw query text
- [ ] Conversation context is bounded, identity/trip scoped, short-lived, and
      covered by deletion; it cannot become an implicit traveler preference
- [ ] Suite green (R8); verified from `origin/main` (R10)

## Amendment 2026-11-30: ranking questions about places

Owner phone test (2026-11-29): "best restaurant" returned the out-of-scope
refusal, which wrongly said the box covers local food and gave no places. Decision
(owner, 2026-11-30): a question with a ranking word and a place word routes to the
catalog nearby path, tier `hedge`, and every answer opens with the caption "We do
not rank places by quality. These are places from our list for this area:". We do
not rank by quality: catalog venues carry no ratings, and an answer we cannot
source stays `hedge` or `refuse` (point 4 above). Comparison questions ("best of",
"which one") still route to COMPARE. The out-of-scope copy now says why it cannot
rank. No new data source, no Google call for ratings. Brief:
`docs/briefs/GENIE_ASK_BEST_PLACE.md`. Ratings, if ever wanted, are a separate
owner decision with a data source and a cost review.

## Amendment 2026-11-30 (b): distance from your itinerary stop

Owner decision (2026-11-30): ranking questions are sorted by straight-line
distance from an anchor the phone works out from the itinerary: the last
started stop today with stored coordinates, else the latest hotel on or before
today; before the trip, the first hotel. No anchor means the unranked answer
above. The caption says "Closest to <label>, by straight-line distance (not by
quality):". No device GPS (precise location is sensitive under SPEC-43 and the
consent screen is parked); no geocoding; the anchor is not stored or logged.
Brief: `docs/briefs/GENIE_ASK_NEAREST_FROM_STOP.md`. Ratings provisioning is
SPEC-59 (switched off). Slice 1 (unranked caption, new out-of-scope copy) is
MERGED as PR #440 (`a251e8c`). Slice 2 also routes "where is / what is the
best ..." to the catalog list, maps museum, bar and market to their catalog
categories, and refuses a ranking question whose place has no catalog
category (for example beach) instead of listing restaurants.
