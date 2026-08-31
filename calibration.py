"""
GODSEYE — Phase 3: KSPCB ground-truth match-up pipeline. SCAFFOLD ONLY.

Ingests KSPCB station samples (date, lat, lon, parameter, value) from
data/kspcb_samples.csv, and for each sample pulls the nearest cloud-free S2
composite within ±max_days_apart days of the sample date, then samples the
relevant index (NDCI for chlorophyll-type parameters, NDTI for turbidity-type
parameters) at the station coordinate. The paired table (index <-> ground
truth) is written to disk, and per-parameter pair counts are reported.

This module deliberately does NOT fit a regression. NDCI->chl-a and
NDTI->turbidity are only defensible once there are enough pairs per
parameter (config.calibration.min_pairs_to_fit) — that call is for human
review of the counts this reports, not something to automate. Until a
regression is actually fit and reviewed, any "concentration" derived from
these indices elsewhere in the app must stay labelled "estimated,
uncalibrated".

Expected CSV schema (data/kspcb_samples.csv):
    date,lat,lon,parameter,value
    2025-03-14,12.9819,77.6217,chlorophyll-a,18.4
    2025-03-14,12.9819,77.6217,turbidity,22.1
"date" is an ISO date (YYYY-MM-DD). "parameter" is matched case-insensitively
against PARAMETER_INDEX_MAP below; unrecognised parameters are skipped and
counted, not silently dropped.
"""

import csv
import json
import os
from datetime import datetime

import ee

import config
import engine


PARAMETER_INDEX_MAP = {
    "chlorophyll-a": "ndci",
    "chl-a": "ndci",
    "chlorophyll": "ndci",
    "turbidity": "ndti",
    "ntu": "ndti",
}


def _index_for_parameter(parameter):
    return PARAMETER_INDEX_MAP.get(parameter.strip().lower())


def load_samples(csv_path):
    """Read KSPCB samples. Malformed rows are skipped and don't crash ingest."""
    samples = []
    if not os.path.exists(csv_path):
        return samples
    with open(csv_path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                datetime.fromisoformat(row["date"].strip())  # validate format early
                samples.append({
                    "date": row["date"].strip(),
                    "lat": float(row["lat"]),
                    "lon": float(row["lon"]),
                    "parameter": row["parameter"].strip(),
                    "value": float(row["value"]),
                })
            except (KeyError, ValueError):
                continue
    return samples


def _composite_within_days(lat, lon, sample_date, max_days_apart, max_cloud=None, buffer_m=None):
    """Cloud-masked median composite over [sample_date - N days, sample_date + N days] —
    a direct ±N-day window, not the month-anchored window classify_water uses."""
    max_cloud = config.engine.default_max_cloud if max_cloud is None else max_cloud
    buffer_m = config.engine.default_buffer_m if buffer_m is None else buffer_m

    aoi = ee.Geometry.Point([lon, lat]).buffer(buffer_m)
    center = ee.Date(sample_date)
    start = center.advance(-max_days_apart, 'day')
    end = center.advance(max_days_apart, 'day')

    def mask_clouds(img):
        scl = img.select('SCL')
        clear = scl.neq(3).And(scl.neq(8)).And(scl.neq(9)).And(scl.neq(10))
        return img.updateMask(clear)

    col = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
           .filterBounds(aoi)
           .filterDate(start, end)
           .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', max_cloud))
           .map(mask_clouds))

    return col.median(), col.size()


def _sample_index_at_point(lat, lon, sample_date, index_name, max_days_apart):
    composite, size = _composite_within_days(lat, lon, sample_date, max_days_apart)
    if size.getInfo() == 0:
        return None
    img = engine._indices(composite)  # reuse the corrected index math — don't reimplement it
    zone = ee.Geometry.Point([lon, lat]).buffer(config.engine.default_buffer_m)
    stats = img.select(index_name).reduceRegion(
        ee.Reducer.mean(), zone, scale=10, maxPixels=1e9
    ).getInfo()
    return stats.get(index_name)


def build_matchup_table(csv_path=None, output_path=None, max_days_apart=None):
    csv_path = csv_path or config.calibration.kspcb_csv_path
    output_path = output_path or config.calibration.matchup_output_path
    max_days_apart = (config.calibration.max_days_apart
                       if max_days_apart is None else max_days_apart)

    samples = load_samples(csv_path)

    pairs = []
    skipped_unmapped_parameter = 0
    skipped_no_cloud_free_image = 0

    for s in samples:
        index_name = _index_for_parameter(s["parameter"])
        if index_name is None:
            skipped_unmapped_parameter += 1
            continue
        index_value = _sample_index_at_point(s["lat"], s["lon"], s["date"], index_name, max_days_apart)
        if index_value is None:
            skipped_no_cloud_free_image += 1
            continue
        pairs.append({
            "date": s["date"], "lat": s["lat"], "lon": s["lon"],
            "parameter": s["parameter"], "ground_truth_value": s["value"],
            "index_name": index_name, "index_value": index_value,
        })

    if pairs:
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, "w", newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(pairs[0].keys()))
            writer.writeheader()
            writer.writerows(pairs)

    counts_by_parameter = {}
    for p in pairs:
        counts_by_parameter[p["parameter"]] = counts_by_parameter.get(p["parameter"], 0) + 1

    return {
        "status": "scaffold_only",
        "note": ("Regression NOT fit — for review. Any concentration derived from NDCI/NDTI "
                 "elsewhere must stay labelled 'estimated, uncalibrated' until a regression "
                 "is actually fit against this table and reviewed."),
        "csv_path": csv_path,
        "total_samples_ingested": len(samples),
        "skipped_unmapped_parameter": skipped_unmapped_parameter,
        "skipped_no_cloud_free_image": skipped_no_cloud_free_image,
        "usable_pairs": len(pairs),
        "pairs_by_parameter": counts_by_parameter,
        "adequate_for_regression": {
            param: count >= config.calibration.min_pairs_to_fit
            for param, count in counts_by_parameter.items()
        },
        "min_pairs_to_fit": config.calibration.min_pairs_to_fit,
        "output_csv": output_path if pairs else None,
    }


if __name__ == "__main__":
    print(json.dumps(build_matchup_table(), indent=2))
