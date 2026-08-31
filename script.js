const API_BASE = "http://127.0.0.1:8000";

let VERDICT_LEGEND = {};
let lastCheckedPoint = null;

function styleFor(verdict) {
    return VERDICT_LEGEND[verdict] || { color: "#8a8a8a", severity: 0, bbmp_line: "control_room" };
}

function checkWater() {
    document.getElementById("result").innerHTML = "⏳ Checking satellite data...";
    const lat = document.getElementById("lat").value;
    const lon = document.getElementById("lon").value;
    fetch(`${API_BASE}/check?lat=${lat}&lon=${lon}`)
        .then(res => res.json())
        .then(data => {
            const fill = document.getElementById("meter-fill");

            if (data.status !== "ok") {
                document.getElementById("result").innerHTML = `${data.verdict}`;
                fill.style.width = "0%";
                fill.style.backgroundColor = "gray";
                return;
            }

            const style = styleFor(data.verdict);

            document.getElementById("result").innerHTML =
                `The final verdict is ${data.verdict}<br>` +
                `NDCI (chlorophyll): ${data.ndci !== null && data.ndci !== undefined ? data.ndci.toFixed(3) : "n/a"} &nbsp; ` +
                `NDTI (turbidity): ${data.ndti !== null && data.ndti !== undefined ? data.ndti.toFixed(3) : "n/a"}<br>` +
                `Floating cover: ${(data.floating_fraction * 100).toFixed(1)}% &nbsp; ` +
                `Froth cover: ${(data.froth_fraction * 100).toFixed(1)}%`;

            fill.style.width = `${style.severity * 100}%`;
            fill.style.backgroundColor = style.color;

            lastCheckedPoint = { lat: data.lat, lon: data.lon };
            addClassifiedMarker(data);
        });
}

document.getElementById("api").addEventListener("click", () => {
    checkWater();
})

document.getElementById("lon").addEventListener("keydown", (event) => {
    if(event.key === "Enter"){
        checkWater();
    }
})

const map = L.map('map').setView([12.9819, 77.6217], 12);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png').addTo(map);

map.on("click", (e)=> {
    document.getElementById("lat").value = e.latlng.lat
    document.getElementById("lon").value = e.latlng.lng
    checkWater();
})

// ---------------------------------------------------------------------
// Phase 1 — classified points as a distinct-colour Leaflet layer + legend.
// Colours/severities come from GET /legend (config.py is the single source
// of truth), never hardcoded here.
// ---------------------------------------------------------------------

const classifiedLayer = L.layerGroup().addTo(map);

function addClassifiedMarker(data) {
    const style = styleFor(data.verdict);
    L.circleMarker([data.lat, data.lon], {
        radius: 9,
        weight: 2,
        color: "#ffffff",
        fillColor: style.color,
        fillOpacity: 0.9,
    })
    .bindPopup(
        `<strong>${data.verdict}</strong><br>` +
        `NDCI ${data.ndci !== null && data.ndci !== undefined ? data.ndci.toFixed(3) : "n/a"} &nbsp; ` +
        `NDTI ${data.ndti !== null && data.ndti !== undefined ? data.ndti.toFixed(3) : "n/a"}<br>` +
        `Floating ${(data.floating_fraction * 100).toFixed(1)}% &nbsp; ` +
        `Froth ${(data.froth_fraction * 100).toFixed(1)}%`
    )
    .addTo(classifiedLayer);
}

function buildLegendControl() {
    const legendControl = L.control({ position: "bottomright" });
    legendControl.onAdd = function () {
        const div = L.DomUtil.create("div", "map-legend");
        let rows = "";
        for (const verdict in VERDICT_LEGEND) {
            if (VERDICT_LEGEND[verdict].severity === 0) continue; // skip non-water/no-image rows
            rows += `<div class="legend-row">` +
                     `<span class="legend-swatch" style="background:${VERDICT_LEGEND[verdict].color}"></span>` +
                     `<span>${verdict}</span></div>`;
        }
        div.innerHTML = rows;
        L.DomEvent.disableClickPropagation(div);
        return div;
    };
    legendControl.addTo(map);
}

fetch(`${API_BASE}/legend`)
    .then(res => res.json())
    .then(data => {
        VERDICT_LEGEND = data;
        buildLegendControl();
    });

// ---------------------------------------------------------------------
// Phase 2 — report card: reverse-geocoded area, satellite/street-view
// stills (each may be unavailable — no API key or no panorama nearby),
// and the verdict dict, for the last classified point.
// ---------------------------------------------------------------------

function fmt(n, digits) {
    return (n !== null && n !== undefined) ? n.toFixed(digits) : "n/a";
}

document.getElementById("report-btn").addEventListener("click", () => {
    const card = document.getElementById("report-card");
    if (!lastCheckedPoint) {
        card.hidden = false;
        card.innerHTML = "Check a location first.";
        return;
    }
    card.hidden = false;
    card.innerHTML = "Building report…";

    fetch(`${API_BASE}/report`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat: lastCheckedPoint.lat, lon: lastCheckedPoint.lon }),
    })
        .then(res => res.json())
        .then(renderReportCard)
        .catch(() => { card.innerHTML = "Could not build report — is the backend running?"; });
});

function renderReportCard(rpt) {
    const card = document.getElementById("report-card");
    const v = rpt.verdict;
    const style = styleFor(v.verdict);
    const areaName = (rpt.location && rpt.location.area_name) ? rpt.location.area_name : "Unknown area";

    let imagesHtml = "";
    if (rpt.satellite_still_url) {
        imagesHtml += `<img src="${rpt.satellite_still_url}" alt="Satellite still" class="report-img">`;
    } else {
        imagesHtml += `<div class="report-img-fallback">Satellite still unavailable (no Google Maps API key configured)</div>`;
    }
    if (rpt.streetview && rpt.streetview.available) {
        imagesHtml += `<img src="${rpt.streetview.url}" alt="Street View still" class="report-img">`;
    } else {
        const reason = rpt.streetview ? rpt.streetview.reason : "unavailable";
        imagesHtml += `<div class="report-img-fallback">Street View unavailable (${reason})</div>`;
    }

    const bbmp = rpt.bbmp_report;
    const lineLabel = bbmp && bbmp.line === "cleanliness" ? "BBMP Cleanliness" : "BBMP Control Room";

    card.innerHTML = `
        <div class="report-header" style="border-left-color:${style.color}">
            <div class="report-area">${areaName}</div>
            <div class="report-verdict">${v.verdict}</div>
        </div>
        <div class="report-images">${imagesHtml}</div>
        <div class="report-stats">
            NDCI ${fmt(v.ndci, 3)} &nbsp; NDTI ${fmt(v.ndti, 3)}<br>
            Floating ${fmt((v.floating_fraction || 0) * 100, 1)}% &nbsp;
            Froth ${fmt((v.froth_fraction || 0) * 100, 1)}%<br>
            <span class="report-timestamp">${rpt.generated_at}</span>
        </div>
        ${bbmp ? `
        <div class="report-actions">
            <a class="whatsapp-btn" href="${bbmp.url}" target="_blank" rel="noopener">
                Report to ${lineLabel} on WhatsApp
            </a>
        </div>
        <div class="whatsapp-note">
            Opens WhatsApp with the report pre-filled — you choose whether to send it.
            Control room phone: ${bbmp.control_room_tel}.
        </div>` : ""}
    `;
}

document.getElementById("history-btn").addEventListener("click", () => {
    document.getElementById("history-panel").hidden = false;
});

document.getElementById("history-close").addEventListener("click", () => {
    document.getElementById("history-panel").hidden = true;
});

// ---------------------------------------------------------------------
// Phase 4 — lake history + trend. Shift+drag on the map reuses Leaflet's
// built-in box-zoom gesture (map.on('boxzoomend')) rather than a custom
// drag handler. Lakes come from Overpass (named natural=water polygons,
// looked up — not detected from imagery); the forecast is always rendered
// with its label and uncertainty band, never as a bare prediction.
// ---------------------------------------------------------------------

let lakeBoundaryLayer = null;

map.on("boxzoomend", (e) => {
    document.getElementById("history-panel").hidden = false;
    fetchLakesInBounds(e.boxZoomBounds);
});

function fetchLakesInBounds(bounds) {
    const body = document.getElementById("history-body");
    body.innerHTML = "Searching for lakes…";

    fetch(`${API_BASE}/lakes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            south: bounds.getSouth(), west: bounds.getWest(),
            north: bounds.getNorth(), east: bounds.getEast(),
        }),
    })
        .then(res => res.json())
        .then(renderLakeList)
        .catch(() => { body.innerHTML = "Could not reach the backend."; });
}

function renderLakeList(data) {
    const body = document.getElementById("history-body");

    if (data.status === "bbox_too_large") {
        body.innerHTML = `Selected area is too large (max ${data.max_bbox_deg2} deg²) — try a smaller box.`;
        return;
    }
    if (data.status === "overpass_error") {
        body.innerHTML = "Lake lookup failed — the public OpenStreetMap Overpass service can be slow or briefly unavailable. Try again in a moment, or a smaller area.";
        return;
    }
    if (!data.lakes || data.lakes.length === 0) {
        body.innerHTML = "No named lakes found in that area.";
        return;
    }

    let html = "";
    data.lakes.forEach((lake, i) => {
        html += `<div class="lake-item" data-index="${i}"><span class="lake-item-name">${lake.name}</span></div>`;
    });
    html += `<div id="lake-detail"></div>`;
    body.innerHTML = html;

    body.querySelectorAll(".lake-item").forEach(el => {
        el.addEventListener("click", () => {
            body.querySelectorAll(".lake-item").forEach(x => x.classList.remove("active"));
            el.classList.add("active");
            showLakeDetail(data.lakes[parseInt(el.dataset.index, 10)]);
        });
    });
}

function showLakeDetail(lake) {
    const detail = document.getElementById("lake-detail");
    detail.innerHTML = "Loading history…";

    if (lakeBoundaryLayer) map.removeLayer(lakeBoundaryLayer);
    const latlngs = lake.polygon.map(([lon, lat]) => [lat, lon]);
    lakeBoundaryLayer = L.polygon(latlngs, { color: "#4f8a63", weight: 2, fillOpacity: 0.1 }).addTo(map);
    map.fitBounds(lakeBoundaryLayer.getBounds(), { maxZoom: 15 });

    fetch(`${API_BASE}/history`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ polygon: lake.polygon }),
    })
        .then(res => res.json())
        .then(data => renderHistoryChart(detail, lake, data))
        .catch(() => { detail.innerHTML = "Could not load history."; });
}

function buildLineChartSVG(series, forecast, indexKey, color) {
    const width = 280, height = 140, padding = 24;
    const historyPoints = series
        .filter(p => p[indexKey] !== null && p[indexKey] !== undefined)
        .map(p => ({ t: new Date(p.date).getTime(), v: p[indexKey] }));

    if (historyPoints.length === 0) {
        return `<div class="report-img-fallback">No data</div>`;
    }

    const forecastPoints = (forecast && forecast.status === "ok")
        ? forecast.forecast.map(f => ({ t: new Date(f.date).getTime(), v: f.projected, lower: f.lower, upper: f.upper }))
        : [];

    const allT = historyPoints.map(p => p.t).concat(forecastPoints.map(p => p.t));
    const allV = historyPoints.map(p => p.v).concat(forecastPoints.flatMap(p => [p.lower, p.upper]));
    const tMin = Math.min(...allT), tMax = Math.max(...allT);
    const vMin = Math.min(...allV), vMax = Math.max(...allV);
    const vPad = (vMax - vMin) * 0.1 || 0.05;

    const x = t => padding + ((t - tMin) / ((tMax - tMin) || 1)) * (width - 2 * padding);
    const y = v => height - padding - ((v - (vMin - vPad)) / (((vMax + vPad) - (vMin - vPad)) || 1)) * (height - 2 * padding);

    const historyPath = historyPoints.map((p, i) => `${i === 0 ? "M" : "L"} ${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`).join(" ");

    let forecastPath = "";
    let bandPath = "";
    if (forecastPoints.length > 0) {
        const lastHist = historyPoints[historyPoints.length - 1];
        const chain = [{ t: lastHist.t, v: lastHist.v, lower: lastHist.v, upper: lastHist.v }, ...forecastPoints];
        forecastPath = chain.map((p, i) => `${i === 0 ? "M" : "L"} ${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`).join(" ");
        const upperPath = chain.map((p, i) => `${i === 0 ? "M" : "L"} ${x(p.t).toFixed(1)} ${y(p.upper).toFixed(1)}`).join(" ");
        const lowerPath = [...chain].reverse().map(p => `L ${x(p.t).toFixed(1)} ${y(p.lower).toFixed(1)}`).join(" ");
        bandPath = `${upperPath} ${lowerPath} Z`;
    }

    return `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet">
        ${bandPath ? `<path d="${bandPath}" fill="${color}" fill-opacity="0.15" stroke="none"/>` : ""}
        <path d="${historyPath}" fill="none" stroke="${color}" stroke-width="2"/>
        ${forecastPath ? `<path d="${forecastPath}" fill="none" stroke="${color}" stroke-width="1.5" stroke-dasharray="4,3"/>` : ""}
    </svg>`;
}

function renderHistoryChart(container, lake, data) {
    const ndciChart = buildLineChartSVG(data.series, data.forecast_ndci, "ndci", "#1f7fc9");
    const ndtiChart = buildLineChartSVG(data.series, data.forecast_ndti, "ndti", "#c98a1f");

    let forecastNote = "";
    const f = data.forecast_ndci;
    if (f && f.status === "ok") {
        forecastNote = `<div class="forecast-note">${f.label}</div>`;
    } else if (f && f.status === "insufficient_data") {
        forecastNote = `<div class="forecast-note">Not enough cloud-free scenes yet for a trend forecast (${f.points_available}/${f.min_points_required} points).</div>`;
    }

    container.innerHTML = `
        <div class="chart-wrap">
            <strong>${lake.name} — NDCI (chlorophyll)</strong>
            ${ndciChart}
            <div class="chart-legend">
                <span class="chart-legend-item"><span class="chart-legend-swatch" style="background:#1f7fc9"></span>history</span>
                <span class="chart-legend-item"><span class="chart-legend-swatch" style="background:#1f7fc9;opacity:.4"></span>projected ± band</span>
            </div>
        </div>
        <div class="chart-wrap">
            <strong>${lake.name} — NDTI (turbidity)</strong>
            ${ndtiChart}
        </div>
        ${forecastNote}
    `;
}
