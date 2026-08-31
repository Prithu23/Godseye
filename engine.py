"""
GODSEYE — water-surface classification engine.

Two-stage masking: the lake FOOTPRINT (surface-independent, MNDWI ∪ JRC
permanent water) is separated from the OPEN-WATER subset. Chlorophyll/
turbidity are read over open water; debris/vegetation over floating pixels;
floating_fraction is the primary regime switch. This fixes the old single-mask
bug where floating material (high NIR) made NDWI go negative and got deleted
by the same mask meant to detect it.

end_date is always a caller-supplied parameter — see config.py / app.py for
where the default (today, computed at request time) is threaded in. Never
hardcode a date here.

Every threshold below is sourced from config.EngineSettings (#CALIB —
provisional heuristics; Phase 3's KSPCB match-up is what calibrates them).

classify_water always returns a dict, including no-water / no-image cases.

Auth note: ee.Initialize(project=...) works for interactive use. In a
production backend, initialize with a service account instead.
"""

import ee

import config

ee.Initialize(project=config.engine.ee_project)

# Sentinel-2 SR is scaled reflectance (0–10000). Normalized-difference indices
# are scale-invariant; FDI and brightness are in these scaled units, so the
# raw-magnitude thresholds (B8, bright, fdi) live in that space.

# S2 band centre wavelengths (nm): B3=560 B4=665 B5=705 B6=740 B8=833 B11=1614


# --------------------------------------------------------------------------- #
#  Composite: cloud-masked median over a window ENDING at `end_date`
# --------------------------------------------------------------------------- #
def get_composite(lon, lat, end_date, months_back=None, max_cloud=None, buffer_m=None):
    months_back = config.engine.default_months_back if months_back is None else months_back
    max_cloud = config.engine.default_max_cloud if max_cloud is None else max_cloud
    buffer_m = config.engine.default_buffer_m if buffer_m is None else buffer_m

    aoi = ee.Geometry.Point([lon, lat]).buffer(buffer_m)
    end = ee.Date(end_date)
    start = end.advance(-months_back, 'month')

    def mask_clouds(img):
        scl = img.select('SCL')
        # SCL classes to drop: 3 shadow, 8 cloud-medium, 9 cloud-high, 10 cirrus
        clear = scl.neq(3).And(scl.neq(8)).And(scl.neq(9)).And(scl.neq(10))
        return img.updateMask(clear)

    col = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
           .filterBounds(aoi)
           .filterDate(start, end)
           .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', max_cloud))
           .map(mask_clouds))

    return col.median(), aoi, col.size()


# --------------------------------------------------------------------------- #
#  Indices
# --------------------------------------------------------------------------- #
def _indices(img):
    ndci = img.normalizedDifference(['B5', 'B4']).rename('ndci')   # chlorophyll
    ndti = img.normalizedDifference(['B4', 'B3']).rename('ndti')   # turbidity
    ndvi = img.normalizedDifference(['B8', 'B4']).rename('ndvi')   # vegetation
    mndwi = img.normalizedDifference(['B3', 'B11']).rename('mndwi')  # water extent

    # FDI (Biermann et al. 2020): baseline-subtracted NIR.
    #   base = R_RE + (R_SWIR - R_RE) * (λ_NIR - λ_RE) / (λ_SWIR - λ_RE)
    # NOTE: the factor is kept at config.engine.fdi_factor (1.636) so the
    # existing fdi_debris_min threshold stays valid. But for B6/B8/B11 the
    # wavelength ratio is (833-740)/(1614-740) ≈ 0.107, not 1.636 — so 1.636
    # implies a different band triplet than the code uses. #CALIB: reconcile
    # the factor with the bands against Biermann 2020, THEN re-tune
    # fdi_debris_min. Changing the factor without re-tuning will silently
    # break classification.
    nir = img.select('B8')
    re = img.select('B6')
    swir = img.select('B11')
    base = re.add(swir.subtract(re).multiply(config.engine.fdi_factor))
    fdi = nir.subtract(base).rename('fdi')

    bright = img.select(['B2', 'B3', 'B4']).reduce(ee.Reducer.mean()).rename('bright')

    return img.addBands([ndci, ndti, ndvi, mndwi, fdi, bright])


# --------------------------------------------------------------------------- #
#  Two-stage masks
# --------------------------------------------------------------------------- #
def _masks(img):
    # FOOTPRINT — is this pixel part of the lake, regardless of surface cover?
    # MNDWI (green vs SWIR) is more robust than NDWI over turbid/algae water.
    # Union with JRC permanent water so mat-/scum-covered pixels (which can fail
    # MNDWI because thick surface material reflects SWIR) are still included.
    jrc = ee.Image('JRC/GSW1_4/GlobalSurfaceWater').select('occurrence')
    permanent = jrc.gte(config.engine.jrc_occurrence_min).unmask(0)
    footprint = img.select('mndwi').gt(0).Or(permanent)

    # FLOATING material — within footprint, high NIR = something on the surface
    # (algae mat / hyacinth / debris / scum). The pixels the old mask deleted.
    floating = footprint.And(img.select('B8').gt(config.engine.floating_b8_threshold))

    # FROTH / foam — within footprint: bright, non-vegetated, non-chlorophyll.
    froth = (footprint
             .And(img.select('bright').gt(config.engine.froth_bright_threshold))
             .And(img.select('ndvi').lt(config.engine.froth_ndvi_max))
             .And(img.select('ndci').lt(config.engine.froth_ndci_max)))

    open_water = footprint.And(img.select('B8').lte(config.engine.floating_b8_threshold))
    return footprint, floating, open_water, froth


# --------------------------------------------------------------------------- #
#  Classify — ONE reduceRegion, always returns a dict
# --------------------------------------------------------------------------- #
def classify_water(lon, lat, end_date, radius_m=None, months_back=None):
    """end_date is required — callers must thread through a real date
    (typically 'today', computed at request time), never a hardcoded one."""
    radius_m = config.engine.default_radius_m if radius_m is None else radius_m
    months_back = config.engine.default_months_back if months_back is None else months_back

    composite, _, size = get_composite(lon, lat, end_date, months_back)

    # Empty collection -> median() has no bands -> guard before building indices.
    if size.getInfo() == 0:
        return {"status": "no_image", "verdict": "No clear image in window",
                "lon": lon, "lat": lat, "end_date": end_date}

    img = _indices(composite)
    footprint, floating, open_water, froth = _masks(img)
    foot_mask = footprint.selfMask()

    stack = ee.Image.cat([
        img.select('ndci').updateMask(open_water),                 # water column
        img.select('ndti').updateMask(open_water),                 # water column
        img.select('fdi').updateMask(floating.selfMask()),         # floating only
        img.select('ndvi').updateMask(floating.selfMask()),        # floating only
        floating.updateMask(foot_mask).rename('float_frac'),       # mean -> fraction
        froth.updateMask(foot_mask).rename('froth_frac'),          # mean -> fraction
        foot_mask.rename('foot'),                                  # count -> lake size
    ])

    zone = ee.Geometry.Point([lon, lat]).buffer(radius_m)
    reducer = ee.Reducer.mean().combine(ee.Reducer.count(), sharedInputs=True)
    stats = stack.reduceRegion(reducer, zone, scale=10, maxPixels=1e9).getInfo()

    return _verdict(stats, lon, lat, end_date)


def _verdict(s, lon, lat, end_date):
    out = {"lon": lon, "lat": lat, "end_date": end_date, "status": "ok"}

    if (s.get('foot_count') or 0) < config.engine.min_footprint_pixels:
        out.update(status="no_water", verdict="No water detected")
        return out

    ndci = s.get('ndci_mean')
    ndti = s.get('ndti_mean')
    fdi = s.get('fdi_mean')
    ndvi = s.get('ndvi_mean')
    ffrac = s.get('float_frac_mean') or 0.0
    froth = s.get('froth_frac_mean') or 0.0

    out.update(ndci=ndci, ndti=ndti, fdi=fdi, ndvi=ndvi,
               floating_fraction=round(ffrac, 3), froth_fraction=round(froth, 3))

    # Exhaustive decision tree — every path ends in a verdict (no dead zones).
    if froth > config.engine.froth_fraction_threshold:
        out["verdict"] = "Froth / foam"
    elif ffrac > config.engine.float_cover_threshold:
        if ndvi is not None and ndvi > config.engine.hyacinth_ndvi_min:
            out["verdict"] = "Floating vegetation (water hyacinth)"
        elif ndci is not None and ndci > config.engine.algae_mat_ndci_min:
            out["verdict"] = "Floating algae mat"
        elif fdi is not None and fdi > config.engine.fdi_debris_min:
            out["verdict"] = "Floating debris / plastic"
        else:
            out["verdict"] = "Surface material (unclassified)"
    else:                                               # mostly open water
        if ndci is not None and ndci > config.engine.bloom_ndci_min:
            out["verdict"] = "Algal bloom"
        elif ndti is not None and ndti > config.engine.turbid_ndti_min:
            out["verdict"] = "Turbid / sediment"
        elif ndci is not None:
            out["verdict"] = "Clean-ish"
        else:
            out["verdict"] = "Indeterminate (no open water sampled)"
    return out


if __name__ == "__main__":
    import datetime
    today = datetime.date.today().isoformat()
    for name, lat, lon in [("Bellandur", 12.93417, 77.66278),
                           ("Jakkur", 13.084972, 77.611306),
                           ("Ulsoor", 12.9819, 77.6217)]:
        print(name, classify_water(lon, lat, end_date=today, radius_m=1500))
