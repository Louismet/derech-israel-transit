# External Israeli transit data sources — evaluation

Triggered by reviewing [routes-mcp-israel](https://github.com/yoni-j/routes-mcp-israel)
(MIT). Nothing from it was integrated. Its value was as a map of what other
people build on; one of its dependencies is worth our attention and the rest
are not.

## Rejected, with reasons

**Google Routes API** (`routes.googleapis.com/directions/v2:computeRoutes`).
Our OTP graph already serves national multimodal routing and returns
`minimumTransferSlackMinutes` and `accessibilityScore`. Google Routes expresses
neither, so adopting it would forfeit the transfer-margin guarantee that route
cards are built on. No reason to move.

**Google Places.** Their usage is a subset of ours. `google_places.py` already
sends `languageCode=he`, `regionCode=IL`, a field mask for cost control and an
Israel viewport restriction, and adds per-actor rate limiting plus a cache with
expiry that theirs has no equivalent of. Nothing to learn here — we only need
the key.

**curlbus** (`curlbus.app/{stop_code}`). A third-party relay of Ministry SIRI,
consumed by scraping a human-readable text response and parsing it with regular
expressions. Two independent disqualifiers:

- *Provenance.* We may not label an arrival live without a fresh official
  observation. Data received third-hand cannot carry the source label
  `מיקום רכב ממשרד התחבורה`, and `release_readiness` will not write
  `siri_authorized_live` for anything but our own authorized connection from
  our own fixed IP. Substituting a relay to avoid obtaining Ministry
  credentials is precisely what that gate exists to prevent.
- *Stability.* Parsing formatted text off someone else's site is not a
  foundation for a live-arrivals path.

## Worth considering: Open Bus Stride

`https://open-bus-stride-api.hasadna.org.il` — operated by the Public Knowledge
Workshop (הסדנא לידע ציבורי), the Israeli civic-tech NGO behind Open Bus. This
is the piece worth knowing about, and it is **not** a live-data source.

Endpoint groups relevant to us:

| Endpoint | What it holds |
|---|---|
| `rides_execution` | `planned_start_time` vs `actual_start_time` per `gtfs_ride_id` |
| `siri_ride_stops` | SIRI stop observations joined to `gtfs_stop_id` |
| `siri_vehicle_locations` | historical vehicle positions |
| `siri_rides`, `gtfs_rides_agg` | ride-level and aggregated history |
| `route_timetable`, `stop_arrivals` | schedule and arrival views |

**Why this is interesting.** Our reliability and accountability metrics are
built from our own resolved outcomes, so they can only accumulate forward from
the day authorized SIRI access begins. Until then the app honestly reports
`אמינות: עדיין בלמידה`, and the prediction gate cannot start counting its eight
weeks. Stride holds years of collected planned-versus-actual Israeli data.

**Why it is not a decision to take lightly.** Three things must be settled
first, and none of them are technical:

1. **Evidence separation.** This would be a new source class. It is neither an
   official observation we made, nor passenger evidence, nor our own prediction.
   It cannot be merged into `journey-outcomes.sqlite3` without breaking the
   auditability the whole model rests on — it would need to remain distinct and
   distinctly labelled all the way to the UI.
2. **The prediction gate.** Our own rule requires eight weeks of *genuine
   production labels*. Third-party history is not that. It might legitimately
   serve as a training or backtest corpus while the gate still waits on our own
   labels, but it must not be used to open the gate early.
3. **Terms and attribution.** Unverified. Confirm licensing, attribution
   obligations and rate limits with Hasadna before any automated use.

**Recommendation.** Do not wire it into the live path. The defensible use is
historical: backtesting `prediction_shadow`, and giving reliability a baseline
where we have no observations of our own — clearly attributed as a separate
source, never presented as our measurement. That is a product decision, not a
refactor.
