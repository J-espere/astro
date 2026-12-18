"""The `compare` command: run several schools over one chart and show the gaps."""

from __future__ import annotations

import argparse
import datetime as dt
import sys

from .. import ephem
from ..doctrine import aspects, compare, pack
from ..ephem.houses import HouseSystem, HouseSystemUndefined, houses

# Points a pack may list that the ephemeris layer cannot yet compute. Named
# rather than silently dropped, and reported in the output.
NOT_YET_COMPUTED = ("part_of_fortune", "lot_of_fortune", "lot_of_spirit", "aries_point")


def _points(
    school: pack.Pack, jd: float, frame, *, with_angles: bool
) -> tuple[dict[str, aspects.Point], tuple[str, ...]]:
    skipped = tuple(n for n in school.bodies() if school.resolve_body(n) in NOT_YET_COMPUTED)
    names = tuple(
        n for n in school.ephemeris_bodies() if n not in NOT_YET_COMPUTED
    )
    points = {
        name: aspects.Point.of(place)
        for name, place in ephem.positions(jd, names).items()
    }
    if with_angles:
        for label, longitude in frame.angles.items():
            points[label] = aspects.Point.angle(label, longitude)
    return points, skipped


def run(args: argparse.Namespace) -> int:
    try:
        local = dt.datetime.strptime(args.moment, "%Y-%m-%d %H:%M")
    except ValueError:
        print(f"could not parse {args.moment!r}; expected 'YYYY-MM-DD HH:MM'", file=sys.stderr)
        return 2
    try:
        utc, jd = ephem.chart_moment(local, args.tz)
    except ephem.timeline.TimeError as exc:
        print(f"time error: {exc}", file=sys.stderr)
        return 2

    ephem.init()
    if not ephem.data_files_present():
        print("Swiss Ephemeris data files missing; run scripts/fetch_ephemeris.sh", file=sys.stderr)
        return 1

    requested = args.schools or [p for p in pack.available()]
    loaded: list[pack.Pack] = []
    for name in requested:
        try:
            school = pack.load(name)
        except pack.PackError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if not school.usable:
            print(f"skipping '{school.id}': {school.disclosures()[0].detail}")
            continue
        loaded.append(school)
    if len(loaded) < 2:
        print("need at least two usable school packs to compare", file=sys.stderr)
        return 2

    try:
        frame = houses(jd, args.lat, args.lon, HouseSystem.PLACIDUS)
    except HouseSystemUndefined as exc:
        print(f"note: {exc}\nnote: falling back to Porphyry for the angles.\n", file=sys.stderr)
        frame = houses(jd, args.lat, args.lon, HouseSystem.PLACIDUS, fallback=HouseSystem.PORPHYRY)

    print(f"{local:%Y-%m-%d %H:%M} {args.tz}  =  {utc:%Y-%m-%d %H:%M} UTC   JD {jd:.6f}")
    print(f"{args.lat:+.4f}, {args.lon:+.4f}")
    print(f"comparing: {', '.join(p.id for p in loaded)}\n")

    print("=" * 78)
    print("WHERE THESE SCHOOLS DISAGREE BEFORE ANY CHART IS CAST")
    print("=" * 78)
    for divergence in compare.diff_doctrine(loaded):
        print(f"  {divergence}")

    readings: dict[str, aspects.Aspectarian] = {}
    uncomputed: dict[str, tuple[str, ...]] = {}
    for school in loaded:
        points, skipped = _points(school, jd, frame, with_angles=True)
        if skipped:
            uncomputed[school.id] = skipped
        readings[school.id] = aspects.aspectarian(school, points)

    print("\n" + "=" * 78)
    print("WHAT EACH SCHOOL READS BEFORE THE OTHERS ARE CONSULTED")
    print("=" * 78)
    for school in loaded:
        reading = readings[school.id]
        print(f"\n{reading.pack_name} [{reading.pack_id}]  "
              f"{len(reading.distinct)} distinct contacts, "
              f"{len(reading.mirrors)} axis mirrors, "
              f"{len(reading.omissions)} pairs not assessed")
        for disclosure in reading.disclosures:
            print(f"    {disclosure}")
        if school.id in uncomputed:
            print(f"    [not computed] {', '.join(uncomputed[school.id])}: this pack "
                  f"reads these points; the ephemeris layer does not compute them yet, "
                  f"so they are absent from the comparison below")
        substituted = [h for h in reading.distinct if h.window.substituted]
        if substituted:
            print(f"    [substituted] {len(substituted)} of {len(reading.distinct)} "
                  f"contacts used a window the pack does not define for this case; "
                  f"--windows shows the basis of each")
        for hit in reading.distinct[: args.top]:
            print(f"    {hit.describe()}")
            if args.windows:
                print(f"        window: {hit.window.basis}")

    verdicts = compare.diff_readings(readings, loaded)
    print("\n" + "=" * 78)
    print("WHERE THEY DISAGREE ABOUT THIS CHART")
    print("=" * 78)
    print(compare.summarise(verdicts) + "\n")
    shown = [v for v in verdicts if v.kind in ("contradicted", "split", "unique")]
    for verdict in shown[: args.top * 3]:
        print(f"  {verdict}")
    agreed = [v for v in verdicts if v.kind == "agreed"]
    if agreed:
        print(f"\n  and {len(agreed)} configurations every pack that reads both bodies "
              f"sees; the strongest:")
        for verdict in sorted(agreed, key=lambda v: -max(v.strengths.values()))[:5]:
            print(f"  {verdict}")

    print("\nNo pack here is the reference. Where they disagree, both readings stand.")
    return 0


def add_parser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser(
        "compare",
        help="run several school packs over one chart and show every disagreement",
    )
    parser.add_argument("moment", help="local civil time, 'YYYY-MM-DD HH:MM'")
    parser.add_argument("--tz", required=True, help="IANA zone, e.g. America/New_York")
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    parser.add_argument(
        "--schools", nargs="+", metavar="ID",
        help=f"pack ids to compare (default: all usable). available: "
             f"{', '.join(pack.available())}",
    )
    parser.add_argument("--top", type=int, default=10, help="rows per section")
    parser.add_argument(
        "--windows", action="store_true",
        help="show where each influence window came from, and whether it was seeded "
             "or substituted",
    )
    parser.set_defaults(func=run)
