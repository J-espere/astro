"""Turn engine objects into JSON the browser can draw.

This module adds no doctrine and makes no decisions. Where the engine reports a
substitution, a seeded value, an omission or a disagreement, that reaches the
page intact: the UI's job is to show it, not to tidy it away.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .. import ephem
from ..doctrine import aspects, compare, pack
from ..ephem.houses import HouseSystem, HouseSystemUndefined, house_of_whole_sign, houses

# Points a pack may list that ephem/ cannot compute yet. Never dropped quietly.
NOT_YET_COMPUTED = ("part_of_fortune", "lot_of_fortune", "lot_of_spirit", "aries_point")

_TEXT = "\ufe0e"   # force text presentation; several of these default to emoji
GLYPHS = {
    "sun": "\u2609", "moon": "\u263d", "mercury": "\u263f", "venus": "\u2640" + _TEXT,
    "mars": "\u2642" + _TEXT, "jupiter": "\u2643", "saturn": "\u2644",
    "uranus": "\u2645", "neptune": "\u2646", "pluto": "\u2647", "chiron": "\u26b7" + _TEXT,
    "true_node": "\u260a", "mean_node": "\u260a",
    "true_south_node": "\u260b", "mean_south_node": "\u260b",
    "asc": "AC", "dsc": "DC", "mc": "MC", "ic": "IC",
}

# U+FE0E is the text-presentation selector. Without it a browser renders the
# sign glyphs as colour emoji, which fights every other mark on the wheel.
SIGN_GLYPHS = [chr(code) + "\ufe0e" for code in range(0x2648, 0x2654)]

ELEMENTS = ["fire", "earth", "air", "water"] * 3


class ChartError(Exception):
    """Bad input, reported to the page rather than swallowed."""


def parse_moment(date: str, time: str, tz: str) -> tuple[dt.datetime, float]:
    try:
        local = dt.datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ChartError(f"could not read '{date} {time}' as a date and time") from exc
    try:
        return ephem.chart_moment(local, tz)
    except ephem.timeline.TimeError as exc:
        raise ChartError(str(exc)) from exc
    except Exception as exc:  # unknown zone
        raise ChartError(f"time zone problem: {exc}") from exc


def format_degree(longitude: float) -> str:
    within = longitude % 30
    degree = int(within)
    minutes = (within - degree) * 60
    return f"{degree}\u00b0{minutes:05.2f}'"


def frame_payload(
    jd: float, lat: float, lon: float, system: str, *, allow_fallback: bool
) -> dict[str, Any]:
    try:
        chosen = HouseSystem[system.upper()]
    except KeyError as exc:
        raise ChartError(f"unknown house system '{system}'") from exc
    try:
        frame = houses(jd, lat, lon, chosen)
        undefined = None
    except HouseSystemUndefined as exc:
        if not allow_fallback:
            # The refusal IS the answer. The page offers the fallback as a
            # choice rather than taking it on the user's behalf.
            raise ChartError(
                f"{exc} -- no house system was substituted. Choose another "
                f"system, or opt in to the Porphyry fallback."
            ) from exc
        frame = houses(jd, lat, lon, chosen, fallback=HouseSystem.PORPHYRY)
        undefined = str(exc)
    return {
        "system": frame.system.name.lower(),
        "requested_system": frame.requested_system.name.lower(),
        "substituted": frame.substituted,
        "undefined_reason": undefined,
        "cusps": list(frame.cusps),
        "spans": [frame.span(i) for i in range(1, 13)],
        "angles": dict(frame.angles),
        "_frame": frame,
    }


def chart_payload(
    jd: float, lat: float, lon: float, *, system: str, allow_fallback: bool
) -> dict[str, Any]:
    frame_data = frame_payload(jd, lat, lon, system, allow_fallback=allow_fallback)
    frame = frame_data.pop("_frame")
    sun = ephem.position(jd, "sun").longitude
    names = ephem.CLASSICAL_TEN + ("chiron", "true_node", "true_south_node")
    bodies = []
    for name in names:
        place = ephem.position(jd, name)
        bodies.append(
            {
                "name": name,
                "glyph": GLYPHS.get(name, name[:2]),
                "longitude": place.longitude,
                "latitude": place.reading.latitude,
                "sign": place.sign,
                "sign_index": place.sign_index,
                "degree": format_degree(place.longitude),
                "speed": place.speed,
                "retrograde": place.retrograde,
                "house": frame.house_of(place.longitude),
                "solar_house": house_of_whole_sign(place.longitude, sun),
            }
        )
    provenance = [
        {
            "slot": f.slot,
            "file": f.path,
            "jpl_denum": f.jpl_denum,
            "sha256": f.sha256[:12],
            "size_bytes": f.size_bytes,
        }
        for f in ephem.file_provenance()
    ]
    return {
        "julian_day": jd,
        "bodies": bodies,
        "frame": frame_data,
        "sign_glyphs": SIGN_GLYPHS,
        "elements": ELEMENTS,
        "ephemeris": provenance,
    }


def _points_for(school: pack.Pack, jd: float, angles: dict[str, float]) -> tuple[
    dict[str, aspects.Point], list[str]
]:
    skipped = [n for n in school.bodies() if school.resolve_body(n) in NOT_YET_COMPUTED]
    names = tuple(n for n in school.ephemeris_bodies() if n not in NOT_YET_COMPUTED)
    points = {
        name: aspects.Point.of(place)
        for name, place in ephem.positions(jd, names).items()
    }
    for label, longitude in angles.items():
        points[label] = aspects.Point.angle(label, longitude)
    return points, skipped


def contact_payload(hit: aspects.Contact) -> dict[str, Any]:
    return {
        "a": hit.a,
        "b": hit.b,
        "a_glyph": GLYPHS.get(hit.a, hit.a),
        "b_glyph": GLYPHS.get(hit.b, hit.b),
        "aspect": hit.aspect.name,
        "angle": hit.aspect.angle,
        "class": hit.aspect.klass,
        "weight": hit.aspect.weight,
        "separation": hit.separation,
        "offset": hit.offset,
        "phase": hit.phase,
        "strength": hit.strength,
        "moving": hit.moving,
        "kind": hit.kind,
        "redundant_with": hit.redundant_with,
        "surfaced_because": hit.surfaced_because,
        "window": {
            "lead": hit.window.lead,
            "lag": hit.window.lag,
            "peak": hit.window.peak,
            "amplitude": hit.window.amplitude,
            "basis": hit.window.basis,
            "seeded": hit.window.seeded,
            "substituted": hit.window.substituted,
            "note": hit.window.note,
        },
    }


def reading_payload(
    school: pack.Pack, jd: float, angles: dict[str, float]
) -> dict[str, Any]:
    points, skipped = _points_for(school, jd, angles)
    reading = aspects.aspectarian(school, points)
    return {
        "pack_id": reading.pack_id,
        "pack_name": reading.pack_name,
        "window_model": school.window_model,
        "delineation_frame": school.delineation_frame(),
        "node_type": school.node_type,
        "contacts": [contact_payload(c) for c in reading.contacts],
        "distinct_count": len(reading.distinct),
        "mirror_count": len(reading.mirrors),
        "omissions": [
            {"a": o.a, "b": o.b, "kind": o.kind, "reason": o.reason}
            for o in reading.omissions
        ],
        "disclosures": [
            {"kind": d.kind, "where": d.where, "detail": d.detail}
            for d in reading.disclosures
        ],
        "not_computed": skipped,
    }


def transit_payload(
    school: pack.Pack, natal_jd: float, transit_jd: float, angles: dict[str, float]
) -> dict[str, Any]:
    natal_points, skipped = _points_for(school, natal_jd, angles)
    moving_points, _ = _points_for(school, transit_jd, {})
    natal_fixed = {
        f"natal {name}": aspects.Point(
            name=f"natal {name}", longitude=p.longitude, speed=None, kind="natal"
        )
        for name, p in natal_points.items()
    }
    reading = aspects.transits(school, moving_points, natal_fixed)
    return {
        "pack_id": reading.pack_id,
        "pack_name": reading.pack_name,
        "contacts": [contact_payload(c) for c in reading.contacts],
        "distinct_count": len(reading.distinct),
        "mirror_count": len(reading.mirrors),
        "omissions": [
            {"a": o.a, "b": o.b, "kind": o.kind, "reason": o.reason}
            for o in reading.omissions
        ],
        "disclosures": [
            {"kind": d.kind, "where": d.where, "detail": d.detail}
            for d in reading.disclosures
        ],
        "not_computed": skipped,
        "moving": [
            {
                "name": name,
                "glyph": GLYPHS.get(name, name[:2]),
                "longitude": p.longitude,
                "degree": format_degree(p.longitude),
                "sign": p.sign,
                "retrograde": p.retrograde,
            }
            for name, p in sorted(moving_points.items())
        ],
    }


def compare_payload(
    schools: list[pack.Pack], jd: float, angles: dict[str, float]
) -> dict[str, Any]:
    readings: dict[str, aspects.Aspectarian] = {}
    per_pack: list[dict[str, Any]] = []
    for school in schools:
        points, skipped = _points_for(school, jd, angles)
        reading = aspects.aspectarian(school, points)
        readings[school.id] = reading
        per_pack.append(
            {
                "pack_id": school.id,
                "pack_name": school.name,
                "window_model": school.window_model,
                "distinct_count": len(reading.distinct),
                "mirror_count": len(reading.mirrors),
                "omission_count": len(reading.omissions),
                "not_computed": skipped,
                "disclosures": [
                    {"kind": d.kind, "where": d.where, "detail": d.detail}
                    for d in reading.disclosures
                ],
                "top": [contact_payload(c) for c in reading.distinct[:12]],
            }
        )
    verdicts = compare.diff_readings(readings, schools)
    return {
        "packs": per_pack,
        "doctrine": [
            {"axis": d.axis, "answers": d.answers, "note": d.note}
            for d in compare.diff_doctrine(schools)
        ],
        "summary": compare.summarise(verdicts),
        "verdicts": [
            {
                "a": v.a,
                "b": v.b,
                "a_glyph": GLYPHS.get(v.a, v.a),
                "b_glyph": GLYPHS.get(v.b, v.b),
                "geometry": v.geometry,
                "kind": v.kind,
                "spread": v.spread,
                "caveat": v.caveat,
                "found_by": {
                    pid: {
                        "aspect": hit.aspect.name,
                        "strength": hit.strength,
                        "kind": hit.kind,
                        "offset": hit.offset,
                    }
                    for pid, hit in v.found_by.items()
                },
                "silent": list(v.silent),
                "omitted": v.omitted,
                "not_carried": list(v.not_carried),
            }
            for v in verdicts
        ],
    }


def schools_payload() -> list[dict[str, Any]]:
    out = []
    for school in pack.load_all():
        out.append(
            {
                "id": school.id,
                "name": school.name,
                "source": school.source,
                "version": school.version,
                "usable": school.usable,
                "blocked_on": school.blocked_on,
                "window_model": school.window_model,
                "delineation_frame": school.delineation_frame() if school.usable else None,
                "node_type": school.node_type,
                "aspects": [
                    {"name": a.name, "angle": a.angle, "weight": a.weight,
                     "class": a.klass, "always_surface": a.always_surface,
                     "note": a.note}
                    for a in school.aspects()
                ],
                "aversions": list(school.aversions()),
                "excluded": list(school.excluded_angles()),
                "disclosures": [
                    {"kind": d.kind, "where": d.where, "detail": d.detail}
                    for d in school.disclosures()
                ],
            }
        )
    return out
