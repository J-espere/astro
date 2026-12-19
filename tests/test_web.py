"""The local web app: the payload layer, the routes, and thread safety.

The thread-safety tests are the point of this file. swisseph's ephemeris path
is per thread, so a threaded server computed positions from the Moshier theory
while reporting the Swiss files. Nothing but `SourceSubstituted` caught it.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer

import pytest

from astro import ephem
from astro.doctrine import pack
from astro.web import payload, server

# The nyc_1985 reference from conftest. Deliberately not a real person's birth
# data: this repository is public, and birth data does not go in it.
CHART = {
    "date": "1985-07-13",
    "time": "10:30",
    "tz": "America/New_York",
    "lat": "40.7128",
    "lon": "-74.0060",
    "system": "placidus",
}
CHART_JD = 2446260.1041666665


@pytest.fixture(scope="module", autouse=True)
def _ephemeris() -> None:
    if not ephem.data_files_present():
        pytest.skip("ephemeris data files absent; run scripts/fetch_ephemeris.sh")
    ephem.init()


# --- the bug this module exists for ------------------------------------


def test_the_swiss_ephemeris_still_answers_from_a_worker_thread() -> None:
    """Regression. swisseph's ephemeris path is thread-local, so a thread that
    never set it falls back to Moshier -- silently, as far as swisseph is
    concerned. Every entry point now calls init(), which is per thread."""
    jd = CHART_JD
    main = ephem.position(jd, "sun").reading.source
    assert main is ephem.Source.SWISS

    from_thread: list[object] = []

    def work() -> None:
        try:
            from_thread.append(ephem.position(jd, "sun").reading.source)
        except Exception as exc:  # noqa: BLE001 - recorded, then asserted on
            from_thread.append(exc)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    assert from_thread == [ephem.Source.SWISS], (
        "a worker thread did not get the Swiss files; "
        "ephem.backend.init() must run per thread"
    )


def test_houses_also_initialise_the_thread() -> None:
    results: list[object] = []

    def work() -> None:
        try:
            frame = ephem.houses(CHART_JD, 40.7128, -74.0060)
            results.append(round(frame.angles["asc"], 6))
        except Exception as exc:  # noqa: BLE001
            results.append(exc)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    here = round(ephem.houses(CHART_JD, 40.7128, -74.0060).angles["asc"], 6)
    assert results == [here]


# --- payloads -----------------------------------------------------------


def test_chart_payload_agrees_with_the_engine() -> None:
    _, jd = payload.parse_moment(CHART["date"], CHART["time"], CHART["tz"])
    data = payload.chart_payload(
        jd, float(CHART["lat"]), float(CHART["lon"]),
        system="placidus", allow_fallback=False,
    )
    sun = next(b for b in data["bodies"] if b["name"] == "sun")
    assert sun["longitude"] == pytest.approx(ephem.position(jd, "sun").longitude)
    frame = ephem.houses(jd, float(CHART["lat"]), float(CHART["lon"]))
    assert data["frame"]["angles"]["asc"] == pytest.approx(frame.angles["asc"])
    assert not data["frame"]["substituted"]
    assert data["ephemeris"], "the page must be able to name the data files answering"


def test_a_bad_time_zone_is_an_error_with_a_message_not_a_crash() -> None:
    with pytest.raises(payload.ChartError):
        payload.parse_moment("1985-07-13", "10:30", "Mars/Olympus_Mons")


def test_a_time_inside_the_daylight_saving_gap_is_refused() -> None:
    # 1985-04-28 02:30 does not exist in New York: the clocks jumped over it.
    with pytest.raises(payload.ChartError):
        payload.parse_moment("1985-04-28", "02:30", "America/New_York")


def test_an_undefined_house_system_is_not_substituted_unless_asked() -> None:
    _, jd = payload.parse_moment("1990-06-01", "12:00", "Europe/Oslo")
    with pytest.raises(payload.ChartError) as caught:
        payload.frame_payload(jd, 70.0, 19.0, "placidus", allow_fallback=False)
    assert "no house system was substituted" in str(caught.value)

    opted_in = payload.frame_payload(jd, 70.0, 19.0, "placidus", allow_fallback=True)
    assert opted_in["substituted"]
    assert opted_in["requested_system"] == "placidus"
    assert opted_in["system"] == "porphyry"
    assert opted_in["undefined_reason"]


def test_the_reading_payload_carries_disclosures_and_window_provenance() -> None:
    _, jd = payload.parse_moment(CHART["date"], CHART["time"], CHART["tz"])
    frame = ephem.houses(jd, float(CHART["lat"]), float(CHART["lon"]))
    data = payload.reading_payload(pack.load("hatch"), jd, dict(frame.angles))
    assert data["window_model"] == "asymmetric"
    assert any(d["kind"] == "seeded" for d in data["disclosures"])
    assert all(c["window"]["basis"] for c in data["contacts"])
    assert any(c["window"]["substituted"] for c in data["contacts"])


def test_the_reading_payload_reports_points_the_ephemeris_cannot_compute() -> None:
    _, jd = payload.parse_moment(CHART["date"], CHART["time"], CHART["tz"])
    frame = ephem.houses(jd, float(CHART["lat"]), float(CHART["lon"]))
    data = payload.reading_payload(pack.load("modern-western"), jd, dict(frame.angles))
    assert "part_of_fortune" in data["not_computed"]


def test_the_compare_payload_carries_the_doctrinal_axes_and_every_verdict() -> None:
    """Whether a given chart happens to contain a 150 is the chart's business;
    tests/test_compare.py covers the contradiction itself on fixed points. What
    must hold for any chart is that the axes reach the page and every verdict
    is classified."""
    _, jd = payload.parse_moment(CHART["date"], CHART["time"], CHART["tz"])
    frame = ephem.houses(jd, float(CHART["lat"]), float(CHART["lon"]))
    schools = [pack.load(p) for p in ("hatch", "modern-western", "hellenistic", "uranian")]
    data = payload.compare_payload(schools, jd, dict(frame.angles))
    axes = {d["axis"] for d in data["doctrine"]}
    assert "what an orb attaches to" in axes
    assert "what houses are counted from" in axes
    assert "150\u00b0" in axes
    assert data["verdicts"]
    assert {v["kind"] for v in data["verdicts"]} <= {
        "agreed", "split", "contradicted", "unique"
    }
    assert all(v["found_by"] for v in data["verdicts"])
    assert len(data["packs"]) == 4


def test_the_schools_payload_marks_the_stub_unusable() -> None:
    stub = next(s for s in payload.schools_payload() if s["id"] == "cosmodynamics")
    assert not stub["usable"]
    assert stub["blocked_on"] == "primary_text"


# --- routes -------------------------------------------------------------


@pytest.fixture(scope="module")
def live() -> str:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server._Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def get(base: str, path: str, **params: str) -> dict:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    with urllib.request.urlopen(f"{base}{path}?{query}", timeout=30) as response:
        return json.loads(response.read())


def test_the_page_is_served(live: str) -> None:
    with urllib.request.urlopen(live, timeout=10) as response:
        body = response.read().decode()
    assert "<title>astro</title>" in body


def test_the_chart_route_matches_the_cli(live: str) -> None:
    data = get(live, "/api/chart", **CHART)
    _, jd = ephem.chart_moment(dt.datetime(1985, 7, 13, 10, 30), "America/New_York")
    frame = ephem.houses(jd, 40.7128, -74.0060)
    assert data["frame"]["angles"]["asc"] == pytest.approx(frame.angles["asc"])


def test_an_unusable_pack_is_refused_with_its_reason(live: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as caught:
        get(live, "/api/aspects", **CHART, school="cosmodynamics")
    body = json.loads(caught.value.read())
    assert "deliberately not guessed" in body["error"]


def test_an_unknown_pack_lists_the_ones_that_exist(live: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as caught:
        get(live, "/api/aspects", **CHART, school="nonesuch")
    assert "available" in json.loads(caught.value.read())["error"]


def test_concurrent_requests_all_get_the_swiss_ephemeris(live: str) -> None:
    """The whole reason the engine calls are serialised and per-thread."""
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: get(live, "/api/chart", **CHART), range(12)))
    ascendants = {round(r["frame"]["angles"]["asc"], 9) for r in results}
    assert len(ascendants) == 1, f"concurrent requests disagreed: {ascendants}"
    for result in results:
        assert {f["jpl_denum"] for f in result["ephemeris"]} == {441}


def test_compare_needs_two_usable_packs(live: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as caught:
        get(live, "/api/compare", **CHART, schools="hatch")
    assert "at least two" in json.loads(caught.value.read())["error"]


def test_a_missing_parameter_says_which_one(live: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as caught:
        get(live, "/api/chart", date="1985-07-13", time="10:30")
    assert "'tz'" in json.loads(caught.value.read())["error"]


def test_static_files_cannot_escape_the_static_directory(live: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(f"{live}/static/../../../etc/passwd", timeout=10)
    assert caught.value.code == 404
