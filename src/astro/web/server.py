"""A local web app, on the standard library alone.

No framework, because adding one makes this harder to run and the whole point
is that it runs locally with what is already installed. Binds to the loopback
interface by default: the chart data is personal and does not go on a network.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import ephem
from ..doctrine import pack
from . import payload

STATIC = Path(__file__).parent / "static"

# swisseph keeps internal file state that is not documented as safe to share
# between threads, and its ephemeris path is per thread (see ephem.backend.init).
# Every request that touches the engine takes this, so the server is threaded for
# serving files and serialised for computing charts.
ENGINE = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    server_version = "astro"

    # --- plumbing -------------------------------------------------------
    def log_message(self, fmt: str, *args: object) -> None:
        if self.path.startswith("/api/"):
            print(f"  {self.command} {self.path.split('?')[0]} -> {args[1]}")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: object, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode(), "application/json; charset=utf-8")

    def _error(self, message: str, status: int = 400, detail: str | None = None) -> None:
        self._json({"error": message, "detail": detail}, status)

    # --- query helpers ---------------------------------------------------
    def _query(self) -> dict[str, list[str]]:
        return parse_qs(urlparse(self.path).query)

    def _one(self, query: dict[str, list[str]], key: str, default: str | None = None) -> str:
        values = query.get(key)
        if not values:
            if default is None:
                raise payload.ChartError(f"missing required parameter '{key}'")
            return default
        return values[0]

    def _float(self, query: dict[str, list[str]], key: str) -> float:
        raw = self._one(query, key)
        try:
            return float(raw)
        except ValueError as exc:
            raise payload.ChartError(f"'{key}' must be a number, got {raw!r}") from exc

    def _moment(self, query: dict[str, list[str]], prefix: str = "") -> tuple[object, float]:
        return payload.parse_moment(
            self._one(query, f"{prefix}date"),
            self._one(query, f"{prefix}time"),
            self._one(query, f"{prefix}tz"),
        )

    def _angles(self, query: dict[str, list[str]], jd: float) -> dict[str, float]:
        frame = payload.frame_payload(
            jd,
            self._float(query, "lat"),
            self._float(query, "lon"),
            self._one(query, "system", "placidus"),
            allow_fallback=self._one(query, "fallback", "0") == "1",
        )
        return dict(frame["angles"])

    # --- routes ----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's name
        route = urlparse(self.path).path
        try:
            if route in ("/", "/index.html"):
                return self._static("index.html")
            if route.startswith("/static/"):
                return self._static(route[len("/static/"):])
            if route == "/api/schools":
                return self._json({"schools": payload.schools_payload()})
            if route == "/api/chart":
                return self._chart()
            if route == "/api/aspects":
                return self._aspects()
            if route == "/api/transits":
                return self._transits()
            if route == "/api/compare":
                return self._compare()
            return self._error(f"no route {route}", HTTPStatus.NOT_FOUND)
        except payload.ChartError as exc:
            return self._error(str(exc))
        except pack.PackUnusable as exc:
            return self._error(str(exc), HTTPStatus.CONFLICT)
        except pack.PackError as exc:
            return self._error(str(exc), HTTPStatus.CONFLICT)
        except ephem.EphemerisError as exc:
            return self._error(str(exc), HTTPStatus.CONFLICT)
        except Exception as exc:  # pragma: no cover - last resort
            # Never a blank 500: an unexplained failure is still a report.
            return self._error(
                f"unhandled {type(exc).__name__}: {exc}",
                HTTPStatus.INTERNAL_SERVER_ERROR,
                detail=traceback.format_exc(limit=6),
            )

    def _static(self, name: str) -> None:
        path = (STATIC / name).resolve()
        if not path.is_file() or STATIC.resolve() not in path.parents:
            return self._error(f"no file {name}", HTTPStatus.NOT_FOUND)
        kind, _ = mimetypes.guess_type(path.name)
        self._send(200, path.read_bytes(), kind or "application/octet-stream")

    def _chart(self) -> None:
        query = self._query()
        with ENGINE:
            return self._chart_locked(query)

    def _chart_locked(self, query: dict[str, list[str]]) -> None:
        _, jd = self._moment(query)
        self._json(
            payload.chart_payload(
                jd,
                self._float(query, "lat"),
                self._float(query, "lon"),
                system=self._one(query, "system", "placidus"),
                allow_fallback=self._one(query, "fallback", "0") == "1",
            )
        )

    def _aspects(self) -> None:
        query = self._query()
        with ENGINE:
            return self._aspects_locked(query)

    def _aspects_locked(self, query: dict[str, list[str]]) -> None:
        _, jd = self._moment(query)
        school = pack.load(self._one(query, "school"))
        self._json(payload.reading_payload(school, jd, self._angles(query, jd)))

    def _transits(self) -> None:
        query = self._query()
        with ENGINE:
            return self._transits_locked(query)

    def _transits_locked(self, query: dict[str, list[str]]) -> None:
        _, natal_jd = self._moment(query)
        _, transit_jd = self._moment(query, prefix="t")
        school = pack.load(self._one(query, "school"))
        self._json(
            payload.transit_payload(
                school, natal_jd, transit_jd, self._angles(query, natal_jd)
            )
        )

    def _compare(self) -> None:
        query = self._query()
        with ENGINE:
            return self._compare_locked(query)

    def _compare_locked(self, query: dict[str, list[str]]) -> None:
        _, jd = self._moment(query)
        requested = self._one(query, "schools", ",".join(pack.available())).split(",")
        schools = []
        for name in requested:
            name = name.strip()
            if not name:
                continue
            school = pack.load(name)
            if school.usable:
                schools.append(school)
        if len(schools) < 2:
            raise payload.ChartError("need at least two usable school packs to compare")
        self._json(payload.compare_payload(schools, jd, self._angles(query, jd)))


def serve(host: str = "127.0.0.1", port: int = 8765) -> int:
    ephem.init()
    if not ephem.data_files_present():
        print("Swiss Ephemeris data files missing; run scripts/fetch_ephemeris.sh")
        return 1
    files = ephem.file_provenance()
    if not files:
        # Open them, so the banner names the data actually answering.
        ephem.position(2451545.0, "sun")
        ephem.position(2451545.0, "chiron")
        files = ephem.file_provenance()
    httpd = ThreadingHTTPServer((host, port), _Handler)
    print(f"astro is running at http://{host}:{port}")
    print(f"school packs: {', '.join(pack.available())}")
    for f in files:
        print(f"  {f.slot:10s} {f.path:14s} DE{f.jpl_denum}  sha256 {f.sha256[:12]}")
    print("Bound to the loopback interface only; nothing leaves this machine.")
    print("Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
    return 0


def run(args: argparse.Namespace) -> int:
    return serve(args.host, args.port)


def add_parser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser("serve", help="run the local web app")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--host", default="127.0.0.1",
        help="default 127.0.0.1 (this machine only). Change only if you mean to "
             "expose your chart data to your network.",
    )
    parser.set_defaults(func=run)
