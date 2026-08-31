# GODSEYE

**Satellite eyes on Bangalore's lakes — water quality, from orbit, in seconds.**

Godseye turns freely available Sentinel-2 satellite imagery into a live water-quality
verdict for any lake you point at: clean, turbid, an algal bloom, a floating debris mat,
water hyacinth, or froth. Click a point on the map, get a classification backed by real
spectral indices — no field visit, no lab sample, no waiting.

---

## Why this exists

Bangalore's lakes are in constant, often invisible, distress — algal blooms, garbage
dumping, sewage-driven froth, water hyacinth choking entire lake surfaces. By the time
it's visible from the shore, it's usually already bad, and civic response is slow
because there's no cheap way to *see* it happening at scale.

Godseye closes that gap:

- **It's free to look.** Sentinel-2 revisits every lake in Bangalore every few days.
  No sensors to install, no samples to collect.
- **It tells you *what kind* of problem it is**, not just "polluted" — a floating
  algae mat, water hyacinth, and a plastic debris slick need completely different
  civic responses, and Godseye tells them apart.
- **It closes the loop.** A classified point becomes a pre-filled report — with a
  satellite still, the ward name, and the numbers — one tap away from BBMP's actual
  WhatsApp lines.
- **It shows direction, not just a snapshot.** A lake's chlorophyll/turbidity trend
  over the past two years, projected forward with an honest uncertainty band —
  never a false promise of what *will* happen.

---

## How it works

```
 Sentinel-2 (COPERNICUS/S2_SR_HARMONIZED)
        │  cloud-masked median composite
        ▼
 NDCI · NDTI · NDVI · MNDWI · FDI · brightness   (Google Earth Engine)
        │  two-stage mask: lake footprint → open water / floating material
        ▼
 classify_water()  →  { verdict, ndci, ndti, floating_fraction, froth_fraction, … }
        │
        ▼
 FastAPI backend  ──────────────►  Leaflet + vanilla JS frontend
   /check /classify /legend           colour-coded markers, legend,
   /report /lakes /history              report cards, trend charts
```

The classification core (`engine.py`) is a two-stage mask, not a single NDWI
threshold: it first finds the lake's **footprint** (MNDWI ∪ JRC permanent water),
independent of what's floating on top, then splits that footprint into **open
water** (where chlorophyll/turbidity are measured) and **floating material**
(where vegetation/algae-mat/debris/froth are told apart). This matters because
algae mats and water hyacinth reflect so strongly in near-infrared that a naive
NDWI mask deletes exactly the pixels it should be classifying.

---

## Features

| | |
|---|---|
| **Live point classification** | Click anywhere on the map (or type lat/lon) for an instant verdict, backed by a real Sentinel-2 composite — not a cached guess. |
| **7-way classification** | Clean-ish · Turbid/sediment · Algal bloom · Froth/foam · Floating vegetation (hyacinth) · Floating algae mat · Floating debris/plastic — kept as distinct classes, never collapsed together, because they're different management problems. |
| **Colour-coded map layer + legend** | Every checked point becomes a marker on the map, coloured and labelled from a single source of truth (`GET /legend`), so the map builds into a survey as you go. |
| **One-tap reporting** | "Report this point" assembles a card: reverse-geocoded ward/area name, a satellite still, a Street View still (each gracefully marked *unavailable* rather than broken if there's no imagery or API key), and the full verdict — then a pre-filled **WhatsApp click-to-chat link** to BBMP, routed automatically to the Cleanliness line or Control Room depending on the verdict. |
| **Lake history & 6-month trend** | Shift-drag a box on the map to find named lakes (via OpenStreetMap Overpass), then see up to two years of real NDCI/NDTI history and a trend + seasonality forecast — always shown as *"projected trend under current conditions, ± uncertainty band,"* never as a prediction of what will happen. |
| **KSPCB calibration pipeline (scaffold)** | A real match-up pipeline (`calibration.py`) that pairs ground-truth water samples with the nearest cloud-free satellite composite and reports usable pair counts per parameter — the honest first step toward calibrated concentrations, not invented ones. |

---

## Getting started

```bash
# 1. Set up the backend
python -m venv venv
venv\Scripts\activate          # (or `source venv/bin/activate` on macOS/Linux)
pip install -r requirements.txt

# 2. Authenticate with Google Earth Engine (one-time, opens a browser)
python -c "import ee; ee.Authenticate()"

# 3. Run the backend
uvicorn app:app --reload --port 8000

# 4. Serve the frontend (any static server works)
python -m http.server 8080
```

Then open `http://127.0.0.1:8080` — the map, dashboard, and everything above is live.

Optional: set `GOOGLE_MAPS_API_KEY` in your environment to enable satellite/Street
View stills in report cards. Without it, the report still works — those two fields
just report `unavailable` instead of a broken image.

---

## API reference

| Endpoint | Method | Purpose |
|---|---|---|
| `/check` | `GET` | Legacy query-param classification (`lat`, `lon`, `radius`). |
| `/classify` | `POST` | Classify a point — `{lat, lon, radius_m?, end_date?, months_back?}`. |
| `/legend` | `GET` | Verdict → `{color, severity, bbmp_line}` — the single source of truth the frontend renders from. |
| `/report` | `POST` | Full report for a point: verdict + geocoded area + imagery + WhatsApp link. |
| `/lakes` | `POST` | Named `natural=water` polygons in a bbox (`south, west, north, east`), via Overpass. |
| `/history` | `POST` | NDCI/NDTI time series + 6-month trend forecast for a lake polygon. |

All classification endpoints always return a dict — including no-water and
no-cloud-free-image cases — never a bare string or tuple.

---

## Project structure

```
app.py            FastAPI backend — routes only, no business logic
engine.py          Classification core: composites, indices, masks, classify_water()
config.py         Every threshold, default, and external number — nothing inline
geocode.py        Reverse geocoding (Nominatim) + satellite/Street View stills
lakes.py          Overpass lake lookup + history time series + trend forecast
whatsapp.py       BBMP WhatsApp click-to-chat report builder
calibration.py    KSPCB ground-truth match-up pipeline (scaffold)
data/             KSPCB sample CSVs (schema documented in calibration.py)
index.html/.css/.js   Frontend — vanilla, no framework
```

---

## Known limitations

- **Classification thresholds are provisional** (`#CALIB` in `engine.py`/`config.py`)
  until the KSPCB calibration pipeline has enough paired samples to fit a real
  regression. Treat verdicts as a strong triage signal, not a lab measurement.
- **BBMP phone numbers change over time** — re-verify `config.py`'s `BBMPSettings`
  before any public release.
- **The public Overpass mirror can be slow or briefly unavailable** on dense-area
  queries; `/lakes` reports this explicitly rather than failing silently.

---

## Contributing — requirements for pull requests

This project has a few hard rules, learned the hard way while building it. A PR
that violates any of these will be asked to change before merge:

1. **No hardcoded thresholds, dates, or external numbers.** Every cutoff, default,
   and civic phone number lives in `config.py`. If your change introduces a magic
   number, it belongs there instead — `#CALIB` it if it's a provisional heuristic.
2. **Never a hardcoded date where the caller controls time.** `end_date` /
   `months_back` must be threaded through as parameters, computed at request time
   (e.g. "today"), not baked into a function signature.
3. **Every engine/endpoint function returns a dict — always.** No "string on some
   paths, tuple on others." No-water, no-image, and error cases return a dict with
   a `status` field, same as the success path.
4. **One `reduceRegion` per classification.** Don't fan a single point/lake
   classification back out into multiple Earth Engine round trips.
5. **Test against Bellandur, Jakkur, and Ulsoor before opening the PR**, and paste
   the resulting output dicts in the PR description. If you touched the engine or
   config thresholds, show the classification didn't silently change for all three
   unless that's the intended fix.
6. **Don't fabricate calibrated numbers.** Any concentration/value derived from an
   index must stay labelled `estimated, uncalibrated` until it's actually backed by
   a fitted regression reviewed against `calibration.py`'s pair counts.
7. **A forecast is never a prediction.** Any trend/projection output must keep its
   explicit uncertainty band and label — "projected trend under current conditions,
   ± band" — never phrased as "the lake will be worse."
8. **No secrets, logs, or build artifacts in the diff.** Check your PR doesn't
   include `__pycache__/`, `*.log`, API keys, or `venv/` — see `.gitignore`.
9. **Frontend changes preserve existing element IDs** (`map`, `lat`, `lon`, `api`,
   `result`, `meter-fill`, …) unless you're deliberately changing what JS binds to
   — a renamed ID silently breaks event listeners with no error.

Keep PRs focused on one phase/feature at a time — small, reviewable, testable.
