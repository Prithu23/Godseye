"""
GODSEYE — Phase 2 report assets: reverse geocoding + satellite/street-view
stills for a classified point.

Reverse geocoding uses OpenStreetMap Nominatim (free, keyless) — consistent
with the OSM tiles already used on the map. Satellite/Street View stills use
Google Maps Platform, which needs config.report.google_maps_api_key (read
from the GOOGLE_MAPS_API_KEY env var). Without a key, both degrade to an
explicit "unavailable" result rather than emitting a broken/keyless URL.
"""

import requests

import config


def reverse_geocode(lat, lon):
    """Best-effort area/ward name for a point. Returns {"area_name": str|None, "raw": dict|None}."""
    try:
        resp = requests.get(
            config.report.nominatim_url,
            params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 16, "addressdetails": 1},
            headers={"User-Agent": config.report.nominatim_user_agent},
            timeout=8,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        return {"area_name": None, "raw": None}

    address = data.get("address", {})
    area_name = (
        address.get("suburb") or address.get("neighbourhood") or address.get("village")
        or address.get("town") or address.get("city_district") or address.get("city")
        or data.get("display_name")
    )
    return {"area_name": area_name, "raw": address}


def static_map_url(lat, lon):
    """Google Static Maps satellite still centred on the point. None if no API key configured."""
    if not config.report.google_maps_api_key:
        return None
    return (
        "https://maps.googleapis.com/maps/api/staticmap"
        f"?center={lat},{lon}&zoom={config.report.static_map_zoom}"
        f"&size={config.report.static_map_size}&maptype=satellite"
        f"&markers=color:red%7C{lat},{lon}"
        f"&key={config.report.google_maps_api_key}"
    )


def streetview_still(lat, lon):
    """Street View Static API still, with a metadata pre-check so we degrade
    gracefully instead of returning a broken image URL when no panorama
    exists near the point — common for lakes with no adjacent road coverage."""
    if not config.report.google_maps_api_key:
        return {"url": None, "available": False, "reason": "no_api_key"}

    try:
        meta = requests.get(
            "https://maps.googleapis.com/maps/api/streetview/metadata",
            params={"location": f"{lat},{lon}", "key": config.report.google_maps_api_key},
            timeout=8,
        )
        meta.raise_for_status()
        status = meta.json().get("status")
    except requests.RequestException:
        return {"url": None, "available": False, "reason": "metadata_request_failed"}

    if status != "OK":
        return {"url": None, "available": False, "reason": f"no_panorama ({status})"}

    url = (
        "https://maps.googleapis.com/maps/api/streetview"
        f"?size={config.report.streetview_size}&location={lat},{lon}"
        f"&fov={config.report.streetview_fov}&key={config.report.google_maps_api_key}"
    )
    return {"url": url, "available": True, "reason": None}
