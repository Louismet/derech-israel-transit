# Physical device test checklist

Covers the `mobile-redesign` branch (commit `766597a`) and the two device
validations the strict beta check leaves open:

```
[?] בדיקת Android ממסלול Play הושלמה — מפה, ניווט, התראות, Play Integrity, RTL וטקסט מוגדל
[?] בדיקת iPhone דרך TestFlight הושלמה — מפה, ניווט, התראות, App Attest, RTL וטקסט מוגדל
```

Part 1 is new risk introduced by the refactor and is worth doing on a dev build
before you spend a TestFlight/Play cycle. Parts 2–4 need real builds: Play
Integrity, App Attest, push tokens and native maps do not work in Expo Go.

Record results against `docs/release-evidence.example.json` so the receipts feed
`derech-release-readiness`.

---

## Part 1 — Refactor regressions

Everything here is new since the last commit on `main`. Ordered by how silently
it can fail.

### 1.1 Typography actually loads

The app now returns `null` until Heebo resolves, then hides the splash. Verified
on web only.

- [ ] **iOS** — app reaches the dashboard; splash does not hang.
- [ ] **Android** — same. Android is the likelier failure: Google Fonts packages
      occasionally register weights under unexpected family names.
- [ ] Text is Heebo, not the platform default. Fastest tell: the dashboard
      eyebrow `התחבורה הציבורית, עם הוכחות` and the section titles should look
      like one family at different weights, not two typefaces.
- [ ] **Four weights are distinct.** Compare a section title (ExtraBold), the
      `שיבושים ועדכונים רשמיים` row (Bold), an eyebrow (Medium) and body copy
      (Regular). If they all look the same weight, family registration failed
      and everything silently fell back to one face.
- [ ] Force a font failure (airplane mode on first launch of a fresh install, or
      temporarily break the import) and confirm the app still renders rather
      than sitting on the splash — the `fontError` guard should release it.

### 1.2 Icons render

`expo-symbols` resolves SF Symbols on iOS and Material Symbols elsewhere. A
symbol name missing on the device's OS version renders **nothing** — the
`fallback` is `null`, so failures are invisible rather than loud.

- [ ] **iOS, on the oldest version you support.** `checkmark.bubble.fill` (report
      tab) is iOS 16+ and `gearshape.fill` (settings footer) is iOS 14+. If your
      deployment target is below those, they vanish silently.
- [ ] Count icons on the dashboard: search bar magnifier, its chevron, the alerts
      megaphone, its chevron, the live-signal glyph on a `חי` badge, the clock and
      chevron on a saved-journey card, the settings gear in the footer.
- [ ] **Android** — Material Symbols font loads per icon instance. Watch for a
      flash of blank boxes on first paint of a screen with several icons
      (`/plan`, nearby).
- [ ] Chevrons point **left** — that is forward in RTL. If any point right, the
      `forward` mapping regressed.
- [ ] Web tab bar icons match the native tab bar's (route, nearby, report,
      reliability). Native tabs were not modified.

### 1.3 `/plan` — the new route

- [ ] Dashboard `לאן נוסעים?` bar opens `/plan`; header reads `תכנון מסלול`.
- [ ] **Keyboard on open.** The destination field autofocuses. Confirm the
      keyboard does not cover the field itself, especially on shorter Android
      devices.
- [ ] Back from `/plan` returns to the dashboard, not past it.
- [ ] Type two characters and submit — search fires on the magnifier tap **and**
      on the keyboard's search key.
- [ ] Select a result → the field fills and the results panel closes.
- [ ] `שימוש במיקום הנוכחי` sets origin and shows the permission prompt on a
      fresh install.
- [ ] Save a place, then confirm it appears under `מקומות שמורים` with working
      `כמוצא` / `כיעד` / `מחיקה`.
- [ ] Time chips: `יציאה בשעה` and `הגעה עד` reveal the picker; a past time is
      rejected with the inline error.

### 1.4 Endpoint swapping — both screens

New in this branch, and `swappedResultsParams` is unit-tested but never run on a
device.

- [ ] `/plan` ⇅ exchanges the two field values *and* their coordinates. Verify by
      swapping, then searching — the route must actually reverse, not just the
      labels.
- [ ] Results ⇅ recalculates in reverse and **replaces** rather than pushes:
      pressing back once should leave results entirely, not walk back through a
      stack of swaps.
- [ ] Swap with `הגעה עד` set — the arrival deadline should carry over.

### 1.5 Saved-journey rail — the RTL fix

The rail lays out `row-reverse` inside a horizontal `ScrollView` while the app
does manual RTL (no `I18nManager`), so it is scrolled to the end on mount. This
is the fix most likely to behave differently on device than on web.

- [ ] With **4+ saved journeys**, the dashboard rail opens showing the *first*
      journey at the right edge. If it opens on the last one, `scrollToEnd`
      didn't take.
- [ ] Scrolling feels natural — dragging right reveals older journeys.
- [ ] The `×` deletes without triggering the card's navigation underneath.
- [ ] Tapping a card opens results with the journey's next occurrence.
- [ ] Delete the last journey — the rail and its heading disappear cleanly.

### 1.6 Results screen

- [ ] Preference filter row scrolls horizontally and re-queries on tap; the
      selected chip stays visible after the results reload.
- [ ] `נגיש` shows the accessibility caveat text.
- [ ] `שמירת נסיעה קבועה` starts collapsed; the `+`/`−` icon tracks state.
- [ ] Expand, save a journey, then confirm it appears on the dashboard rail.
- [ ] Reminder toggle is disabled under `הגעה עד`, as before.

### 1.7 Evidence-coloured countdown

The arrival countdown now takes its colour from evidence status. This touches the
product's core claim, so it is worth checking against real data rather than
fixtures.

- [ ] A `חי` arrival shows a **green** number.
- [ ] A `לוח זמנים` arrival shows a **grey** number — never green.
- [ ] Go offline mid-screen: live evidence is stripped and the number must lose
      its green. A schedule time must never read as observed.

### 1.8 Deep link

- [ ] A saved-journey reminder notification still opens straight to results
      (`savedJourneyRef` handling moved into a shared helper).

---

## Part 2 — Enlarged text

Set the maximum before opening the app, on both platforms:

- **iOS** — Settings → Accessibility → Display & Text Size → Larger Text →
  enable *Larger Accessibility Sizes*, slider to the top (AX5).
- **Android** — Settings → Display → Display size and text → *Font size* to max
  **and** *Display size* to max. Both, not just font size.

Icons scale with text (capped at 1.6×) and saved-journey cards widen with font
scale (capped at 1.5×). Those caps are guesses that need eyes on hardware.

- [ ] **Dashboard** — search bar grows with its label; alerts row wraps rather
      than clipping; footer text reflows.
- [ ] **Saved-journey rail** — titles use their two lines; the destination line
      truncates with an ellipsis rather than overflowing the card.
- [ ] **Arrival row** — this is the tightest layout in the app. The minute
      column is `minWidth: 48` and the number scales freely; check it does not
      crush the destination text. If it does, the numeral needs a
      `maxFontSizeMultiplier`.
- [ ] **`ModeMark` line badges** — bus/train numbers must not clip. Changed from
      a fixed height to a minimum this branch; the fix is unverified.
- [ ] **Route cards** — duration, clock range and walk/transfer line stay legible
      side by side.
- [ ] **Icon-to-text proportion** — at AX5, do icons look sensible next to the
      text, or too small? The 1.6× cap is the number to revisit.
- [ ] **Evidence badges** — pill text does not overflow its rounded background.
- [ ] **`/plan` fields and time chips** — chips wrap to multiple rows cleanly.
- [ ] Every primary action stays reachable — nothing pushed off-screen or under
      the tab bar.

---

## Part 3 — RTL

The app does manual RTL. Nothing forces `I18nManager`, so anything relying on
automatic mirroring is suspect.

- [ ] Every screen reads right-to-left; no stray left-aligned text.
- [ ] Stack headers: title centred, back button on the correct side, Heebo
      applied to the header title.
- [ ] Mixed Hebrew + Latin + digits (line numbers, `08:30`, operator names)
      render in the right order — especially `קו 480` and clock ranges.
- [ ] Horizontal scrollers all start at the right: saved-journey rail, results
      preference chips, `/plan` time chips.
- [ ] Native tab bar order matches the web tab bar.
- [ ] Text selection and cursor behave in the RTL text inputs on `/plan`.

---

## Part 4 — Native-only systems

These are the readiness gate's own items and cannot be exercised on web at all.

- [ ] **Maps** — native map renders on both platforms with the restricted
      per-platform keys; origin/destination/passenger pins correct.
- [ ] **Navigation** — active journey step-through, walking guidance, transfer
      margins, stop sequence.
- [ ] **Push notifications** — permission prompt, token registration, journey
      alerts and saved-journey reminders arriving and deep-linking.
- [ ] **Hebrew voice guidance** — `expo-speech` pronounces Hebrew street and stop
      names acceptably; check the device has a Hebrew voice installed.
- [ ] **Offline recovery** — airplane mode mid-journey: cached data shows with
      its `OfflineDataNotice`, live evidence is stripped, and a missing feed is
      never presented as a cancellation.
- [ ] **Play Integrity** (Android, Play track build) — token requested, backend
      accepts in shadow mode, `DEVICE_INTEGRITY_MODE=shadow` holds.
- [ ] **App Attest** (iOS, TestFlight build) — attestation succeeds against the
      matching backend environment.
- [ ] **Passenger reporting** — submit a report near a stop; confirm the
      ephemeral coordinate is used for validation and never persisted, and that
      one report cannot cancel a journey.
- [ ] **Official alerts** — service alerts display as official and stay visually
      separate from passenger evidence and predictions.
- [ ] **Prediction warnings stay shadow-only** — no risk advisory surfaces as a
      cancellation claim.
