"""Guard the identity of the ephemeris data files themselves.

The `.se1` files are fetched, not committed, so they can change under the
project without a line of code changing. That happened once: every position
moved by a few thousandths of an arcsecond and it surfaced only as unexplained
drift in the position golden files, which is precisely the silent substitution
this project refuses. These tests make the next such change announce itself as
a data-file change and name the JPL ephemeris behind it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from astro import ephem

GOLDEN = Path(__file__).parent / "golden" / "ephemeris.json"

# A moment that forces all three files open: planets, moon, main asteroids.
_PROBE_JD = 2451545.0
_PROBE_BODIES = ("sun", "moon", "chiron")


def _current() -> dict[str, dict[str, object]]:
    ephem.init()
    for body in _PROBE_BODIES:
        ephem.position(_PROBE_JD, body)
    return {
        f.slot: {
            "path": f.path,
            "jpl_denum": f.jpl_denum,
            "sha256": f.sha256,
            "size_bytes": f.size_bytes,
            "jd_start": f.jd_start,
            "jd_end": f.jd_end,
        }
        for f in ephem.file_provenance()
    }


@pytest.fixture(scope="module")
def current() -> dict[str, dict[str, object]]:
    if not ephem.data_files_present():
        pytest.skip("ephemeris data files absent; run scripts/fetch_ephemeris.sh")
    return _current()


def test_every_file_slot_reports(current: dict[str, dict[str, object]]) -> None:
    """All three data files answered, so the snapshot below covers all three."""
    assert set(current) == {"planets", "moon", "asteroids"}


def test_all_files_come_from_one_jpl_ephemeris(current: dict[str, dict[str, object]]) -> None:
    """Mixing DE releases across files would be a real, and silent, inconsistency."""
    denums = {slot: data["jpl_denum"] for slot, data in current.items()}
    assert len(set(denums.values())) == 1, f"data files disagree on JPL ephemeris: {denums}"


def test_data_files_are_the_ones_the_goldens_were_built_from(
    current: dict[str, dict[str, object]],
) -> None:
    """Fail loudly, and specifically, when the fetched data files change.

    A failure here is NOT a code regression. It means the ephemeris data under
    the project is not what the position golden files were generated from, so
    any drift in `test_positions.py` is explained by this and not by the code.
    """
    if not GOLDEN.is_file():
        pytest.skip(f"no provenance snapshot at {GOLDEN}; regenerate it deliberately")
    expected = json.loads(GOLDEN.read_text())["files"]
    differences: list[str] = []
    for slot in sorted(set(expected) | set(current)):
        was, now = expected.get(slot), current.get(slot)
        if was is None:
            differences.append(f"  {slot}: appeared ({now['path']}, DE{now['jpl_denum']})")
            continue
        if now is None:
            differences.append(f"  {slot}: vanished (was {was['path']}, DE{was['jpl_denum']})")
            continue
        if was["jpl_denum"] != now["jpl_denum"]:
            differences.append(
                f"  {slot}: JPL ephemeris DE{was['jpl_denum']} -> DE{now['jpl_denum']}"
            )
        if was["sha256"] != now["sha256"]:
            differences.append(
                f"  {slot}: {was['path']} contents changed "
                f"({was['size_bytes']:,} -> {now['size_bytes']:,} bytes, "
                f"sha256 {was['sha256'][:12]} -> {now['sha256'][:12]})"
            )
    assert not differences, (
        "The Swiss Ephemeris data files are not the ones the golden fixtures were "
        "built from. This is a data change, not a code regression:\n"
        + "\n".join(differences)
        + "\n\nCheck `astro verify` against JPL Horizons first. If the new files still "
        "agree with NASA, regenerate both snapshots deliberately:\n"
        "  .venv/bin/python tests/regenerate_golden.py\n"
        "and record the measured position deltas in the commit message."
    )
