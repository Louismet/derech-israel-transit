# Project instructions

- The product is Hebrew-first and RTL. Arabic and English must remain supported by the content model.
- Never label an arrival as live unless a fresh official observation exists.
- A missing or unhealthy feed is not evidence that a service was cancelled.
- Passenger coordinates may be used ephemerally for validation but must never be persisted.
- One passenger report can never cancel a journey.
- Payment and fare validation are permanently outside product scope.
- Keep mobile routes in `apps/mobile/src/app`; screen bodies and reusable UI belong in sibling folders.
- Keep official observations, passenger evidence, predictions, and resolved outcomes separate and auditable.
- Prediction features stay behind quality gates and cannot overwrite official statuses.
- Preserve unrelated work and keep every phase runnable behind feature flags.

