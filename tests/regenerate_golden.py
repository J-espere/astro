"""Rewrite the golden snapshots. Run deliberately; read the diff before committing.

    .venv/bin/python tests/regenerate_golden.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from astro import ephem  # noqa: E402
from conftest import REFERENCES  # noqa: E402
from test_ephemeris_provenance import GOLDEN as PROVENANCE_GOLDEN  # noqa: E402
from test_ephemeris_provenance import _current as provenance  # noqa: E402
from test_positions import GOLDEN_DIR, snapshot  # noqa: E402


def main() -> None:
    ephem.init()
    GOLDEN_DIR.mkdir(exist_ok=True)
    for reference in REFERENCES:
        path = GOLDEN_DIR / f"{reference.key}.json"
        path.write_text(json.dumps(snapshot(reference), indent=2, sort_keys=True) + "\n")
        print(f"  wrote {path.relative_to(Path.cwd())}  ({reference.note})")

    # Record which data files these positions came from, so the next upstream
    # change to the fetched .se1 files surfaces as itself rather than as
    # unexplained drift in the position snapshots above.
    files = provenance()
    PROVENANCE_GOLDEN.write_text(
        json.dumps({"files": files}, indent=2, sort_keys=True) + "\n"
    )
    print(f"  wrote {PROVENANCE_GOLDEN.relative_to(Path.cwd())}")
    for slot, data in sorted(files.items()):
        print(f"      {slot:10s} {data['path']:14s} DE{data['jpl_denum']}"
              f"  {data['size_bytes']:>9,d} B  {data['sha256'][:12]}")


if __name__ == "__main__":
    main()
