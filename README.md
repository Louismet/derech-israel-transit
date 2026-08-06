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

## Trust rule

No real-time feed is treated as ground truth merely because it exists. Every arrival carries a source, observation time, feed-health state, and evidence status. Missing data is shown as missing data.

