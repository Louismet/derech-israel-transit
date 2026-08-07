# Derech build specification

## Mission

Build Israel's clearest public-transport navigator and its most defensible passenger-verified service record. Cover buses, Israel Railways, operational light rail, and walking nationwide. Official data forms the automatic baseline; passengers add evidence that official feeds cannot reliably capture.

## Problems we solve

| Passenger problem | Product response | Release gate |
| --- | --- | --- |
| Scheduled and live times look alike | Evidence badge, source, signal age, and feed-health notice on every arrival | No `LIVE` state without a fresh official observation |
| Ghost services disappear without explanation | Persist every scheduled journey-point, official observations, reports, and resolved outcome | Reliability page reports sample size and unknown outcomes |
| Route suggestions ignore reliability | Rank by time, walking, transfers, and validated connection risk | Reliability never modifies routes before shadow validation |
| Missed transfers strand passengers | Conservative transfer slack, live progress, and rerouting | No itinerary below computed walking time plus safety buffer |
| Crowdsourced reports can be manipulated | Proximity/time validation, independent confirmation, attestation, reputation, and expiry | One user cannot create a cancellation state |
| Feed outages resemble cancellations | Monitor source health independently | Outage produces `DATA_UNAVAILABLE`, never cancellation |
| Complaints create no public record | Reproducible reliability metrics by line, operator, hour, and area | Every metric traces to evidence records |
| Location collection creates privacy risk | Process navigation/report location ephemerally; retain only proximity bucket | No exact passenger coordinates in storage |

## Evidence states

- `LIVE`: fresh Ministry/operator observation linked to the scheduled journey.
- `CONFIRMED`: independent nearby passenger evidence confirms arrival.
- `SCHEDULED_ONLY`: timetable record with no fresh live observation.
- `HIGHER_RISK`: calibrated historical model indicates elevated risk; it is not a cancellation.
- `LIKELY_NOT_ARRIVING`: fresh healthy-feed context plus strong independent evidence; model alone is insufficient.
- `DATA_UNAVAILABLE`: source is stale, unhealthy, missing, or unsupported.
- `LEARNING`: the line/mode has insufficient validated history.

## Core experience

The first public release is Hebrew-only with RTL layout. English and Arabic remain a later expansion phase so launch quality, safety language, accessibility labels, and incident reporting use one fully reviewed language. Raw backend or provider errors are never rendered directly: reviewed Hebrew server messages may pass through, while technical, English, or mixed-language failures are replaced by a Hebrew status-specific explanation. Native Android and iOS builds use Google Maps; explicit Hebrew place searches use Google Places through a backend-only key and never become part of passenger-accountability history.

1. Search from current location, address, place, stop, or station for now, a chosen departure, or a required arrival time.
2. Compare recommended, fastest, fewest-transfer, least-walking, and accessible itineraries.
3. Inspect each leg's mode, direction, entrance/platform, scheduled time, live time, confidence, transfer margin, and reliability.
4. Navigate step by step with optional Hebrew foreground voice guidance plus leave, board, transfer, get-ready, get-off, and disruption alerts.
5. Report arrived, did not arrive, passed, full, wrong prediction, wrong stop/platform, route change, or accessibility problem.
6. Review line reliability, delay distribution, ghost candidates, crowding, skipped stops, and trends.
7. Save places, stops, lines, and recurring journeys. Only saved journeys receive conservative push warnings.

## Mode policy

- Bus: journey-operation probability, stop ETA, pass/full/accessibility evidence.
- Israel Railways: cancellation, station delay, platform when provided, and missed-connection probability.
- Light rail: schedule navigation everywhere; live ETA only where a supported healthy source exists; otherwise headway and passenger evidence remain explicitly non-live.
- Walking: correct entrance and transfer path, including accessible paths when known.

## Data flow

1. Version national GTFS and materialize service-date journey instances.
2. Poll authorized SIRI snapshots from the fixed-IP backend and retain source timestamps.
3. Poll the official GTFS-Realtime Service Alerts full dataset at most every five minutes, version every package, and immediately withdraw notices missing from the latest package.
4. Match observations and exact official cancellation selectors to immutable journey-point instances.
5. Accept validated passenger evidence without storing exact coordinates.
6. Resolve outcomes only after the evidence window closes.
7. Build reproducible aggregates and feature snapshots.
7. Train nationally, calibrate on future weeks, and activate predictions per line/mode only after gates pass.

Raw official responses are compressed and retained for 30 days unless licence terms require a shorter period. Normalized non-personal observations, resolved outcomes, aggregates, feature snapshots, and model audit records are retained indefinitely.

## Prediction policy

The first model is a smoothed Beta-Binomial baseline grouped by operator, route, direction, weekday, and time bucket. One failure in the previous week is one weak observation. After at least eight weeks, CatBoost operation/ETA/transfer models may enter shadow mode.

Activation requires at least 500 resolved occurrences, 95% usable source coverage, 90% label coverage, at least 95% no-show precision, under 0.5% false-positive rate, useful recall, calibrated probabilities, and at least 10% ETA improvement over the official baseline. A model never sets `CANCELLED`.

## Accountability metric contract

- `scheduled_count` contains every scheduled journey in the selected line/operator/hour group.
- `resolved_count` contains only operated, explicitly officially cancelled, and conservatively likely-not-operated outcomes. Unknown and conflicting journeys never enter the operated-rate denominator.
- `evidence_coverage_percent = resolved_count / scheduled_count`. It must appear beside every operation percentage so weak feed coverage cannot make a line look artificially good or bad.
- `observed_operation_percent = operated_count / resolved_count`. It is null when nothing was resolved.
- `likely_not_operated` requires a healthy official-feed window and one nearby non-arrival report from an attested app instance, corroboration by at least two separately pseudonymous attested app instances, no disagreement, and official-truth-eligible history for all three contributors. Reinstallation loses that history. A feed outage, an unattested crowd, a model, or one ordinary passenger action can never create it; app integrity alone is not represented as proof of three unique people.
- Actual delay uses only at-stop official observations. Predictions are measured separately and never relabelled as observed delay.
- A group stays `learning` below 30 scheduled journeys or 30% evidence coverage. Public surfaces still show the raw sample and unknown count.

## Privacy and abuse resistance

- Report eligibility: estimated distance within 250 metres and horizontal accuracy no worse than 100 metres.
- Arrival/full/passed window: ten minutes before through fifteen minutes after expected time.
- Non-arrival window: five through twenty minutes after expected time.
- Store stop/journey ID, time, accuracy, proximity bucket, and a pseudonymous actor; discard coordinates. After the bounded reputation window, unlink the actor from retained report evidence so long-term public records cannot reconstruct one device's travel history.
- Limit one report type per actor/device/journey point and rate-limit the endpoint.
- Weight reputation only after a report can be resolved against later evidence.
- Keep precise active-navigation location on device; send it ephemerally for plan/replan and redact logs.
- Persist active-trip recovery only as a device-local coordinate-free snapshot: remove geometry and step coordinates, downgrade old live evidence, and never substitute another itinerary unless the passenger explicitly requests rerouting.

## Delivery phases

1. **Foundation:** repository, contracts, GTFS/SIRI ingestion, official `TripIdToDate` journey mapping, source health, schema, fixtures.
2. **Navigator:** national route planning, nearby departures, evidence states, favourites, accessibility.
3. **Journey companion:** active trip, notifications, transfer risk, rerouting, offline snapshot.
4. **Passenger verification:** eligibility, reports, confirmations, expiry, reputation, conflict handling.
5. **Accountability:** resolved outcomes, line/operator/area metrics, sample and coverage disclosure.
6. **Prediction shadow:** baselines, feature snapshots, time-based backtests, calibration and audit.
7. **Controlled activation:** per-line quality gates, saved-journey warnings, automatic rollback.
8. **Expansion:** widgets, English and Arabic, station indoor guidance, institutional exports, authorized additional feeds.

Each phase is isolated by shared versioned contracts and feature flags. A later phase cannot weaken an earlier phase's evidence guarantees.

## Current implementation status

| Phase | State | Verified now | Still required before phase completion |
| --- | --- | --- | --- |
| 1. Foundation | In progress | Versioned national GTFS and OSM sync; atomic validation and versioning of the official `TripIdToDate.zip`; an audited OTP derivative; SIRI-SM 2.7 client and encrypted audit store; a bounded GTFS-Realtime 2.0 Service Alerts client, five-minute worker and versioned full-dataset store; exact official trip-cancellation matching; shared contracts; PostGIS schema; source-health rules; fixtures; a secret-redacting strict beta preflight that rejects a missing or mismatched SIRI trip-ID index or uninitialized Service Alerts store; and an HTTPS-only production smoke runner that binds the GTFS, trip-ID-map and Service Alerts hashes and issues receipts only after fresh authorized feeds, bus and Israel Railways observations, an exact privacy-minimal reporting-target lookup, and verified scheduled Jerusalem and Tel Aviv light rail coverage | Ministry SIRI credential, fixed IPv4 and Service Alerts URL; deploy and verify both authorized live feeds and Supabase ingestion; collect the remaining valid preflight receipts |
| 2. Navigator | In progress | Real national door-to-door routing verified for bus, Israel Railways, Jerusalem light rail, Tel Aviv light rail, and walking; up to eight OTP alternatives reduced to five distinct choices with honest recommended/fastest/fewest-transfer/least-walking labels; passenger-selected ordering; OTP walking steps shown as Hebrew turn-by-turn instructions with distance, device-only manual substep progress, coordinate-free recovery, and no false automatic GPS completion; bounded OTP 2.9 stop-call sequences for bus, Israel Railways and light rail that count stops to alighting, retain only stop ID/name/platform, collapse long lists and disclose planned order rather than vehicle position; OTP transfer slack of three minutes normally and six minutes for accessible searches in addition to transfer walking, with independent per-connection recomputation, fail-closed rejection below the safety buffer, and visible tightest/next transfer margins; a bounded 32-event current-evidence API and 30-second route-choice refresh that disclose official Service Alerts, vehicle evidence, passenger evidence and prediction evidence as separate layers without changing route ranking, explicitly retain missing evidence as unknown, and remove all current/live claims and official alerts from cached offline routes; a Hebrew nationwide disruption center backed only by a healthy current Service Alerts package, with bus/Israel Railways/light-rail filters, route/operator search, bounded privacy-minimal summaries, no-store transport, no persistent mobile cache and fail-closed offline behavior; wheelchair search with a disclosed relative accessibility score; now/depart-at/arrive-by selection with an accessible Hebrew picker, Israel DST validation and a 30-day bound; national nearby-stop and scheduled-departure index; a location-free Hebrew stop page for bus, Israel Railways and light rail with up to 12 departures, device-only favourites, 30-second refresh, alerts and evidence-separated offline-safe presentation; a location-free national route catalogue searchable by line, operator, and official route name, with bounded directions and honest learning pages before reliability evidence exists; conservative SIRI overlay behind a feature flag; walking limits; Hebrew-only explicit Google Places search with rate limiting and compliant expiry; Google route map wired for Android and iOS; explicit nearby-line selection and a source-status center that distinguishes vehicle-feed and official-alert health for bus, Israel Railways and both light-rail systems; platform-native Android/iOS tabs plus a separate accessible RTL web tab bar verified at 135% text; guarded EAS development/preview/production profiles that fail before building with missing native credentials; release UI locked to the visually verified light theme | Create/link the EAS project, add the three restricted Google keys and deployed API URL, verify live SIRI and Service Alerts matching against the authorized endpoints, build the native app, and complete on-device route/map QA |
| 3. Journey companion | In progress | Active-journey UI with exact-itinerary resume, a coordinate-free device-only snapshot that strips map/step geometry and downgrades stale live claims, no silent fallback to another route, a Hebrew continue card, a 30-second exact-event evidence panel for the current transit leg that keeps official status, prediction and passenger evidence separate, downgrades cached evidence offline, refreshes immediately after reporting and never rewrites the saved route or infers cancellation from missing data, an official current-leg journey-point link into reporting, locally restored progress, explicit finish/delete, locally persisted favourite stops/places/lines/recurring journeys, next-occurrence calculation in Israel time, recurring arrival-by semantics without false fixed-departure reminders, an opt-in coordinate-free local alert sequence for leave/board/get-ready/verified-transfer/transfer-board/get-off/planned-arrival with stay-seated and short-ride guards, cancellation on route changes, typed allowlisted notification deep links that open the exact journey/report and use an opaque device-only recurring-journey reference without coordinates, one-time launch-response consumption and malformed-link fallback, encrypted server push subscriptions, official journey validation, bounded Expo delivery backoff plus delayed receipt audit with invalid-token suppression and short token retention, six-hour device-only transit cache, explicit stale-data disclosure, offline removal of live claims, user-controlled cache deletion, opt-in Hebrew foreground voice guidance for walking, bus, Israel Railways and light rail with repeat/mute controls, no microphone and no false live-stop narration, opt-in foreground-only location companion, a two-distinct-sample 45-metre walking-turn hint gated on 50-metre accuracy with manual confirmation and no persisted coordinate, a two-sample 250-metre deviation warning, and passenger-confirmed rerouting from the current position | EAS project/device build, live push receipt verification, native voice/notification and foreground route QA and a separately approved background-location policy if product evidence justifies it |
| 4. Passenger verification | In progress | Server-verified GTFS journey and stop proximity, OTP trip/boarding-stop resolution to immutable reporting targets, a public official-data exact-target lookup that remains available after departure, fail-closed exact-target selection with no nearby-service substitution, ephemeral exact location, durable bucket-only report store, HMAC-pseudonymous device identity, duplicate/conflict blocking, rate limits, independent confirmations and expiry; privacy-minimal active-report discovery that hides the current actor and already-confirmed reports, including a no-store 32-journey batch that returns only one personalized verification candidate per journey and opens it directly from departure rows without requesting location; a short-lived aggregate evidence overlay on nearby, departure and exact-journey rows that keeps official, passenger and prediction evidence separate, confirms only supported arrivals, discloses conflicts, expires locally, disappears offline, and never turns ordinary absence/full/pass-without-stopping reports into a cancellation; Hebrew agree/disagree flow with a fresh proximity check and immediate local removal; recurring closed-window resolution; official-truth-only contributor history with one event per actor/journey, conflict reconciliation and private self-summary; independent privacy maintenance that purges short-lived abuse attempts and unlinks old actor hashes without deleting public evidence; short-lived request-bound Android Play Integrity and iPhone App Attest proofs in shadow mode; pinned Apple attestation and fraud-receipt chains with strict nonce/App ID/environment/key/signature/time validation; HMAC-only iPhone key identifiers, encrypted replace-on-refresh fraud receipts, superseded-key receipt deletion, atomic anti-replay counters, and a fail-safe DeviceCheck risk worker whose metric never changes passenger evidence; privacy-minimal hour-of-week coordination baselines with multi-signal median/MAD review gating, no stored member IDs, 30-day group-link deletion, and no automatic report/reputation action; `likely_not_operated` gated on an attested reporter, two separately pseudonymous attested agreeing app instances, no disagreement, and eligible official-truth history for all three contributors | Link and verify the Play-distributed Android app and service account; enable the Apple App ID capability, provide the DeviceCheck key, and verify development plus TestFlight builds and risk refreshes on real iPhones; collect eight production baseline weeks and validate private review precision before any intervention policy; keep the cross-platform beta in shadow until both platforms pass on-device tests; verify Supabase deployment |
| 5. Accountability | In progress | National scheduled-occurrence batches, stop-targeted SIRI health/observation joins, corroborated report joins, immutable outcome revisions, fixed KPI denominators, bounded bulk reads, idempotent recurring worker, guarded line reliability API with conservative current-versus-prior 28-day trends; a Hebrew all-directions/direction selector backed by official GTFS headsigns that recomputes both periods, sample, coverage, operation, ghosts, delay distribution, hours, weekdays and trends before display; an exhaustive at-stop timing distribution with raw counts, percentages, a separate sample receipt and learning gate; a Sunday-to-Saturday Israel-time reliability breakdown whose operation, delay, sample, coverage and learning receipts remain descriptive rather than predictive; latest-revision operator/mode rollups with sample/coverage/unknown receipts and no composite ranking; deduplicated stop/area issue patterns that retain only public GTFS direction context, never merge opposite directions, follow the same direction selector through API/cache/UI, and export direction-safe Supabase snapshots without passenger coordinates; a Hebrew national aggregate map with bounded public stop/route/operator labels and no passenger coordinates; checkpointed Supabase export tables/worker; and service-role-only aggregate coordinated-abuse review snapshots with no member identifiers | Apply the migrations and verify exports in the production Supabase project, run against authorized live history, then measure participation coverage before public ranking |
| 6. Prediction shadow | In progress | Conservative Beta-Binomial guardrail plus recency-weighted hierarchical route/direction/weekday/time model, strict future-week backtests, calibration/precision/false-positive gates, versioned local audit store and CLI; idempotent three-hour forecast worker that refreshes activated routes across 24 hours while sampling each inactive national journey once | Collect at least eight weeks of usable live labels, export audit runs, and demonstrate the quality gates on genuinely future data |
| 7. Controlled activation | In progress | Explicit per-route/mode activation from passing audits; fresh conservative lower-bound warnings shown separately from official evidence; an expandable Hebrew evidence receipt on every arrival surface with exact-pattern and route sample counts, source cutoff and model version but no misleading public probability; saved-journey warning payloads with a fresh exact-event SIRI suppression check; decision ledger; recurring KPI review; emergency false-positive circuit breaker; automatic rollback; service-role Supabase export | Collect genuinely future shadow evidence, activate only routes that pass in production, verify live-warning delivery on devices, and observe the rollback worker over a mature outcome window |
| 8. Expansion | Not started | Scope is defined | Begin only after earlier release gates pass |

Latest verified increments: Phase 2 now includes a location-free national GTFS stop search by public stop code, name and description/city, with exact-first ranking, a 20-result bound, cancellable mobile requests and direct stop-page navigation. Phase 4 exposes exact-journey Hebrew arrival/non-arrival actions from departure rows plus a detailed issue entry for full vehicles, passes without stopping, wrong predictions, stop/platform errors, route changes and accessibility problems. A separate personalized batch finds one still-actionable passenger report per visible journey and opens the selected report first for nearby verification; own, already-confirmed, expired and offline candidates fail closed, and the no-store response contains no passenger location or actor identifier. Mobile availability mirrors the server windows, all route parameters use the eight-type allowlist, and every entry defers the ephemeral proximity check until reviewed submission. The server rejects report and confirmation event times outside a two-minute receipt-time skew, and passenger-evidence mutations invalidate open stop pages, verification-candidate batches and every cached direction-specific issue-pattern query. Phase 5 now exposes alphabetical nationwide operator/mode reliability with current-versus-prior trends, fixed denominators, evidence receipts and explicit learning states without converting the result into a league table. The selected line now also shows an accessible RTL direction selector whose labels come from the most common official GTFS headsign per `direction_id`; choosing a direction filters both 28-day periods before every operation, delay, distribution, weekday, hour, coverage and trend calculation. Passenger issue patterns now follow that exact selection end to end: accepted reports retain the public official direction/headsign, opposite directions aggregate separately, API and mobile caches are direction-keyed, and the Hebrew pattern row displays its destination. The line page also shows an RTL at-stop timing distribution whose exhaustive early/on-schedule/delay buckets disclose both counts and percentages, remain in learning below their evidence gate, and are explicitly not presented as an official standard. It also exposes a seven-day Israel-time pattern whose rows disclose scheduled sample, resolved-operation percentage, official median delay, evidence coverage and learning status while warning that one failed journey cannot predict the same time next week. Phase 7 now lets passengers open every historical-risk warning to inspect the exact-pattern and route evidence counts, source cutoff and model version while preserving the separate official status and explicitly refusing to turn an advisory into a cancellation or a public probability promise.

The Hebrew [product research](docs/%D7%9E%D7%97%D7%A7%D7%A8-%D7%9E%D7%95%D7%A6%D7%A8.md) records the qualitative Moovit/Reddit evidence, the Waze-to-transit trust adaptation, the privacy-separated data model, the direct answer to single-week prediction claims, and a traceability matrix from passenger problem to feature, acceptance metric and delivery phase. It is a decision record rather than a representative population survey.

Work is accepted only against the release gate for its own phase. Prototype screens never count as proof that their production data pipeline is complete.

## External requirements

- Ministry SIRI developer credential tied to the production server's fixed IPv4.
- Ministry GTFS-Realtime Service Alerts HTTPS feed URL requested through `ptsupport@mot.gov.il`.
- Supabase project and production service role stored only on the backend.
- OpenTripPlanner host with Java and sufficient memory for the national graph.
- Google Maps Platform billing plus separate restricted server, Android, and iOS keys.
- Apple Developer and Google Play Console accounts for device attestation and external builds.
- Privacy/legal review before public collection of reports or background location.

Fare payment, QR validation, and Rav-Kav replacement are permanently out of scope.
