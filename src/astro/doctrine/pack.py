"""Load a school pack: the entire configurable doctrine of a method, as data.

A pack is YAML in `schools/`. Nothing in the engine hardcodes an aspect set, an
orb, or a house frame; swapping the file swaps the method. That is what makes
schools comparable rather than one being the default the others deviate from.

Loading is deliberately noisy. A pack reports, and the loader preserves:

* `unknown` -- the source text does not say, and no value was guessed.
* `seeded: true` -- a value the engine needs that the source does not supply,
  filled with a modern-Western default so the engine runs. Not doctrine.
* `usable: false` -- a stub that must not be used for a reading at all.

These are not warnings to be suppressed. `Pack.disclosures()` returns them and
the CLI prints them above any reading the pack produced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

DEFAULT_PACK_DIR = Path(__file__).resolve().parents[3] / "schools"

UNKNOWN = "unknown"

WindowModel = Literal["symmetric", "moiety", "asymmetric", "unknown"]


class PackError(Exception):
    """A pack could not be loaded, or was asked for something it does not define."""


class PackUnusable(PackError):
    """The pack is a declared stub. Using it for a reading would invent doctrine."""


@dataclass(frozen=True, slots=True)
class Aspect:
    """One aspect as a pack defines it."""

    name: str
    angle: float
    weight: float = 1.0
    orb: float | None = None          # None when the pack keys orbs to bodies instead
    klass: str | None = None
    enabled: bool = True
    always_surface: bool = False      # surface even when weak (hatch: the 30)
    signature: str | None = None
    note: str | None = None

    @property
    def is_symmetric_pair(self) -> bool:
        """Whether +angle and -angle are the same aspect (all but 0 and 180)."""
        return self.angle not in (0.0, 180.0)


@dataclass(frozen=True, slots=True)
class Window:
    """An influence window, with its provenance.

    `basis` says where the numbers came from, including when they came from
    somewhere other than where the pack properly defines them. A window is never
    returned without one.
    """

    lead: float                       # degrees of applying influence
    lag: float                        # degrees of separating influence
    peak: float = 0.0                 # degrees from exact of greatest amplitude
    amplitude: float = 1.0
    basis: str = ""
    seeded: bool = False
    substituted: bool = False         # the pack does not define this case directly
    note: str | None = None

    @property
    def total(self) -> float:
        return self.lead + self.lag


@dataclass(frozen=True, slots=True)
class Disclosure:
    """Something about this pack a reader must be told before trusting a reading."""

    kind: Literal["unknown", "seeded", "unusable", "excluded", "contested"]
    where: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.kind}] {self.where}: {self.detail}"


@dataclass(frozen=True, slots=True)
class Pack:
    """A school's doctrine, loaded."""

    id: str
    name: str
    source: str
    version: str
    path: Path
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    # --- identity -------------------------------------------------------
    @property
    def usable(self) -> bool:
        return bool(self.raw.get("usable", True))

    @property
    def blocked_on(self) -> str | None:
        value = self.raw.get("blocked_on")
        return str(value) if value else None

    @property
    def zodiac(self) -> str:
        return str(self.raw.get("zodiac", UNKNOWN))

    def require_usable(self) -> None:
        if not self.usable:
            raise PackUnusable(
                f"school pack '{self.id}' is a stub"
                + (f" (blocked on {self.blocked_on})" if self.blocked_on else "")
                + ". Its doctrine fields are 'unknown' and were deliberately not "
                "guessed, so it cannot produce a reading."
            )

    # --- bodies ---------------------------------------------------------
    def bodies(self) -> tuple[str, ...]:
        """Every body and point this pack reads, angles excluded."""
        section = self.raw.get("bodies")
        if not isinstance(section, dict):
            return ()
        names: list[str] = []
        for group in ("planets", "points", "asteroids"):
            value = section.get(group)
            if isinstance(value, list):
                names.extend(str(v) for v in value)
        return tuple(names)

    @property
    def node_type(self) -> str:
        """'true' or 'mean'. Packs name the nodes doctrinally; ephem names them
        by computation, and this is where the two vocabularies meet."""
        section = self.raw.get("bodies")
        if isinstance(section, dict) and "node_type" in section:
            value = section["node_type"]
            if value is True or str(value).lower() == "true":
                return "true"
            if value is False or str(value).lower() == "mean":
                return "mean"
        return UNKNOWN

    def resolve_body(self, name: str) -> str:
        """Translate a pack's name for a body into the ephemeris registry's name.

        A pack says `north_node`; `ephem` has no such body, because whether that
        means the true node or the mean node is doctrine, and `ephem/` holds
        none. The pack's `node_type` decides, and a pack that does not say so
        gets an error rather than a silently chosen default.
        """
        if name not in ("north_node", "south_node"):
            return name
        kind = self.node_type
        if kind == UNKNOWN:
            raise PackError(
                f"pack '{self.id}' reads the {name.replace('_', ' ')} but does not say "
                "whether it means the true or the mean node. That choice is doctrine, "
                "not a default this engine will pick."
            )
        return f"{kind}_node" if name == "north_node" else f"{kind}_south_node"

    def ephemeris_bodies(self) -> tuple[str, ...]:
        """This pack's bodies, named as `ephem` names them."""
        return tuple(self.resolve_body(name) for name in self.bodies())

    def angles(self) -> tuple[str, ...]:
        section = self.raw.get("bodies")
        if not isinstance(section, dict):
            return ()
        value = section.get("angles")
        return tuple(str(v) for v in value) if isinstance(value, list) else ()

    # --- aspects --------------------------------------------------------
    def aspects(self, *, include_disabled: bool = False) -> tuple[Aspect, ...]:
        section = self.raw.get("aspects")
        if not isinstance(section, dict):
            return ()
        entries = section.get("set")
        if not isinstance(entries, list):
            return ()
        found: list[Aspect] = []
        for entry in entries:
            if not isinstance(entry, dict) or "angle" not in entry:
                continue
            aspect = Aspect(
                name=str(entry.get("name", f"{entry['angle']}deg")),
                angle=float(entry["angle"]),
                weight=float(entry.get("weight", 1.0)),
                orb=float(entry["orb"]) if entry.get("orb") is not None else None,
                klass=entry.get("class"),
                enabled=bool(entry.get("enabled", True)),
                always_surface=bool(entry.get("always_surface", False)),
                signature=entry.get("signature"),
                note=entry.get("note"),
            )
            if aspect.enabled or include_disabled:
                found.append(aspect)
        return tuple(sorted(found, key=lambda a: a.angle))

    def aspect_angles(self) -> frozenset[float]:
        return frozenset(a.angle for a in self.aspects())

    def casting_bodies(self) -> tuple[str, ...] | None:
        """Which bodies this pack holds to cast aspects at all, or None for 'all'.

        Hellenistic doctrine is that only the seven cast rays; the nodes and the
        lots are read by sign and place. A pack that says so gets that honoured,
        and the pairs left out are reported as omissions rather than vanishing.
        """
        section = self.raw.get("aspects")
        if not isinstance(section, dict):
            return None
        value = section.get("cast_by")
        if not isinstance(value, list):
            return None
        return tuple(str(v) for v in value)

    def casting_note(self) -> str | None:
        section = self.raw.get("aspects")
        if isinstance(section, dict):
            return section.get("cast_by_note")
        return None

    def aspects_angles(self) -> tuple[bool, str | None]:
        """Whether this pack can aspect the angles, and why not when it cannot."""
        section = self.raw.get("aspects")
        if isinstance(section, dict) and section.get("angle_orb_model") == UNKNOWN:
            return False, section.get("angle_orb_note", "the pack gives no orb for an angle")
        return True, None

    def aversions(self) -> tuple[float, ...]:
        """Angles this pack holds to be a relation of NON-relation, not an aspect.

        Hellenistic aversion (30, 150) is the exact inverse of the hatch pack's
        promotion of the 150. The engine emits these so the contradiction is on
        the page rather than showing up as a missing row.
        """
        section = self.raw.get("aspects")
        if not isinstance(section, dict):
            return ()
        value = section.get("aversion")
        return tuple(float(v) for v in value) if isinstance(value, list) else ()

    def excluded_angles(self) -> tuple[float, ...]:
        """Angles this pack explicitly rejects (uranian rejects the soft aspects)."""
        section = self.raw.get("aspects")
        if not isinstance(section, dict):
            return ()
        value = section.get("excluded")
        return tuple(float(v) for v in value) if isinstance(value, list) else ()

    # --- influence windows ----------------------------------------------
    @property
    def window_model(self) -> WindowModel:
        section = self.raw.get("influence_windows")
        if not isinstance(section, dict):
            return UNKNOWN  # type: ignore[return-value]
        declared = section.get("model")
        if declared in ("symmetric", "moiety", "asymmetric"):
            return declared  # type: ignore[return-value]
        if declared is not None:
            return UNKNOWN  # type: ignore[return-value]
        # A pack that lists per-body lead/lag and declares no model is asymmetric
        # by construction; hatch is the case this exists for.
        for value in section.values():
            if isinstance(value, dict) and {"lead", "lag"} <= set(value):
                return "asymmetric"
        return UNKNOWN  # type: ignore[return-value]

    @property
    def windows_seeded(self) -> bool:
        section = self.raw.get("influence_windows")
        return isinstance(section, dict) and bool(section.get("seeded"))

    def body_orbs(self) -> dict[str, float]:
        """Per-body orbs, for packs that key orbs to bodies (moiety model)."""
        section = self.raw.get("influence_windows")
        if not isinstance(section, dict):
            return {}
        value = section.get("body_orbs")
        if not isinstance(value, dict):
            return {}
        return {str(k): float(v) for k, v in value.items()}

    def _window_entry(self, body: str) -> dict[str, Any] | None:
        section = self.raw.get("influence_windows")
        if not isinstance(section, dict):
            return None
        entry = section.get(body)
        if isinstance(entry, dict) and {"lead", "lag"} <= set(entry):
            return entry
        # hatch keys both nodes under one 'nodes' entry
        if body.endswith("_node"):
            grouped = section.get("nodes")
            if isinstance(grouped, dict) and {"lead", "lag"} <= set(grouped):
                return grouped
        return None

    def window(
        self,
        aspect: Aspect,
        *,
        moving: str,
        other: str,
        retrograde: bool = False,
        context: Literal["transit", "natal"] = "transit",
    ) -> Window:
        """The influence window for one aspect between two bodies.

        `moving` is the body whose motion closes the aspect -- the transiting
        body for a transit, the faster of the two for a natal aspect. Which of
        those a pack actually defines differs by pack, and the returned
        `Window.basis` says which case this was and whether anything was
        substituted.
        """
        self.require_usable()
        model = self.window_model

        if model == "symmetric":
            if aspect.orb is None:
                raise PackError(
                    f"pack '{self.id}' uses the symmetric model but defines no orb "
                    f"for {aspect.name}; nothing to substitute from."
                )
            return Window(
                lead=aspect.orb,
                lag=aspect.orb,
                basis=f"symmetric orb {aspect.orb}° on the {aspect.name} ({self.id})",
            )

        if model == "moiety":
            orbs = self.body_orbs()
            missing = [b for b in (moving, other) if b not in orbs]
            if missing:
                raise PackError(
                    f"pack '{self.id}' uses the moiety model but defines no orb for "
                    f"{', '.join(missing)}. The pack covers {sorted(orbs)}; this is a "
                    "gap in the pack, not a value to invent."
                )
            half = (orbs[moving] + orbs[other]) / 2
            return Window(
                lead=half,
                lag=half,
                basis=(
                    f"moiety: half of {moving} {orbs[moving]}° + {other} "
                    f"{orbs[other]}° = {half}° ({self.id})"
                ),
            )

        if model == "asymmetric":
            entry = self._window_entry(moving)
            substituted = False
            basis_body = moving
            if entry is None:
                # The pack defines windows per body and not for this one. Do not
                # average, and do not fall back to a generic orb: say so.
                raise PackError(
                    f"pack '{self.id}' keys influence windows to the moving body and "
                    f"defines none for '{moving}'. Defined: "
                    f"{sorted(self._defined_window_bodies())}."
                )
            amplitude = float(entry.get("amplitude", 1.0))
            if retrograde and "except_retrograde" in entry:
                amplitude = float(entry["except_retrograde"])
            basis = (
                f"asymmetric window keyed to {basis_body}: "
                f"{entry['lead']}° applying / {entry['lag']}° separating, "
                f"peak {entry.get('peak', 0):+g}° ({self.id})"
            )
            if context == "natal":
                # The pack defines these windows for TRANSITING bodies. Applying
                # them to a natal aspect keys them to the faster of the two
                # instead. That is a substitution, and it is labelled as one.
                substituted = True
                basis += (
                    f" -- SUBSTITUTED: the pack defines windows for transiting "
                    f"bodies; here keyed to the faster body ({moving}) of a natal pair"
                )
            return Window(
                lead=float(entry["lead"]),
                lag=float(entry["lag"]),
                peak=float(entry.get("peak", 0.0)),
                amplitude=amplitude,
                basis=basis,
                seeded=self.windows_seeded,
                substituted=substituted,
                note=entry.get("note"),
            )

        raise PackError(
            f"pack '{self.id}' declares no usable influence-window model "
            f"(found {self.raw.get('influence_windows')!r})."
        )

    def _defined_window_bodies(self) -> tuple[str, ...]:
        section = self.raw.get("influence_windows")
        if not isinstance(section, dict):
            return ()
        return tuple(
            k
            for k, v in section.items()
            if isinstance(v, dict) and {"lead", "lag"} <= set(v)
        )

    # --- house frames ----------------------------------------------------
    def house_frames(self) -> dict[str, dict[str, Any]]:
        section = self.raw.get("house_frames")
        if not isinstance(section, dict):
            return {}
        return {
            str(k): v for k, v in section.items() if isinstance(v, dict)
        }

    def primary_frame(self) -> str:
        frames = self.house_frames()
        if "natal" in frames:
            return "natal"
        return next(iter(frames), UNKNOWN)

    def delineation_frame(self) -> str:
        """Which frame the pack reads transits through houses in.

        hatch answers 'zodiac' (whole sign counted from the Sun); every other
        pack so far answers 'natal'. This single field is one of the three
        structural axes in docs/schools.md.
        """
        for name, frame in self.house_frames().items():
            governs = frame.get("governs")
            if isinstance(governs, list) and "transit_delineation" in governs:
                return name
        return self.primary_frame()

    # --- disclosure --------------------------------------------------------
    def disclosures(self) -> tuple[Disclosure, ...]:
        """Everything a reader must be told before trusting this pack's output."""
        found: list[Disclosure] = []
        if not self.usable:
            found.append(
                Disclosure(
                    "unusable",
                    self.id,
                    "declared stub"
                    + (f", blocked on {self.blocked_on}" if self.blocked_on else "")
                    + "; cannot produce a reading",
                )
            )
        self._walk_for_disclosures(self.raw, "", found)
        if self.excluded_angles():
            section = self.raw.get("aspects", {})
            reason = section.get("excluded_reason", "no reason recorded in the pack")
            found.append(
                Disclosure(
                    "excluded",
                    "aspects",
                    f"{', '.join(f'{a:g}°' for a in self.excluded_angles())} "
                    f"rejected outright -- {reason}",
                )
            )
        if self.aversions():
            found.append(
                Disclosure(
                    "excluded",
                    "aspects.aversion",
                    f"{', '.join(f'{a:g}°' for a in self.aversions())} held to be "
                    "aversion (a relation of non-relation), not an aspect",
                )
            )
        return tuple(found)

    def _walk_for_disclosures(
        self, node: Any, where: str, found: list[Disclosure]
    ) -> None:
        """Recurse the whole pack. A disclosure nested three deep still counts."""
        if node == UNKNOWN:
            found.append(
                Disclosure("unknown", where or self.id, "the source does not establish this")
            )
            return
        if isinstance(node, dict):
            if node.get("seeded") is True:
                found.append(
                    Disclosure(
                        "seeded",
                        where or self.id,
                        "values are defaults the engine needs, not this school's "
                        "doctrine; tune against logged events",
                    )
                )
            if isinstance(node.get("disputed"), dict):
                for item, reason in sorted(node["disputed"].items()):
                    found.append(
                        Disclosure(
                            "contested", f"{where}.{item}" if where else str(item), str(reason)
                        )
                    )
            for key, value in sorted(node.items(), key=lambda kv: str(kv[0])):
                if key in ("seeded", "disputed"):
                    continue
                self._walk_for_disclosures(value, f"{where}.{key}" if where else str(key), found)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, dict | list) or value == UNKNOWN:
                    self._walk_for_disclosures(value, f"{where}[{index}]", found)


def available(directory: Path | None = None) -> tuple[str, ...]:
    """Pack ids present on disk, in sorted order."""
    base = directory or DEFAULT_PACK_DIR
    if not base.is_dir():
        return ()
    return tuple(sorted(p.stem for p in base.glob("*.yaml")))


def load(name: str | Path, directory: Path | None = None) -> Pack:
    """Load one pack by id or path. Raises PackError if it is not well-formed."""
    path = Path(name)
    if not path.suffix:
        path = (directory or DEFAULT_PACK_DIR) / f"{name}.yaml"
    if not path.is_file():
        known = available(directory)
        raise PackError(
            f"no school pack at {path}" + (f"; available: {', '.join(known)}" if known else "")
        )
    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:  # pragma: no cover - message passthrough
        raise PackError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise PackError(f"{path} does not contain a mapping at the top level")
    for required in ("id", "name"):
        if required not in raw:
            raise PackError(f"{path} has no '{required}' field")
    return Pack(
        id=str(raw["id"]),
        name=str(raw["name"]),
        source=str(raw.get("source", UNKNOWN)),
        version=str(raw.get("version", UNKNOWN)),
        path=path,
        raw=raw,
    )


def load_all(directory: Path | None = None, *, usable_only: bool = False) -> tuple[Pack, ...]:
    """Every pack on disk. Stubs are included unless `usable_only`."""
    packs = tuple(load(name, directory) for name in available(directory))
    if usable_only:
        packs = tuple(p for p in packs if p.usable)
    return packs
