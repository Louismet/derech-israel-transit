# Derech — Israeli public transport, with evidence

Derech is a Hebrew-first national public-transport navigator for buses, Israel Railways, light rail, and walking. It combines official Ministry schedules and live feeds with passenger verification, historical reliability, and conservative predictions.

Every push and pull request is checked on GitHub Actions against Python 3.11 through 3.14, the 95% backend coverage gate, mobile lint and TypeScript, all automated tests, and a production-style Expo web export. Workflow dependencies are commit-pinned and updated separately by Dependabot.

The repository currently contains:

- `apps/mobile` — Expo 57 mobile/web app.
- `packages/contracts` — shared TypeScript API contracts and evidence states.
- `services/backend` — FastAPI gateway, fixture provider, reporting rules, GTFS ingestion, and prediction foundation.
- `supabase` — Postgres/PostGIS schema and row-level security.
- `infra` — local production-shaped orchestration and OpenTripPlanner configuration.
- `docs/מחקר-מוצר.md` — מחקר משתמשים עברי, מודל Waze, מדיניות נתונים ותכנון החיזוי.
- `BUILD_SPEC.md` — product, evidence, privacy, and phased-delivery source of truth.

## Local start

```powershell
pnpm install
pnpm dev:web
```

The mobile app defaults to a complete local fixture dataset when `EXPO_PUBLIC_API_URL` is not set. This makes the product reviewable before Ministry SIRI credentials and Supabase infrastructure exist.

Every backend response carries `X-Derech-Data-Environment: official|demo`, and CORS explicitly exposes that receipt to the web build. `official` is emitted only when OTP routing is enabled and the national schedule index has a valid hash-bound build receipt with positive route, stop, and trip counts; a file with the expected name is insufficient. A configured URL is not proof: the mobile client starts in `server_unknown`, verifies `/v1/health` even when content queries are satisfied from cache, labels the source in Hebrew, and enables official/live presentation only after an exact `official` receipt. A demo, missing, or malformed receipt fails closed without silently switching to local fixtures. When the verified environment changes, persisted transit responses are purged and refetched without touching saved places, favourites, journeys, or settings.

For the backend, copy `services/backend/.env.example` to `.env`, install the Python package, and run `uvicorn transit_backend.main:app --reload`. Live Ministry ingestion remains disabled until the fixed-IP SIRI credential and the Ministry Service Alerts feed URL are supplied.

Prepare the national routing data in this order:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.feed_sync --data-dir services/backend/data
services/backend/.venv/Scripts/python.exe -m transit_backend.osm_sync --data-dir services/backend/data
services/backend/.venv/Scripts/python.exe -m transit_backend.gtfs_normalize --source services/backend/data/israel-public-transportation.zip --output-dir services/backend/data
services/backend/.venv/Scripts/python.exe -m transit_backend.schedule_index --source services/backend/data/israel-public-transportation.zip --output-dir services/backend/data
docker compose -f infra/docker-compose.yml --profile build run --rm otp-build
docker compose -f infra/docker-compose.yml up
```

The Ministry synchronizer downloads and independently validates both the static GTFS archive and `TripIdToDate.zip`; the OSM synchronizer applies the same conditional-download, hash, archive, and atomic-replacement discipline. The normalization command leaves the Ministry GTFS byte-for-byte unchanged and writes an audited OTP-compatible derivative. The schedule-index command materializes fast national nearby-stop and departure queries, including after-midnight service, and automatically imports the colocated trip-ID map. OpenTripPlanner builds the walking and transit graph from the audited derivative.

After the first build, start exactly one recurring official-feed worker with `docker compose -f infra/docker-compose.yml --profile gtfs-sync up -d gtfs-sync-worker`. Every six hours by default it conditionally refreshes GTFS and `TripIdToDate.zip`, rebuilds the national schedule index only when either official hash changed, and records one atomic Israel-service-date observation. Immutable full-SHA archives plus `gtfs-history.json` are reduced into `gtfs-history.sqlite3`, which stores compact route/stop/direction scheduled-call counts for each observed day. The worker does not rebuild the OTP graph automatically; graph promotion remains a separate controlled deployment step.

Set `OTP_ENABLED=true` only when the OTP service is available. When it is false, the API exposes fixture navigation explicitly; it never silently substitutes fixture routes after a live routing failure.

### Route alternatives and accessibility

Each OTP request asks for up to eight Pareto alternatives, removes duplicate and over-walking results, and returns at most five distinct choices. The API identifies the actual shortest-time, fewest-transfer and least-walking candidates and keeps OTP generalized cost as the recommended baseline. A passenger preference changes the order; it does not invent a different label for the same route. Historical reliability remains outside route ranking until the prediction gates pass.

Every standard OTP search requests at least three minutes of transfer slack in addition to the computed transfer walk; an accessible search requests six. The backend independently recomputes every transit-to-transit connection from the returned leg times, subtracts the transfer walk and the relevant safety buffer, and rejects an itinerary when the result is negative or cannot be reconciled with OTP's declared transfer count. Route cards expose the tightest remaining margin, and the active trip shows the next verified transfer. This is planned-route protection, not a promise that a delayed incoming vehicle will preserve the connection.

While alternatives are visible, the app requests current evidence for up to 32 exact journey points in one bounded call every 30 seconds. Route cards can therefore disclose fresh official observations, supported or disputed passenger evidence, and a separately labelled historical-risk advisory without recomputing, reordering, or silently modifying the routes. Missing or failed evidence remains unknown. When offline, every cached transit leg is downgraded and the current-evidence layer is removed before rendering, so an old planner or SIRI response cannot remain labelled live.

The reliability surface also searches the location-free national GTFS route catalogue by line number, operator, or official route name. Results disclose the operator, mode, official directions, and schedule attribution. Selecting a valid route before any accountability evidence exists returns an explicit `learning` summary with a zero sample and null metrics; the API never fills that gap with fixture reliability or treats missing evidence as poor service.

Wheelchair preference enables OTP accessibility routing and the graph precomputes both default and wheelchair transfer paths. When OTP has enough source data, the app may show its relative accessibility score with an explicit warning that incomplete GTFS/OSM accessibility data is not a guarantee. The first Hebrew release is intentionally light-theme only so every foreground/background combination can be reviewed before a separate dark palette is offered.

Android and iOS keep Expo Router's platform-native tab bars. Web uses the documented headless tab implementation so the four Hebrew destinations retain an explicit selected state, RTL order, equal 48-pixel touch targets, and no horizontal clipping at 135% text size. All platforms share one reviewed tab-copy contract and the same route-group targets.

Trip time is an explicit Hebrew choice: `עכשיו`, `יציאה בשעה`, or `הגעה עד`. Scheduled searches use an Israel-time-zone date/time picker, reject past or invalid daylight-saving wall times, and allow planning up to 30 days ahead. The chosen meaning is preserved through route results and the active trip; an in-progress reroute deliberately returns to a fresh `now` request. OTP receives `latestArrival` for arrival-by searches, and fixture alternatives obey the same constraint so the review build does not teach a false interaction.

Starting a route stores a device-only resume snapshot with the selected itinerary, Hebrew place labels, completed-leg index, and the current turn inside a walking leg. When OTP supplies walking steps, the active trip shows the current Hebrew instruction and distance on both the map and a large guidance card; the passenger advances each turn manually, so the UI never claims automatic GPS completion. The snapshot deliberately removes route geometry and every step coordinate while retaining the written instructions, and downgrades every former live/confirmed transit state to `DATA_UNAVAILABLE` (`SCHEDULED_ONLY` for walking). Reopening the app therefore restores the exact selected route and walking instruction without silently substituting the first newly available alternative or presenting old evidence as live. A fresh reroute is allowed only after the passenger explicitly supplies location and destination again.

Transit legs use OTP 2.9 `stopCalls`, not its deprecated intermediate-stop fields. The backend retains only the bounded, consecutive-deduplicated stop identifier, Hebrew name and platform, including boarding and alighting. The active trip shows how many planned stops remain to alighting and a collapsible sequence for bus, Israel Railways and light rail. This sequence is explicitly labelled as the planned route; it is not presented as the vehicle's current position.

During an active transit leg, the app separately polls the exact official journey point every 30 seconds and shows its official status, prediction advisory, and short-lived aggregate passenger evidence beneath the saved navigation instruction. The navigation plan is never silently rewritten from that evidence. Offline mode can show only a downgraded cached copy, and a failed or missing update explicitly remains unknown rather than becoming a cancellation. A successful report or confirmation invalidates both the exact-journey and nearby caches so other current views refresh immediately.

Every indexed public-transport stop also has a Hebrew detail page that opens without passenger location. It can be reached from nearby results or a device-only favourite and shows up to 12 departures across bus, Israel Railways and light rail. The page refreshes every 30 seconds and keeps timetable, live vehicle, official alert, passenger evidence and historical prediction visibly separate. Offline copies retain only the public stop and schedule and remove every current-evidence claim.

The nearby screen also searches the national public GTFS stop catalogue by stop name, city/description terms, or official stop code without sending passenger coordinates. Results are bounded to 20, ranked by exact code/name before partial matches, contain only public stop metadata, and open the same stop-detail page. The query uses cancellable React Query requests and a short public HTTP cache; production access logs still need the documented retention and redaction policy because the search term is part of the request URL.

The implementation follows OTP's [`planConnection`](https://docs.opentripplanner.org/api/dev-2.x/graphql-gtfs/queries/planConnection) pagination contract, its [`TransferPreferencesInput.slack`](https://docs.opentripplanner.org/api/dev-2.x/graphql-gtfs/types/TransferPreferencesInput) contract, and its [accessibility configuration guidance](https://docs.opentripplanner.org/en/latest/Accessibility/).

## Hebrew place search and Google maps

The launch product is Hebrew-only and RTL. Address/place search uses Google Places Text Search (New) with an explicit submit action, `he` language, `IL` region, and a bounding rectangle covering Israel. The backend requests only the fields shown by the app, rate-limits each pseudonymous device, displays the required Google Maps attribution with a Hebrew surrounding label, and deletes cached place coordinates no later than 30 days. Place IDs may be retained; passenger search history is not added to the accountability dataset. Backend failures are normalized centrally so English or technical provider text cannot leak into visible error states.

Google Maps is used for the native route map on both Android and iOS because it supplies one consistent Hebrew map/POI surface. The web build intentionally shows a non-interactive companion preview rather than exposing another browser key. Create three different restricted Google Cloud keys and enable billing:

```dotenv
# Backend secret: enable Places API (New), restrict by API and server IP.
GOOGLE_PLACE_SEARCH_ENABLED=true
GOOGLE_MAPS_SERVER_API_KEY=replace-with-server-key

# Native build variables: never reuse the server key.
# Restrict Android to il.derech.transit plus the release SHA-1 and Maps SDK for Android.
GOOGLE_MAPS_ANDROID_API_KEY=replace-with-android-key
# Restrict iOS to il.derech.transit and Maps SDK for iOS.
GOOGLE_MAPS_IOS_API_KEY=replace-with-ios-key
```

The server key belongs only in backend secrets. The Android/iOS keys are embedded by the native build and are safe only with the stated application and API restrictions. Without these credentials the fixture search and web review remain usable, while a production native map/search release stays unconfigured.

### Native device and store builds

`apps/mobile/eas.json` defines three isolated build paths: a development client for native debugging, an internally distributed preview build, and auto-incremented production binaries for TestFlight/Google Play. EAS is a paid service with free-tier limits; no cloud build or submission is triggered automatically by this repository.

Create and link the Expo project from `apps/mobile`, then configure the matching EAS `development`, `preview`, and `production` environments. Native builds fail before compilation when a required value is missing, so a broken map or push configuration cannot silently reach testers. Set these values in EAS rather than committing an `.env` file:

- `EXPO_PUBLIC_API_URL`: the deployed API URL; preview and production must use HTTPS.
- `GOOGLE_MAPS_ANDROID_API_KEY` and `GOOGLE_MAPS_IOS_API_KEY`: sensitive visibility, with the package/SHA-1 or bundle-ID restrictions above. These values are embedded in the app and are not server secrets.
- `EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER`: the public numeric project number used by Play Integrity.

EAS supplies its linked project ID during a cloud build. For local native development, copy that public UUID into `EXPO_PUBLIC_EAS_PROJECT_ID`. App Attest is enabled automatically in the development environment for development/preview builds and in production for TestFlight/App Store builds. Build from `apps/mobile` with `npx eas-cli@latest build --profile development`, `--profile preview`, or `--profile production`; do not submit until the corresponding real-device integrity, maps, notifications, and Hebrew RTL checks pass.

### Beta release preflight

Run the fail-closed readiness check before creating a beta build:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.release_readiness `
  --backend-env-file services/backend/.env `
  --mobile-env-file apps/mobile/.env.production `
  --evidence docs/release-evidence.local.json `
  --strict
```

The command reports only named checks and Hebrew remediation text; it never includes environment values, keys, tokens, or file contents in text or JSON output. It verifies production-only origins, national GTFS, the official SIRI trip-ID map and an index built from that exact map, OTP/SIRI, a populated official Service Alerts store, both device-integrity platforms in `shadow`, reporting, App Attest risk monitoring, coordinated-abuse monitoring, accountability/Supabase, push encryption, Google Places, separation of private keys, and the mobile EAS/Maps/API configuration.

Configuration alone is not enough. Strict mode also requires fresh external receipts for the authorized SIRI feed and the official Service Alerts feed, applied Supabase migrations, the national OTP graph, Google key restrictions, a Play-distributed Android device test, a TestFlight iPhone test, and privacy/legal review. Copy [the evidence example](docs/release-evidence.example.json) to the ignored `docs/release-evidence.local.json` and replace it with real non-secret run or ticket references. Missing, expired, future-dated, malformed, or query-bearing references do not pass. Do not put credentials or raw passenger data in an evidence file.

After the production API is deployed, generate the SIRI, Service Alerts, and national OTP receipts from live evidence instead of writing them by hand:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.deployment_smoke `
  --base-url https://api.example.org `
  --output docs/release-evidence.local.json
```

The smoke runner accepts HTTPS URLs without embedded credentials and requires every successful API response to carry the exact `X-Derech-Data-Environment: official` receipt. A missing, demo, or malformed receipt fails before release evidence can be written. It also verifies a fresh production health response with fixture mode off, checks a recent national GTFS containing bus, rail and light-rail route types, and requires a fresh official trip-ID map that is actually embedded in the active schedule index. It confirms the declared source capabilities for buses, Israel Railways, Jerusalem light rail and Tel Aviv light rail and probes static public transport hubs. It writes `siri_authorized_live` only after finding fresh `live` SIRI observations for both a bus and an Israel Railways journey and resolving one observed journey through the exact reporting-target endpoint. It writes `service_alerts_authorized_feed` only after the separately monitored GTFS-Realtime package is healthy, fresh, version 2.0, a full dataset, and operating under the Ministry's five-minute rate limit. Zero current alerts is valid. It writes `otp_national_graph` only after the deployed API returns healthy, schedule-mapped routes for walking in Tel Aviv, a bus in Be'er Sheva, Israel Railways between Tel Aviv and Haifa, Jerusalem light rail, and Tel Aviv light rail on a future Israeli service morning. The three receipts share one run identifier and bind the same GTFS and trip-ID-map hashes, so a hand-written or mixed-deployment receipt cannot open the release gate. The exact-journey response must contain no passenger, actor, accuracy, proximity-bucket or distance field. Light rail may remain honestly `unsupported` for vehicle live data while scheduled routing and the common official alert feed are healthy. If a check fails, the existing evidence file is not modified. Use additional `--probe "name,latitude,longitude,radius"` values when service patterns require different public hubs; never use a passenger's location.

After applying every Supabase migration, generate its machine receipt from the backend-only service role instead of marking the gate manually:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.supabase_smoke `
  --backend-env-file services/backend/.env `
  --output docs/release-evidence.local.json
```

The Supabase smoke checks the exact columns used by accountability, prediction, activation and private coordination exports. It then writes and reads a non-personal private receipt, removes expired receipts, and stores only hashes of the schema contract, project URL and write identifier in release evidence. The service-role key is read from the backend environment, never accepted as a command-line argument, response bodies are never echoed on failure, and the release gate rejects receipts from another project or schema version.

After creating the three production Google keys, enable the [API Keys API](https://docs.cloud.google.com/api-keys/docs/reference/rest/v2/projects.locations.keys). Prefer a custom audit role containing only `apikeys.keys.lookup` and `apikeys.keys.get`; the broader predefined `roles/serviceusage.apiKeysViewer` also works when a custom role is unavailable. Then verify the exact keys loaded by the backend and native build environments:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.google_key_smoke `
  --backend-env-file services/backend/.env `
  --mobile-env-file apps/mobile/.env.production `
  --android-sha1 AA:BB:CC:DD:EE:FF:00:11:22:33:44:55:66:77:88:99:AA:BB:CC:DD `
  --server-ip 1.2.3.4 `
  --output docs/release-evidence.local.json
```

Use the real Google Play release-certificate SHA-1 and the backend's fixed public IPv4 address. The runner uses Application Default Credentials or the backend's `GOOGLE_APPLICATION_CREDENTIALS` file only to read API-key metadata. In line with [Google Maps Platform's key-security guidance](https://developers.google.com/maps/api-security-best-practices), it requires three distinct standard keys in one project: Android must allow only `il.derech.transit` plus that certificate and Maps SDK for Android; iOS must allow only the same bundle ID and Maps SDK for iOS; the server key must allow only the fixed `/32` address and Places API (New). The receipt contains hashes of the project, key resources, certificate, IP and restrictions—never a key string, access token, raw credential, or response body.

## Ministry SIRI live data

The live gateway implements the Ministry's SIRI-SM 2.7 SOAP/XML contract for buses and Israel Railways. It batches nearby stops, caches each stop briefly, enforces the Ministry's one-request-per-second limit, records source health separately, and only upgrades a scheduled journey to `live` when a fresh observation can be conservatively matched. For buses, SIRI's `DatedVehicleJourneyRef` is resolved through the Ministry's `TripIdToDate.txt` `TripId`; it is not assumed to equal `trips.txt.trip_id`. The lookup binds route, direction, service date, official weekday, and origin departure time. Exactly one mapping is required: no match or multiple matches stays unresolved, and the line/time fallback is disabled whenever the official map is available. A stale, missing, disabled, failed, or unresolved feed becomes `data_unavailable`; it never becomes a cancellation.

Production activation requires the Ministry-issued `RequestorRef`, the authorized endpoint, and a registered static public IP. Put these only in backend secrets:

```dotenv
SIRI_ENABLED=true
MOT_SIRI_URL=https://authorized-ministry-endpoint.example
MOT_SIRI_ACCESS_KEY=issued-requestor-ref
SIRI_RAW_ENCRYPTION_KEY=replace-with-a-fernet-key
```

Generate the encryption key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and store it in the deployment secret manager. Without this key, normalized non-passenger observations and health checks are retained, but raw XML is not written. With it, raw XML is compressed, authenticated-encrypted, and deleted after `RAW_RETENTION_DAYS`; normalized official observations remain available for reliability work. The API exposes non-secret status at `/v1/meta/feeds/siri`.

Until a cross-replica rate limiter is added, run exactly one API replica when SIRI is enabled. The included container starts one worker. The Ministry's [developer information](https://www.gov.il/he/Departments/Topics/developer_information), [Hebrew SIRI FAQ](https://www.gov.il/BlobFolder/generalpage/real_time_information_siri/he/siri-faq_1.pdf), [GTFS developer specification](https://www.gov.il/BlobFolder/generalpage/gtfs_general_transit_feed_specifications/he/GTFS_Developer_Information_2024.11.21b.pdf), and [SIRI-SM ICD](https://www.gov.il/BlobFolder/generalpage/real_time_information_siri/he/ICD_SM_28_31.pdf) are the protocol and identifier-mapping sources used by this implementation.

## Ministry GTFS-Realtime Service Alerts

Service Alerts is a separate official evidence layer for buses, Israel Railways and light rail. The worker accepts only a GTFS-Realtime 2.0 Protobuf `FULL_DATASET` package with a source timestamp, mandatory Hebrew header and description, bounded selectors and active periods, and safe HTTP(S) information links. Every successful package atomically replaces the current set: alerts removed by the Ministry disappear immediately from passenger responses while compressed raw packages and normalized history remain available for bounded auditing. No passenger data or location enters this store.

The app displays a matching official notice separately from live vehicle evidence, historical-risk predictions and passenger reports. It also provides a Hebrew nationwide disruption center with mode filters for buses, Israel Railways and light rail, bounded route/operator summaries, explicit source health, pull-to-refresh and a local search over the current package. An exact cancellation is shown only when a `CANCELED` selector's official `TripIdToDate` `TripId` matches the resolved SIRI journey. A route-wide `NO_SERVICE`, stop change, delay or detour remains a service notice and does not rewrite the journey's evidence badge or prove that its specific trip was cancelled.

The public `/v1/service-alerts` response is capped at 100 active notices, strips exact trip identifiers and every location field, and sends `Cache-Control: no-store`. It returns no notices when the official package is stale, unavailable or unconfigured. The mobile query is not added to the six-hour transit cache; the disruption center hides an in-memory response after two minutes, after a failed refresh, or whenever the device goes offline because the next full package may withdraw a notice. Native app focus is connected to TanStack Query so returning from the background triggers a fresh check.

The Ministry provides the HTTPS feed URL on request through `ptsupport@mot.gov.il`. Configure it only on the backend and run exactly one worker; the implementation refuses intervals below 300 seconds, matching the maximum 12 requests per hour:

```dotenv
SERVICE_ALERTS_ENABLED=true
MOT_SERVICE_ALERTS_URL=https://ministry-issued-endpoint.example/feed.pb
SERVICE_ALERTS_MINIMUM_REQUEST_INTERVAL_SECONDS=300
SERVICE_ALERTS_MAXIMUM_SOURCE_AGE_SECONDS=600
SERVICE_ALERTS_STORE_PATH=/app/runtime/service-alerts.sqlite3
SERVICE_ALERTS_RETENTION_DAYS=180
```

Start it from `infra/` with `docker compose --profile service-alerts up -d service-alert-worker`. The non-secret health surface is `/v1/meta/feeds/service-alerts`; it exposes timestamps, health, counts and the package hash but never the Ministry endpoint. The passenger-facing current-package surface is `/v1/service-alerts`. The implementation follows the Ministry's [Service Alerts developer page](https://www.gov.il/he/departments/general/special_notices_to_developers) and [Service Alerts ICD 2.2](https://www.gov.il/BlobFolder/generalpage/special_notices_to_developers/he/ICD_Service_Alerts_2_2.pdf).

## Passenger reports

Durable reporting is fail-closed and disabled until `REPORT_PERSISTENCE_ENABLED=true`, `SCHEDULE_INDEX_ENABLED=true`, and a backend-only `REPORT_ACTOR_HASH_KEY` of at least 32 characters are configured. The mobile app creates a random pseudonymous reporting token, keeps it in SecureStore on iOS/Android, and sends it only to the backend. The backend stores an HMAC hash, so the raw token is not recoverable from the report database.

The report request carries the current coordinate only long enough for the server to recompute distance from the official GTFS stop. Persistence contains the journey point, time, horizontal accuracy, and a `0–50`, `51–100`, or `101–250` metre bucket—never exact passenger latitude/longitude. The server also rejects report and confirmation timestamps more than two minutes from receipt, so changing the device clock or replaying an old event cannot bypass the journey window. Production proxies and application monitoring must keep request bodies and `X-Report-Actor` headers out of logs.

Before a report leaves the phone, the mobile flow also checks the official journey window, rejects horizontal accuracy worse than 100 metres, and rejects a fresh position more than 250 metres from the selected stop. Permission denial, a permanently blocked permission, weak GPS, distance, duplicate submission, rate limiting, offline state, and server rejection each receive a distinct recovery message. An accepted or server-detected duplicate report locks that journey submission so a passenger cannot accidentally resend it.

For every resolvable transit leg, OTP supplies the official trip and boarding-stop GTFS IDs plus the service date. The national schedule index resolves those public identifiers to the same immutable journey-point key used by reporting. The active trip can therefore open the exact report target without storing an OTP leg ID or passenger coordinate. A public official-data lookup keeps that exact target available after its departure has left the future-arrivals list; location is still requested only when the passenger submits or confirms a report. If identifiers are missing, reporting remains a nearby-trip choice. If a requested journey cannot be resolved, the report screen selects nothing and requires an explicit passenger choice; it never substitutes the first nearby service.

Eligible departure rows expose direct Hebrew `arrived` and `did_not_arrive` actions for the exact official journey point. The mobile gate mirrors the server policy: arrival reports open from ten minutes before until fifteen minutes after the scheduled time, while non-arrival opens only five to twenty minutes after. The action merely preselects the exact journey and report type; the passenger still reviews and submits on the reporting screen, where a fresh nearby-location check is performed ephemerally. Offline actions are disabled, invalid query parameters are ignored, and a completed report or confirmation also refreshes any open stop page.

Inside the common ten-minute-before to fifteen-minute-after window, the same departure row also opens an exact-journey detailed issue flow for a full vehicle, pass without stopping, wrong prediction, wrong stop or platform, route change, or accessibility problem. The entry point safely preselects `completely_full` because crowding is the fastest repeated use case, while the next screen visibly offers all eight allowlisted report types before anything is sent. It never bypasses the fresh location check, event-time validation, duplicate rules, or explicit submit action.

One pseudonymous device can submit one report per journey point and cannot confirm its own report. Nearby and stop departures discover personalized confirmation candidates in one no-store batch of at most 32 official journey points, return only the newest eligible candidate per journey, and show a direct Hebrew verification action beside the matching departure. Selecting it opens that exact journey and puts the chosen passenger report first; it does not request or transmit location until the passenger explicitly agrees or disagrees on the report screen. The server excludes the current device's own reports and reports it has already confirmed. The public response contains only the report type, event and expiry times, independent-confirmation count, and community agreement state—never an actor identifier, exact coordinate, distance bucket, or accuracy reading. Candidate queries are not persisted in the six-hour transit cache and disappear immediately offline or after confirmation.

The mobile evidence flow serializes report and confirmation actions, including the location lookup, so repeated taps or a second report card cannot start overlapping submissions. A locally expired confirmation target is removed before any request. Server responses for an expired, missing, already-confirmed, rate-limited or temporarily unverifiable target receive distinct Hebrew recovery cards; terminal targets disappear locally while retryable failures remain available. Technical or mixed-language exception text is never rendered to the passenger.

Current nearby, departure and exact-journey responses also include a separate short-lived passenger-evidence layer. It exposes only aggregate report, supporter and disagreement counts, marks conflicting arrival/non-arrival claims as disputed, and leaves the official source label untouched. Three distinct supporting app instances can confirm an arrival, but non-arrival, pass-without-stopping and full-vehicle evidence remain passenger notices and never become an official cancellation. Expired notices are hidden, and offline snapshots remove all current passenger evidence together with live-feed claims.

Confirmations expire, are rate-limited, and remain community evidence rather than an official outcome. A non-arrival report becomes `strong` only when the original official app instance and at least two agreeing official app instances pass fresh request-bound platform checks—Google Play Integrity on Android or Apple App Attest on iPhone—nobody disagrees, and all three contributors have at least 20 outcomes resolved against later official evidence with the conservative accuracy gates satisfied. Reinstalling and receiving a new pseudonymous identity therefore loses the history required for a strong confirmation. Platform attestation does not claim that pseudonymous app instances are unique people; production monitoring must still detect coordinated abuse. Ordinary unattested reports can help nearby passengers in shadow mode, but they cannot create `likely_not_operated`. Passenger evidence never creates an official cancellation.

### Android and iPhone app-integrity rollout

Derech uses Expo App Integrity with Google Play Integrity on Android and Apple App Attest on iPhone. Before a report or confirmation, the app hashes the exact action and request fields and obtains a short-lived one-use challenge. Android binds a Play Integrity token to that challenge; the backend verifies the package name, request hash, token age, `PLAY_RECOGNIZED`, `MEETS_DEVICE_INTEGRITY`, and—by default—`LICENSED`. iPhone creates a Secure Enclave App Attest key, registers it against a separate one-use challenge, and signs a fresh challenge for every report. The backend validates Apple's pinned certificate chain, App Attest certificate purpose, nonce, App ID, environment, key ID, signature, and strictly increasing anti-replay counter.

Every challenge is bound to the pseudonymous app instance, action, and request body and cannot be replayed. The challenge database stores a server-keyed binding instead of the client body hash. iPhone key IDs are stored only as keyed hashes; Apple's fraud receipt is encrypted at rest. Verified reports store only a boolean attestation result. The integrity database receives no exact passenger coordinate.

Start with monitoring rather than blocking cross-platform reports:

```dotenv
# apps/mobile/.env — public numeric identifier, not a secret
EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER=123456789012
EXPO_PUBLIC_APP_ATTEST_ENABLED=true
# development for a development-signed device build; production for TestFlight/App Store
APP_ATTEST_ENVIRONMENT=development

# services/backend/.env — backend secrets and policy
DEVICE_INTEGRITY_MODE=shadow
GOOGLE_APPLICATION_CREDENTIALS=/run/secrets/play-integrity-service-account.json
GOOGLE_PLAY_PACKAGE_NAME=il.derech.transit
GOOGLE_PLAY_REQUIRE_LICENSED=true
# Apple App ID prefix (often the Team ID) plus the bundle identifier
APPLE_APP_ATTEST_APP_ID=APPIDPREFIX.il.derech.transit
APPLE_APP_ATTEST_ENVIRONMENT=development
# Separate backend-only DeviceCheck signing key; never expose the .p8 to the app.
APPLE_APP_ATTEST_RISK_ENABLED=false
APPLE_APP_ATTEST_TEAM_ID=TEAMID1234
APPLE_APP_ATTEST_KEY_ID=KEYID12345
APPLE_APP_ATTEST_PRIVATE_KEY_PATH=/run/secrets/AuthKey_KEYID12345.p8
```

Link the Play app to the same Google Cloud project, enable the Play Integrity API, give the backend service account permission to decode verdicts, and mount its JSON read-only at the configured backend path. Never put that JSON in the mobile app, repository, image, or client environment. Test a Play-distributed Android build; sideloaded builds may not receive a licensed verdict.

Enable App Attest for the iOS App ID in Apple Developer, keep the entitlement environment identical on the app and backend, and use `production` for TestFlight/App Store. App Attest keys do not survive reinstall or device migration, so the app creates and registers a new key only when needed. Apple validation follows the [official server-validation flow](https://developer.apple.com/documentation/devicecheck/validating-apps-that-connect-to-your-server) and is continuously checked against [Apple's published attestation vector](https://developer.apple.com/documentation/devicecheck/attestation-object-validation-guide). The bundled root is pinned to [Apple's App Attestation Root CA](https://www.apple.com/certificateauthority/Apple_App_Attestation_Root_CA.pem).

For fraud-risk monitoring, create a DeviceCheck signing key in Apple Developer and place its downloaded `.p8` only in `services/backend/secrets/` (this directory is ignored by Git). The risk worker sends Apple's encrypted, Base64-encoded receipt to the endpoint matching `APPLE_APP_ATTEST_ENVIRONMENT`, authenticates with a short-lived ES256 token, and accepts a response only after independently validating the signed receipt chain, App ID, environment, client hash, attested public key, creation time, refresh window, expiry, and metric. Start it with `docker compose --profile app-attest-risk up -d app-attest-risk-worker` from `infra/` after setting `APPLE_APP_ATTEST_RISK_ENABLED=true`.

Apple describes the returned value as an approximate count of unique App Attest keys created for this app on that device during the previous 30 days. It is a monitoring signal, not proof of fraud: reinstall, restore, or ownership transfer can increase it. Derech therefore stores the latest receipt encrypted, replaces it after a successful refresh, deletes receipt/risk data as soon as a key is superseded, logs only batch totals, and never exposes the value to passengers. A high value does not block a report, reduce contributor reputation, or create a cancellation; it only feeds future aggregate coordinated-abuse review. Refreshes are attempted only after Apple's `Not Before` time, stop after expiry, and fail safely with bounded retries while passenger evidence remains unchanged. See Apple's [fraud-risk assessment contract](https://developer.apple.com/documentation/devicecheck/assessing-fraud-risk) and [DeviceCheck security guidance](https://developer.apple.com/documentation/devicecheck).

### Privacy-preserving coordination monitoring

The coordination worker revisits closed one-hour windows and measures only aggregate behaviour: report and confirmation volume, distinct pseudonymous app instances, repeated reciprocal confirmation pairs across several journey points, later contradictions with official evidence, and the distribution of Apple risk metrics among participating iPhones. It never reads or stores exact passenger coordinates or IP addresses. The output contains counts, an official journey-point identifier for the largest cluster, and—only when at least four instances repeatedly coordinate—a server-keyed group fingerprint that cannot recover its members. That fingerprint is deleted after 30 days; aggregate snapshots default to 180 days.

Each local hour-of-week learns its own baseline from at least eight earlier equivalent windows. A window enters `review` only when at least two independent signals exceed conservative median/MAD thresholds and their absolute evidence minimums. One signal becomes `observe`; insufficient history remains `learning`. These states are private operational review cues: they never block a report, change contributor reputation, weaken community evidence, notify passengers, or create an official cancellation. Start the worker from `infra/` with `docker compose --profile coordination-monitoring up -d coordination-monitoring-worker` only after report persistence is active. It safely re-evaluates the previous 24 hours as official truth matures.

The Supabase export worker mirrors only the previous 48 hours of aggregate counts, signals, and review state into the service-role-only `coordination_monitoring_snapshots` table. The local group fingerprint and all member identifiers remain on the backend and are never included in that export. The migration enables row-level security and explicitly revokes access from `anon` and `authenticated`; do not add a public read policy.

```dotenv
COORDINATION_MONITORING_ENABLED=true
COORDINATION_MONITORING_PATH=/app/runtime/coordination-monitoring.sqlite3
COORDINATION_MONITORING_INTERVAL_SECONDS=900
COORDINATION_MONITORING_REVISIT_HOURS=24
COORDINATION_MONITORING_MINIMUM_BASELINE_SAMPLES=8
COORDINATION_MONITORING_RETENTION_DAYS=180
COORDINATION_FINGERPRINT_RETENTION_DAYS=30
```

Keep the cross-platform beta in `shadow` until Play-distributed Android and development plus TestFlight iPhone builds pass real-device tests. Unsupported devices and failed checks remain ordinary unattested community evidence in shadow mode and can never pass the high-impact `strong` gate. Move to `enforced` only after measuring legitimate failure rates and adding coordinated-abuse monitoring; enforcement blocks devices that cannot produce a platform proof.

Repeated crowding, pass-without-stopping, prediction, platform, route-change, and accessibility reports are aggregated separately from journey-operation outcomes. Each accepted report retains only the public official journey context needed for accountability: GTFS route, stop, `direction_id`, headsign, and the stop coordinate; the passenger coordinate is never persisted. Multiple reports about one vehicle at one stop count as one incident. Opposite directions never merge into the same stop pattern, and `/v1/accountability/issues` can filter them with the same `directionId` used by line reliability. A public stop pattern remains `learning` until at least three separate incidents each have two independent agreeing confirmations; area patterns require five.

Each stop pattern now carries a denominator receipt. For every completed Israel service day, the backend uses the official GTFS version observed on that date to count scheduled stop calls for the exact route, stop and direction, then counts distinct journey-points with any eligible passenger report. The receipt publishes covered days, requested days, historical coverage and distinct official versions. A corroborated-incident percentage is eligible only when the versioned archive covers every requested day, at least 30 stop calls have passenger participation, and participation covers at least 20% of scheduled calls. If even one daily receipt is missing, the backend may show a clearly labelled `current_gtfs_reconstruction` for context but withholds the incident percentage. Even after all gates pass, the percentage is labelled only as the share of participating stop calls; it is never presented as a whole-line service failure rate. Missing, zero, corrupt, or internally inconsistent denominators fail closed and publish no percentage.

The Hebrew reliability screen can plot those area patterns on a national accountability map. Every marker represents an aggregate grid cell rather than a passenger location, exposes at most three public stop names, route labels, and operator names, and remains visibly `learning` until the five-incident gate is met.

## Accountability jobs

Rebuild the schedule index after GTFS updates, then resolve closed evidence windows in batches:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.accountability_cli --start "2026-08-06T19:00:00+03:00" --end "2026-08-06T20:00:00+03:00"
```

The job enumerates every scheduled trip start, reads only stop-targeted SIRI health checks, joins exact trip observations and corroborated passenger reports, and appends an outcome revision with source record references. Re-running the same evidence is idempotent; later evidence creates a new revision instead of overwriting history. Set `ACCOUNTABILITY_ENABLED=true` to serve these guarded aggregates from `/v1/reliability/{gtfs_route_id}`.

The reliability API compares the latest 28 days with the 28 days immediately before them. Passengers can request all directions together or one GTFS `direction_id`; the server chooses a deterministic official headsign for each direction and filters both comparison periods before calculating the sample, coverage, operation, ghost, delay-distribution, hourly, weekday, and trend metrics. The same selection also filters passenger-reported stop patterns by the authoritative direction captured with each journey, so the two directions cannot contaminate each other's operational or community evidence. A trend is published only when both selected periods contain at least 30 scheduled journeys and at least 30% of each period has resolvable evidence. Observed-operation changes are signed percentage-point differences; median-delay changes are signed minute differences and require at least 30 actual delay samples in each period. Higher operation is marked as improvement, while higher delay is marked as deterioration. Raw ghost and unknown counts are not compared because unequal sample sizes would make that change misleading. Hourly rows keep their own sample and coverage receipts, while eligibility is based on the full selected period. A separate Sunday-to-Saturday breakdown converts every scheduled occurrence to `Asia/Jerusalem` before grouping and publishes each day's scheduled sample, evidence coverage, resolved-sample operation percentage, median official delay and learning state. The Hebrew UI explicitly says this 28-day history is descriptive and that one failed journey does not predict the following week.

Each measured line also returns an at-stop timing distribution. Its six exhaustive buckets distinguish arrivals more than one minute early, the window from one minute early through two minutes late, and delays of 2–5, 5–10, 10–20, and more than 20 minutes. Every bucket publishes both the count and percentage, while the distribution publishes its own delay-sample size. It remains visibly in `learning` until it has at least 30 at-stop delay observations and the route period itself passes the scheduled-sample and evidence-coverage gates. The Hebrew UI explicitly labels these buckets as a Derech descriptive view rather than an official regulatory standard.

`/v1/accountability/operators` builds the same current-versus-prior 28-day comparison directly from the latest immutable revision of each journey. Operators are separated by transport mode, so bus, Israel Railways and light-rail evidence is never blended. Each row publishes the scheduled sample, evidence coverage, unknown and conflicting outcomes, observed-operation percentage and observed average delay. There is deliberately no composite score or quality ranking. Operation and delay trends use the same eligibility gates as line trends; raw incident counts never receive a trend. The Hebrew app can filter the alphabetical list by mode and keeps sparse operators visibly in `learning`.

No-feed operation is intentionally useful for auditing: scheduled journeys are persisted as `insufficient_evidence`, coverage remains zero, and the API publishes no operation percentage. Once the GTFS index and evidence volumes are persistent, start the idempotent worker with `docker compose -f infra/docker-compose.yml --profile accountability up`. It revisits the previous six hours every 15 minutes so late official observations or corroborated reports create a new evidence revision without duplicating unchanged outcomes. Evidence is loaded in bounded batches rather than one database query per scheduled journey.

After applying the Supabase migrations, set `SUPABASE_EXPORT_ENABLED=true`, `SUPABASE_URL`, and the backend-only `SUPABASE_SERVICE_ROLE_KEY`, then start `docker compose -f infra/docker-compose.yml --profile supabase-export up`. The exporter advances a local checkpoint only after each successful idempotent upsert. It mirrors immutable outcome revisions, recomputed route/hour aggregates, daily privacy-safe issue snapshots—including the public GTFS direction, headsign, versioned historical schedule receipt and passenger-participation receipt for stop patterns—and private aggregate coordination-review windows. Failed or repeated runs do not duplicate revisions, and no passenger coordinate, device identifier, actor hash, or local coordination fingerprint is exported.

## Prediction shadow

The first operation-risk model is deliberately conservative and runs only as an audit. It groups prior resolved journeys by mode, operator, route, direction, Israeli weekday, and 30-minute time bucket; older evidence decays with a 56-day half-life and sparse groups shrink toward broader baselines. A miss in the same slot last week therefore moves the probability only slightly. Unknown and conflicting outcomes are excluded from labels but remain in the label-coverage denominator.

Run a strict future-only backtest with:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.prediction_shadow_cli --start "2026-01-01T00:00:00+02:00" --end "2026-08-01T00:00:00+03:00"
```

Each test week is predicted only from earlier weeks. The audit records Brier score, calibration error, label coverage, high-risk precision/recall, false-positive rate, eligible prediction coverage, folds, model version, and feature schema. Fewer than 500 resolved test occurrences or four future folds is automatically `insufficient_data`. A candidate still fails unless no-show precision is at least 95%, false positives are at most 0.5%, label coverage is at least 90%, calibration error is at most 5%, and it beats the base-rate Brier score. Even a passing model can only add `higher_risk`; it cannot mark a journey cancelled or likely not arriving without current corroborated evidence.

After a model audit, generate saved but non-public forecasts for a maximum 24-hour scheduled window with `python -m transit_backend.prediction_forecast_cli --history-start <timestamp> --cutoff <timestamp> --target-start <timestamp> --target-end <timestamp>`. Every row stores the source cutoff, model version, probability, uncertainty, evidence counts, and exact feature snapshot. Re-running the same model/cutoff/journey is idempotent. These shadow rows are exported to Supabase for evaluation but are not read by the passenger API.

For continuous operation, set `PREDICTION_FORECAST_ENABLED=true` and start `docker compose -f infra/docker-compose.yml --profile prediction-forecast up`. Every three hours the worker aligns to a stable cutoff, reloads the previous 180 days of resolved outcomes, and looks 24 hours ahead. Activated route/mode pairs are fully refreshed so any permitted passenger advisory remains under the six-hour freshness limit. Non-activated routes are predicted only as they enter the final three-hour slice of the horizon, producing one nationwide shadow sample per journey instead of recomputing the entire national timetable on every run. Restarts inside the same cutoff are idempotent.

## Controlled prediction activation

Prediction publication is disabled by default. `PREDICTION_ACTIVATION_ENABLED=true` becomes effective only when accountability is enabled and both the outcome and prediction-audit stores already exist. Activation is scoped to one route and one mode; buses, Israel Railways, and light rail never share an activation. The selected audit must be a `shadow_candidate`, pass every national gate, pass the route-level gates, match the mode, and use the same risk threshold as the activation policy.

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.prediction_activation_cli status
services/backend/.venv/Scripts/python.exe -m transit_backend.prediction_activation_cli activate --route route-18 --mode bus --audit-id <audit-id>
docker compose -f infra/docker-compose.yml --profile prediction-activation up
```

An active model can add a separate Hebrew `higher_risk` advisory only when the forecast is fresh, the model is eligible, the probability minus its uncertainty still clears the threshold, and no stronger current evidence says the journey is live, passenger-confirmed, or likely not arriving. The official evidence badge remains unchanged. Every visible advisory has an expandable Hebrew evidence receipt showing the matching journey sample, the broader route sample, the historical-data cutoff and the model version. The passenger UI intentionally omits the model probability because the activation decision is based on a conservative uncertainty-adjusted bound, not a promise that a particular journey will fail. Offline snapshots remove the advisory. Immediately before a saved-journey push, the delivery worker checks the exact GTFS stop event against a fresh SIRI snapshot; a detected vehicle suppresses the historical-risk warning. SIRI or prediction failure never prevents the ordinary reminder from being delivered, and warning copy states that historical risk is not a cancellation.

Every forecast/channel decision and every published warning is retained in an auditable ledger. The monitoring worker compares matured decisions with later resolved outcomes. A normal review needs at least 100 matured decisions, five model signals, three published warnings, 90% resolved-label coverage, 95% precision, at most 0.5% false positives, calibration error at most 5%, and a Brier score better than the route base rate. Two published false positives trigger the emergency circuit breaker once three warnings have matured. A failed gate changes that route/mode activation to `rolled_back`; predictions immediately disappear while official and passenger evidence continue normally. Activation, decision and review ledgers are exported through the service-role-only Supabase pipeline and contain no passenger coordinates or identifiers.

## Saved places, lines, recurring journeys and alerts

Favourite stops, places, lines and recurring journeys are stored only on the passenger's device and work without an account. A recurring journey stores its endpoints, Israeli weekdays, time meaning, target time and accessibility preference, then calculates a fresh route for the next matching occurrence. Departure-based journeys can schedule an optional local reminder 15 minutes before departure. Arrival-by journeys are also saved and recalculated correctly, but do not create a misleading fixed weekly reminder because their departure time depends on the current route. The operating system receives only local notification content and an opaque random journey reference—never the saved origin, destination or coordinate-derived journey ID—while the backend receives no recurring schedule.

An active itinerary can schedule a complete local journey sequence without background location: leave, first boarding, get-ready, verified transfer, transfer boarding, final get-off when walking remains, and planned arrival. A walking leg is never labelled as a transfer, stay-seated transit legs do not invent another boarding, short rides suppress a get-ready reminder that would fire before meaningful travel, and transfer copy includes only the planned margin already verified by the router. On Android the relevant notification channel is created before the permission request, and both local and server-delivered journey alerts use the same named channel. Rerouting, replacing the active itinerary, deleting a saved journey or finishing a trip cancels the obsolete notification identifiers. A notification tap opens the exact allowlisted destination: the official journey-point report, the matching active itinerary, or the locally resolved recurring journey. Notification payloads are typed, identifiers are length/control-character checked, arbitrary payload URLs are ignored, malformed native links fall back to the home tab, and a consumed launch response is cleared so it cannot reopen later. These reminders reflect the plan that was calculated; the app explicitly tells passengers to reopen it for current live evidence.

A passenger can also explicitly request a five-minute alert from a scheduled departure row; the app does not prompt for notification permission before that tap. Fixture builds schedule a local notification. Production builds obtain an Expo push token on a physical device and send it only to the backend together with the official journey-point identifier.

Server alerts are fail-closed until `ALERTS_ENABLED=true`, `SCHEDULE_INDEX_ENABLED=true`, an `ALERT_ACTOR_HASH_KEY` of at least 32 characters, and a Fernet `PUSH_TOKEN_ENCRYPTION_KEY` are configured. Push tokens are encrypted at rest, actor tokens are HMAC-hashed, and no passenger location is stored. Generate the encryption key with the same Fernet command used for SIRI raw audit encryption. Set `EXPO_ACCESS_TOKEN` if Expo push access security is enabled, then run exactly one delivery worker with `docker compose -f infra/docker-compose.yml --profile alerts up`. Each subscription is tied to a server-validated future GTFS stop event and limited per device.

An Expo push ticket proves only that Expo accepted the request. Following [Expo's official receipt guidance](https://docs.expo.dev/push-notifications/sending-notifications/), HTTP 429/5xx and network failures use bounded exponential backoff, permanent 4xx failures close immediately, and an undelivered reminder closes 30 minutes after its scheduled event. The worker checks the provider receipt after 15 minutes, safely retries missing or failed receipt requests, and closes a still-missing receipt before Expo's 24-hour deletion window. `DeviceNotRegistered` invalidates every other pending alert for the same push token. The decryptable token ciphertext is erased immediately after ticket acceptance or rejection; the remaining pseudonymous alert record is removed after `ALERT_RECORD_RETENTION_DAYS` (seven by default), while token-free delivery outcomes remain for 30 days of operational auditing.

## Contributor history

Contributor history never scores agreement with other passengers. After an accountability window closes, only an independent official observation or explicit official cancellation can classify an arrival/non-arrival report and its confirmations as correct or incorrect. One pseudonymous actor receives at most one current reputation event per journey, so repeated stop reports cannot inflate a history; a later official conflict removes that journey's event. Events contain no passenger coordinate, are retained for at most `REPORT_REPUTATION_RETENTION_DAYS` (365 by default), and are not exported as public accountability rows. The recurring accountability worker also purges one-day abuse-attempt rows and, after that same bounded reputation window, replaces actor hashes on reports and confirmations with record-specific retired identifiers. Counts and evidence remain auditable, but old reports can no longer be joined into one device history in the active database. Privacy maintenance runs in a separate failure boundary, so a temporary GTFS/SIRI resolution failure does not postpone unlinking.

The app shows verified history as evidence rather than points or a competitive leaderboard. The private no-store self-summary also shows only the count of this app instance's contributions that are still active; it never returns their journey, line, stop, time or location and is excluded from the mobile transit cache. That short-lived count disappears when the evidence expires, while verified history changes only after official truth arrives. Twenty independently resolved journeys with a conservative posterior accuracy threshold can make history eligible, but history still cannot strengthen a report until real device attestation is connected and verified. Passenger-only outcomes and model predictions never train this reputation record.

## Offline behavior

Successful public stop departures, stop and route catalogue searches, exact public journey details, source capabilities, reliability summaries and issue patterns can be cached only on the passenger's device for up to six hours. A restored result is refetched immediately when connectivity returns. Nearby queries, place searches and route-planning queries are never persisted because their query keys or results can contain passenger-supplied coordinates, private place text or route geometry. While offline, the app shows the cache timestamp, replaces every arrival's evidence with `data_unavailable`, removes observation time and confidence, and disables server-backed journey alerts and passenger reports. Reports and confirmations are never dehydrated or queued for later delivery because their variables contain ephemeral coordinates and a delayed report could be mistaken for a current event.

The persistent cache uses a fail-closed allowlist of public query families. Any unknown or newly added query is excluded until it is explicitly reviewed, and a cache-policy buster removes snapshots created before the no-location policy. The passenger can delete all cached public transit queries from Settings without removing favourites, preferences or the separately sanitized active-journey snapshot. Static Web rendering creates no server-side cache and activates persistence only in the browser.

## Journey recovery

An active itinerary stores only its itinerary identifier, current leg, current walking turn and timestamps on the device, so the passenger can return after the app closes. Finishing the journey explicitly deletes that progress. Foreground location companionship is opt-in and requests `when in use` permission only after a tap. Coordinates and accuracy remain in memory, are never written to the offline cache, and are discarded when companionship stops or the screen unmounts.

When OTP step coordinates are available, the location companion treats the start of the next step as the current turn target and the leg endpoint as the final target. It offers a Hebrew confirmation hint only after two distinct readings within 45 metres, each reporting at most 50 metres of accuracy. A duplicate timestamp, noisy reading, distant reading, changed target or coordinate-free restored snapshot fails closed. The passenger must still tap to advance; location never completes a turn automatically.

Where OTP supplies leg geometry, two consecutive readings with at most 100-metre reported accuracy and more than 250 metres from the current leg produce a deviation warning. The app never reroutes from one noisy reading: the passenger must confirm recalculation, which sends the current origin to the normal routing endpoint and restarts progress on the returned itinerary. Legs without geometry are disclosed as unsupported for automatic deviation detection while manual recalculation remains available. Both features use Expo's foreground subscription only; the app does not request background location.

Hebrew voice guidance is a device-only opt-in powered by Expo Speech. A walking instruction announces the reviewed OTP instruction and the length of that step; a transit instruction announces the planned mode, line, direction, boarding stop/platform and alighting stop/count when present. It speaks again only when the passenger changes the active leg or walking step, can be repeated or muted explicitly, stops when the app leaves the foreground, never uses the microphone and never converts a planned stop into a live vehicle claim. Voice quality and iPhone silent-mode behaviour still require physical-device review before release.

## Verification

```powershell
pnpm check
pnpm export:web
services/backend/.venv/Scripts/python.exe -m ruff check services/backend
services/backend/.venv/Scripts/python.exe -m pytest services/backend/tests --cov=transit_backend --cov-fail-under=95
```

## Trust rule

No real-time feed is treated as ground truth merely because it exists. Every arrival carries a source, observation time, feed-health state, and evidence status. Missing data is shown as missing data.
