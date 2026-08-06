# Derech — Israeli public transport, with evidence

Derech is a Hebrew-first national public-transport navigator for buses, Israel Railways, light rail, and walking. It combines official Ministry schedules and live feeds with passenger verification, historical reliability, and conservative predictions.

The repository currently contains:

- `apps/mobile` — Expo 57 mobile/web app.
- `packages/contracts` — shared TypeScript API contracts and evidence states.
- `services/backend` — FastAPI gateway, fixture provider, reporting rules, GTFS ingestion, and prediction foundation.
- `supabase` — Postgres/PostGIS schema and row-level security.
- `infra` — local production-shaped orchestration and OpenTripPlanner configuration.
- `BUILD_SPEC.md` — product, evidence, privacy, and phased-delivery source of truth.

## Local start

```powershell
pnpm install
pnpm dev:web
```

The mobile app defaults to a complete local fixture dataset when `EXPO_PUBLIC_API_URL` is not set. This makes the product reviewable before Ministry SIRI credentials and Supabase infrastructure exist.

For the backend, copy `services/backend/.env.example` to `.env`, install the Python package, and run `uvicorn transit_backend.main:app --reload`. Live Ministry ingestion remains disabled until a fixed-IP SIRI credential is supplied.

Prepare the national routing data in this order:

```powershell
services/backend/.venv/Scripts/python.exe -m transit_backend.feed_sync --data-dir services/backend/data
services/backend/.venv/Scripts/python.exe -m transit_backend.osm_sync --data-dir services/backend/data
services/backend/.venv/Scripts/python.exe -m transit_backend.gtfs_normalize --source services/backend/data/israel-public-transportation.zip --output-dir services/backend/data
services/backend/.venv/Scripts/python.exe -m transit_backend.schedule_index --source services/backend/data/israel-public-transportation.zip --output-dir services/backend/data
docker compose -f infra/docker-compose.yml --profile build run --rm otp-build
docker compose -f infra/docker-compose.yml up
```

The GTFS and OSM synchronizers use conditional requests, verify the official artifacts, hash them, archive the previous valid versions, and only then replace the active copies. The normalization command leaves the Ministry file byte-for-byte unchanged and writes an audited OTP-compatible derivative. The schedule-index command materializes fast national nearby-stop and departure queries, including after-midnight service. OpenTripPlanner builds the walking and transit graph from the audited derivative.

Set `OTP_ENABLED=true` only when the OTP service is available. When it is false, the API exposes fixture navigation explicitly; it never silently substitutes fixture routes after a live routing failure. Ministry SIRI ingestion remains off until a fixed-IP credential is supplied.

## Verification

```powershell
pnpm check
pnpm export:web
services/backend/.venv/Scripts/python.exe -m ruff check services/backend
services/backend/.venv/Scripts/python.exe -m pytest services/backend/tests --cov=transit_backend --cov-fail-under=95
```

## Trust rule

No real-time feed is treated as ground truth merely because it exists. Every arrival carries a source, observation time, feed-health state, and evidence status. Missing data is shown as missing data.
