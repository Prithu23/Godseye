"""
GODSEYE — central configuration.

Every threshold, cutoff, and external constant (WhatsApp numbers, JRC cutoff,
index cutoffs, API keys) lives here, not inline in engine/route code. Values
marked #CALIB are provisional heuristics — Phase 3 (KSPCB match-up) is what
turns them into defensible, ground-truth-backed cutoffs.
"""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EngineSettings:
    ee_project: str = "refined-center-489114-i3"

    # Request defaults — never baked into a function's own default date.
    default_radius_m: float = 800
    default_months_back: int = 6
    default_max_cloud: int = 40
    default_buffer_m: float = 1500

    # --- classification thresholds (#CALIB — provisional, see Phase 3) ---
    jrc_occurrence_min: int = 30          # JRC permanent-water occurrence cutoff
    floating_b8_threshold: float = 1500   # NIR reflectance: floating material vs open water
    froth_bright_threshold: float = 1800  # brightness (B2,B3,B4 mean) floor for froth
    froth_ndvi_max: float = 0.10
    froth_ndci_max: float = 0.10
    froth_fraction_threshold: float = 0.10  # share of footprint => "froth" verdict

    float_cover_threshold: float = 0.15   # share of footprint => "floating" regime
    hyacinth_ndvi_min: float = 0.40       # vegetation vs algae, within floating regime
    algae_mat_ndci_min: float = 0.20
    fdi_debris_min: float = 700           # #CALIB: reconcile FDI_FACTOR before trusting this

    bloom_ndci_min: float = 0.20          # open-water regime
    turbid_ndti_min: float = -0.20

    fdi_factor: float = 1.636             # baseline-subtraction weight, see engine docstring

    min_footprint_pixels: int = 5         # below this, "no water detected"


@dataclass(frozen=True)
class ReportSettings:
    # Google Maps Platform — Static Maps + Street View Static API.
    # Unset by default; /report degrades gracefully (omits the image, says why)
    # rather than emitting a broken/keyless image URL.
    google_maps_api_key: str = field(default_factory=lambda: os.environ.get("GOOGLE_MAPS_API_KEY", ""))
    static_map_size: str = "480x360"
    static_map_zoom: int = 17
    streetview_size: str = "480x360"
    streetview_fov: int = 80

    # Free, keyless reverse geocoding (OpenStreetMap Nominatim). Respect their
    # usage policy: identify via User-Agent, don't hammer it.
    nominatim_url: str = "https://nominatim.openstreetmap.org/reverse"
    nominatim_user_agent: str = "godseye-water-monitor/0.1"


@dataclass(frozen=True)
class CalibrationSettings:
    kspcb_csv_path: str = "data/kspcb_samples.csv"
    matchup_output_path: str = "data/kspcb_matchup.csv"
    max_days_apart: int = 10             # ±N days: sample date <-> S2 composite
    min_pairs_to_fit: int = 15           # below this, report counts and STOP (no regression)


@dataclass(frozen=True)
class HistorySettings:
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    overpass_timeout_s: int = 60
    max_bbox_deg2: float = 0.25          # guard against accidentally huge Overpass queries
    forecast_months: int = 6
    forecast_min_points: int = 6         # below this, trend/uncertainty is too thin to show


@dataclass(frozen=True)
class BBMPSettings:
    # Civic contact numbers — these change over time and MUST be re-verified
    # before any public release. Not a stable API; sourced from public BBMP
    # helpline listings at the time this was written.
    cleanliness_wa: str = "9448197197"     # default for garbage/froth/dumping reports
    control_room_wa: str = "9480685700"    # fallback / general water-quality reports
    control_room_tel: str = "08022660000"
    country_code: str = "91"               # India — wa.me links need the full international number


@dataclass(frozen=True)
class VerdictStyle:
    color: str
    severity: float          # 0..1, for the meter bar — a display aid, not a science value
    bbmp_line: str            # "cleanliness" | "control_room" — which WA number to default to


# Single source of truth for verdict -> {color, severity, routing}. Served to
# the frontend via GET /legend so the UI never hardcodes this mapping twice.
VERDICT_STYLES: dict[str, VerdictStyle] = {
    "Clean-ish":                                VerdictStyle("#2f9e5b", 0.15, "control_room"),
    "Turbid / sediment":                        VerdictStyle("#c98a1f", 0.45, "control_room"),
    "Algal bloom":                              VerdictStyle("#1f7fc9", 0.85, "control_room"),
    "Froth / foam":                             VerdictStyle("#c9c9c9", 0.85, "cleanliness"),
    "Floating vegetation (water hyacinth)":     VerdictStyle("#5a9e2f", 0.60, "cleanliness"),
    "Floating algae mat":                       VerdictStyle("#1f7fc9", 0.80, "cleanliness"),
    "Floating debris / plastic":                VerdictStyle("#c9401f", 0.60, "cleanliness"),
    "Surface material (unclassified)":          VerdictStyle("#8a8a8a", 0.50, "cleanliness"),
    "Indeterminate (no open water sampled)":    VerdictStyle("#8a8a8a", 0.0, "control_room"),
    "No water detected":                        VerdictStyle("#8a8a8a", 0.0, "control_room"),
    "No clear image in window":                 VerdictStyle("#8a8a8a", 0.0, "control_room"),
}

DEFAULT_VERDICT_STYLE = VerdictStyle("#8a8a8a", 0.0, "control_room")

engine = EngineSettings()
report = ReportSettings()
calibration = CalibrationSettings()
history = HistorySettings()
bbmp = BBMPSettings()
