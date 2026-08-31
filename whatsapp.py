"""
GODSEYE — Phase 5: BBMP report-out via WhatsApp click-to-chat.

Uses the WhatsApp click-to-chat deep link (wa.me/<number>?text=...), NOT the
WhatsApp Business API — no opt-in is required, and a human stays in the loop
(the citizen still has to open the chat and hit send; nothing is sent on
their behalf automatically). Routes to config.bbmp.cleanliness_wa by default
for garbage/froth/dumping-type verdicts (per config.VERDICT_STYLES' bbmp_line
routing), falling back to config.bbmp.control_room_wa otherwise.

NOTE: BBMP_CLEANLINESS_WA / BBMP_CONTROL_ROOM_WA / BBMP_CONTROL_ROOM_TEL in
config.py are civic contact numbers sourced from public BBMP helpline
listings at the time this was written. These change over time and are NOT a
stable API — re-verify them before any public release of this feature.
"""

from datetime import datetime
from urllib.parse import quote

import config


def build_whatsapp_report(verdict, area_name):
    """verdict: a classify_water() dict. area_name: from reverse geocoding,
    may be None. Returns the routing decision, the wa.me deep link, and the
    prefilled message (so the frontend/tests can show it without re-deriving)."""
    style = config.VERDICT_STYLES.get(verdict.get("verdict"), config.DEFAULT_VERDICT_STYLE)
    line = style.bbmp_line
    number = config.bbmp.cleanliness_wa if line == "cleanliness" else config.bbmp.control_room_wa

    area = area_name or "unknown area"
    timestamp = datetime.utcnow().isoformat(timespec="seconds") + "Z"

    lines = [
        "GODSEYE water-quality report",
        f"Area: {area}",
        f"Location: {verdict.get('lat')}, {verdict.get('lon')}",
        f"Classification: {verdict.get('verdict')}",
    ]
    if verdict.get("ndci") is not None:
        lines.append(f"NDCI (chlorophyll): {verdict['ndci']:.3f}")
    if verdict.get("ndti") is not None:
        lines.append(f"NDTI (turbidity): {verdict['ndti']:.3f}")
    if verdict.get("floating_fraction") is not None:
        lines.append(f"Floating surface cover: {verdict['floating_fraction'] * 100:.1f}%")
    if verdict.get("froth_fraction") is not None:
        lines.append(f"Froth cover: {verdict['froth_fraction'] * 100:.1f}%")
    lines.append(f"Observed: {timestamp}")
    lines.append("(Automated satellite-based estimate — for verification, not a lab measurement.)")

    message = "\n".join(lines)
    url = f"https://wa.me/{config.bbmp.country_code}{number}?text={quote(message)}"

    return {
        "line": line,
        "number": number,
        "url": url,
        "message": message,
        "control_room_tel": config.bbmp.control_room_tel,
    }
