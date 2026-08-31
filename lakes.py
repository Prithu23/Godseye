"""
GODSEYE — Phase 4: lake discovery (Overpass), history time series, and a
trend + seasonality forecast with an explicit uncertainty band.

Lakes are found via OpenStreetMap Overpass (natural=water), NOT detected
from imagery — this returns real, named polygons instead of a heuristic
guess at "where the water is".

History builds an S2 ImageCollection per lake over the requested window,
cloud-masks each image, computes NDCI/NDTI per image, and reduces over the
lake polygon -> one time series per index.

forecast_series() is a linear trend fit to that series, with monthly
seasonality added ONLY if there's enough calendar-month spread to trust it,
plus an explicit ±95% residual-based uncertainty band. Its output is always
labelled "projected trend under current conditions, ±band" — this is a
hard requirement (see config.history / the Phase 4 spec), not a preference:
never render or describe this as "the lake will be worse."
"""

from datetime import datetime, timedelta

import ee
import numpy as np
import requests

import config


def find_lakes_in_bbox(south, west, north, east):
    """Query Overpass for named natural=water ways/relations intersecting
    the bbox. Unnamed water bodies are skipped — nothing meaningful to
    click on or show a trend for."""
    area_deg2 = abs(north - south) * abs(east - west)
    if area_deg2 > config.history.max_bbox_deg2:
        return {"status": "bbox_too_large", "lakes": [],
                "max_bbox_deg2": config.history.max_bbox_deg2,
                "requested_deg2": round(area_deg2, 4)}

    query = f"""
    [out:json][timeout:{config.history.overpass_timeout_s}];
    (
      way["natural"="water"]["name"]({south},{west},{north},{east});
      relation["natural"="water"]["name"]({south},{west},{north},{east});
    );
    out geom;
    """
    try:
        resp = requests.post(
            config.history.overpass_url,
            data={"data": query},
            headers={"User-Agent": config.report.nominatim_user_agent, "Accept": "application/json"},
            timeout=config.history.overpass_timeout_s + 10,  # give the server's own timeout room to fire first
        )
        resp.raise_for_status()
        elements = resp.json().get("elements", [])
    except (requests.RequestException, ValueError) as e:
        return {"status": "overpass_error", "error": str(e), "lakes": []}

    lakes = []
    for el in elements:
        name = el.get("tags", {}).get("name")
        if not name:
            continue
        ring = _extract_ring(el)
        if not ring or len(ring) < 3:
            continue
        centroid_lon = sum(pt[0] for pt in ring) / len(ring)
        centroid_lat = sum(pt[1] for pt in ring) / len(ring)
        lakes.append({
            "id": f"{el['type']}/{el['id']}",
            "name": name,
            "polygon": ring,  # [[lon, lat], ...]
            "centroid": {"lat": centroid_lat, "lon": centroid_lon},
        })
    return {"status": "ok", "lakes": lakes}


def _extract_ring(el):
    if el["type"] == "way" and "geometry" in el:
        return [[pt["lon"], pt["lat"]] for pt in el["geometry"]]
    if el["type"] == "relation" and "members" in el:
        for member in el["members"]:
            if member.get("role") == "outer" and "geometry" in member:
                return [[pt["lon"], pt["lat"]] for pt in member["geometry"]]
    return None


def lake_history(polygon_lonlat, start_date, end_date, max_cloud=None):
    """Per-image NDCI/NDTI time series over a lake polygon."""
    max_cloud = config.engine.default_max_cloud if max_cloud is None else max_cloud
    geom = ee.Geometry.Polygon([polygon_lonlat])

    def mask_clouds(img):
        scl = img.select('SCL')
        clear = scl.neq(3).And(scl.neq(8)).And(scl.neq(9)).And(scl.neq(10))
        return img.updateMask(clear)

    col = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
           .filterBounds(geom)
           .filterDate(start_date, end_date)
           .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', max_cloud))
           .map(mask_clouds))

    def per_image_stats(img):
        ndci = img.normalizedDifference(['B5', 'B4']).rename('ndci')
        ndti = img.normalizedDifference(['B4', 'B3']).rename('ndti')
        stats = ee.Image.cat([ndci, ndti]).reduceRegion(
            ee.Reducer.mean(), geom, scale=10, maxPixels=1e9
        )
        return ee.Feature(None, stats.set('date', img.date().format('YYYY-MM-dd')))

    features = col.map(per_image_stats).filter(ee.Filter.notNull(['ndci']))
    fc_info = features.getInfo()

    series = []
    for f in fc_info.get('features', []):
        props = f.get('properties', {})
        if 'ndci' not in props:
            continue
        series.append({"date": props.get('date'), "ndci": props.get('ndci'), "ndti": props.get('ndti')})
    series.sort(key=lambda s: s["date"])
    return series


def forecast_series(series, index_name, forecast_months=None):
    """Linear trend + (if the data supports it) monthly seasonality, with an
    explicit ±95% residual-based uncertainty band. See module docstring for
    the labelling requirement."""
    forecast_months = config.history.forecast_months if forecast_months is None else forecast_months

    points = [(p["date"], p.get(index_name)) for p in series if p.get(index_name) is not None]
    if len(points) < config.history.forecast_min_points:
        return {"status": "insufficient_data", "points_available": len(points),
                "min_points_required": config.history.forecast_min_points}

    dates = [datetime.fromisoformat(d) for d, _ in points]
    values = np.array([v for _, v in points], dtype=float)
    t0 = dates[0]
    x = np.array([(d - t0).days for d in dates], dtype=float)

    slope, intercept = np.polyfit(x, values, 1)
    trend = slope * x + intercept
    residuals = values - trend
    residual_std = float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 0.0

    # Only trust a monthly seasonal component if the series actually spans
    # enough distinct calendar months — otherwise it's fitting noise.
    months_present = {d.month for d in dates}
    use_seasonality = len(points) >= 18 and len(months_present) >= 6
    monthly_offset = {}
    if use_seasonality:
        buckets = {}
        for d, r in zip(dates, residuals):
            buckets.setdefault(d.month, []).append(r)
        monthly_offset = {m: float(np.mean(v)) for m, v in buckets.items()}
        deseasonalized = np.array([r - monthly_offset.get(d.month, 0.0) for d, r in zip(dates, residuals)])
        if len(deseasonalized) > 1:
            residual_std = float(np.std(deseasonalized, ddof=1))

    last_date = dates[-1]
    forecast_points = []
    for m in range(1, forecast_months + 1):
        f_date = last_date + timedelta(days=30 * m)  # approx month step; avoids calendar edge cases
        f_x = (f_date - t0).days
        f_trend = slope * f_x + intercept
        seasonal = monthly_offset.get(f_date.month, 0.0) if use_seasonality else 0.0
        point_estimate = f_trend + seasonal
        band = 1.96 * residual_std
        forecast_points.append({
            "date": f_date.date().isoformat(),
            "projected": round(float(point_estimate), 4),
            "lower": round(float(point_estimate - band), 4),
            "upper": round(float(point_estimate + band), 4),
        })

    return {
        "status": "ok",
        "index": index_name,
        "label": ("Projected trend under current conditions, ±95% uncertainty band "
                  "— not a prediction of what will happen."),
        "used_seasonality": use_seasonality,
        "history_points": len(points),
        "slope_per_day": float(slope),
        "residual_std": residual_std,
        "forecast": forecast_points,
    }
