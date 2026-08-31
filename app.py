from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import config
import engine
import geocode
import lakes as lakes_module
import whatsapp

app = FastAPI()

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],)


@app.get("/check")
def check(lat: float, lon: float, radius: float = 800):
    return engine.classify_water(lon=lon, lat=lat, end_date=date.today().isoformat(), radius_m=radius)


class ClassifyRequest(BaseModel):
    lat: float
    lon: float
    radius_m: Optional[float] = None
    end_date: Optional[str] = None
    months_back: Optional[int] = None


@app.post("/classify")
def classify(req: ClassifyRequest):
    end_date = req.end_date or date.today().isoformat()
    return engine.classify_water(
        lon=req.lon, lat=req.lat, end_date=end_date,
        radius_m=req.radius_m, months_back=req.months_back,
    )


@app.get("/legend")
def legend():
    """Single source of truth for verdict -> {color, severity, bbmp routing}.
    The frontend fetches this instead of hardcoding the mapping."""
    return {
        verdict: {"color": style.color, "severity": style.severity, "bbmp_line": style.bbmp_line}
        for verdict, style in config.VERDICT_STYLES.items()
    }


class ReportRequest(BaseModel):
    lat: float
    lon: float
    radius_m: Optional[float] = None
    end_date: Optional[str] = None
    months_back: Optional[int] = None


@app.post("/report")
def report(req: ReportRequest):
    """Assembles a report object for a classified point: the verdict dict,
    a reverse-geocoded area name, satellite/street-view stills (Phase 2 —
    each explicitly marked unavailable rather than broken if no Google Maps
    API key is configured, or no Street View panorama exists), and a
    pre-filled BBMP WhatsApp click-to-chat link routed by verdict category
    (Phase 5)."""
    end_date = req.end_date or date.today().isoformat()
    verdict = engine.classify_water(
        lon=req.lon, lat=req.lat, end_date=end_date,
        radius_m=req.radius_m, months_back=req.months_back,
    )
    location = geocode.reverse_geocode(req.lat, req.lon)
    streetview = geocode.streetview_still(req.lat, req.lon)
    bbmp_report = whatsapp.build_whatsapp_report(verdict, location.get("area_name"))

    return {
        "verdict": verdict,
        "location": location,
        "satellite_still_url": geocode.static_map_url(req.lat, req.lon),
        "streetview": streetview,
        "bbmp_report": bbmp_report,
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }


class LakesRequest(BaseModel):
    south: float
    west: float
    north: float
    east: float


@app.post("/lakes")
def lakes(req: LakesRequest):
    """Phase 4 — named natural=water polygons in a bbox, via Overpass.
    Lakes are looked up, not detected from imagery."""
    return lakes_module.find_lakes_in_bbox(req.south, req.west, req.north, req.east)


class HistoryRequest(BaseModel):
    polygon: List[List[float]]  # [[lon, lat], ...], from a /lakes result
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    forecast_months: Optional[int] = None


@app.post("/history")
def history(req: HistoryRequest):
    """Phase 4 — per-image NDCI/NDTI time series over a lake polygon, plus a
    trend+seasonality forecast with an explicit uncertainty band for each
    index. Default window is the trailing 2 years if not specified."""
    end_date = req.end_date or date.today().isoformat()
    start_date = req.start_date or (date.today() - timedelta(days=730)).isoformat()

    series = lakes_module.lake_history(req.polygon, start_date, end_date)
    return {
        "start_date": start_date,
        "end_date": end_date,
        "series": series,
        "forecast_ndci": lakes_module.forecast_series(series, "ndci", req.forecast_months),
        "forecast_ndti": lakes_module.forecast_series(series, "ndti", req.forecast_months),
    }
