"""Compare schools: what they disagree about, and what that does to a chart.

Two kinds of comparison, because there are two kinds of disagreement.

`diff_doctrine` compares the packs themselves -- aspect sets, what an orb
attaches to, what houses are counted from. These differences exist before any
chart is cast.

`diff_readings` compares what the packs then find in one actual chart. A pack
that promotes the 150 and a pack that calls the 150 a relation of non-relation
will produce rows that contradict rather than merely differ, and those are
labelled as contradictions.

No pack is the reference. The modern-Western pack is a control in the sense
that it is not tuned, not in the sense that others are measured as deviations
from it: every divergence is reported as a disagreement among named packs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from astro.doctrine.aspects import Aspectarian, Contact
from astro.doctrine.pack import Pack

# Packs name the lunar nodes doctrinally; the ephemeris names them by
# computation. For comparison the two are lined up, and the fact that they are
# not the same point is reported rather than smoothed over.
_NODE_ALIASES = {
    "true_node": "north_node",
    "mean_node": "north_node",
    "true_south_node": "south_node",
    "mean_south_node": "south_node",
}


def canonical(name: str) -> str:
    return _NODE_ALIASES.get(name, name)


@dataclass(frozen=True, slots=True)
class Divergence:
    """One axis on which packs disagree, with each pack's answer."""

    axis: str
    answers: dict[str, str]
    note: str | None = None

    @property
    def unanimous(self) -> bool:
        return len(set(self.answers.values())) <= 1

    def __str__(self) -> str:
        body = "; ".join(f"{pack}: {answer}" for pack, answer in sorted(self.answers.items()))
        tail = f"  -- {self.note}" if self.note else ""
        return f"{self.axis}: {body}{tail}"


@dataclass(frozen=True, slots=True)
class Verdict:
    """What each pack said about one configuration in one chart."""

    a: str
    b: str
    geometry: float                       # the angle, canonicalised to 0-180
    found_by: dict[str, Contact]          # pack id -> its contact
    silent: tuple[str, ...]               # packs that looked and found nothing
    omitted: dict[str, str]               # pack id -> why it did not look
    not_carried: tuple[str, ...]          # packs whose body list has no such point
    kind: Literal["agreed", "split", "contradicted", "unique"]
    caveat: str | None = None

    @property
    def strengths(self) -> dict[str, float]:
        return {pack: hit.strength for pack, hit in self.found_by.items()}

    @property
    def spread(self) -> float:
        """How far apart the packs are on how much this matters."""
        values = [c.strength for c in self.found_by.values() if c.kind == "aspect"]
        return max(values) - min(values) if len(values) > 1 else 0.0

    def __str__(self) -> str:
        rows = "; ".join(
            f"{pack}: {hit.aspect.name} {hit.strength:.3f}"
            + (" [aversion]" if hit.kind == "aversion" else "")
            for pack, hit in sorted(self.found_by.items())
        )
        tail = ""
        if self.silent:
            tail += f"; looked and found nothing: {', '.join(sorted(self.silent))}"
        if self.omitted:
            tail += f"; declined to look: {', '.join(sorted(self.omitted))}"
        if self.not_carried:
            tail += f"; does not read these bodies: {', '.join(sorted(self.not_carried))}"
        if self.caveat:
            tail += f"  -- {self.caveat}"
        return f"[{self.kind}] {self.a}-{self.b} {self.geometry:g}°  {rows}{tail}"


def diff_doctrine(packs: tuple[Pack, ...] | list[Pack]) -> tuple[Divergence, ...]:
    """Where these packs disagree before a chart is even cast."""
    usable = [p for p in packs if p.usable]
    found: list[Divergence] = []

    found.append(Divergence("zodiac", {p.id: p.zodiac for p in usable}))
    found.append(
        Divergence(
            "what an orb attaches to",
            {p.id: p.window_model for p in usable},
            note=(
                "symmetric = to the aspect; moiety = to the bodies; "
                "asymmetric = no orb at all, a lead/lag window keyed to the "
                "moving body, which can peak before or after exactitude"
            ),
        )
    )
    found.append(
        Divergence(
            "what houses are counted from",
            {
                p.id: (
                    f"{p.delineation_frame()} "
                    f"({p.house_frames().get(p.delineation_frame(), {}).get('system', '?')}"
                    + (
                        f" from {p.house_frames()[p.delineation_frame()]['counted_from']}"
                        if p.house_frames().get(p.delineation_frame(), {}).get("counted_from")
                        else ""
                    )
                    + ")"
                )
                for p in usable
            },
        )
    )
    found.append(
        Divergence(
            "lunar node",
            {p.id: f"{p.node_type} node" for p in usable},
            note=(
                "the true and the mean node are different points, up to about "
                "1.8° apart; packs disagreeing here are not reading the same sky"
            ),
        )
    )

    angles: dict[float, dict[str, str]] = {}
    for pack in usable:
        for aspect in pack.aspects():
            angles.setdefault(aspect.angle, {})[pack.id] = (
                f"{aspect.name} w={aspect.weight:g}"
            )
        for angle in pack.aversions():
            angles.setdefault(angle, {})[pack.id] = "AVERSION (not an aspect)"
        for angle in pack.excluded_angles():
            angles.setdefault(angle, {})[pack.id] = "excluded"
    for angle in sorted(angles):
        answers = dict(angles[angle])
        for pack in usable:
            answers.setdefault(pack.id, "not in this pack's set")
        note = None
        verdicts = set(answers.values())
        if any(v.startswith("AVERSION") for v in verdicts) and any(
            not v.startswith(("AVERSION", "excluded", "not in")) for v in verdicts
        ):
            note = (
                "a direct contradiction: one pack reads a relation here, another "
                "reads the impossibility of relation"
            )
        found.append(Divergence(f"{angle:g}°", answers, note=note))

    return tuple(d for d in found if not d.unanimous or d.axis == "zodiac")


def diff_readings(
    readings: dict[str, Aspectarian] | tuple[Aspectarian, ...],
    packs: tuple[Pack, ...] | list[Pack] | None = None,
) -> tuple[Verdict, ...]:
    """What each pack found in one chart, configuration by configuration.

    Keyed on the geometry rather than the aspect name, so that a pack calling
    150° an inconjunct and a pack calling it an aversion land on the same row
    and visibly contradict each other instead of appearing as two findings.
    """
    items = (
        tuple(readings.values()) if isinstance(readings, dict) else tuple(readings)
    )
    pack_ids = tuple(r.pack_id for r in items)

    buckets: dict[tuple[str, str, float], dict[str, Contact]] = {}
    for reading in items:
        for hit in reading.contacts:
            if hit.redundant_with is not None:
                continue
            a, b = sorted((canonical(hit.a), canonical(hit.b)))
            key = (a, b, float(hit.aspect.angle))
            bucket = buckets.setdefault(key, {})
            kept = bucket.get(reading.pack_id)
            if kept is None or hit.strength > kept.strength:
                bucket[reading.pack_id] = hit

    # What a pack could have seen: the points it was given, narrowed to the
    # bodies its own doctrine reads. A pack handed Pluto that does not read
    # Pluto has not been silent about Pluto.
    by_id = {p.id: p for p in packs} if packs else {}
    carried: dict[str, frozenset[str]] = {}
    for reading in items:
        given = {canonical(name) for name in reading.points}
        school = by_id.get(reading.pack_id)
        if school is not None:
            reads = {canonical(n) for n in school.ephemeris_bodies()}
            reads |= set(school.angles())
            given &= reads
        carried[reading.pack_id] = frozenset(given)
    node_type_of: dict[str, str] = (
        {p.id: p.node_type for p in packs} if packs else {}
    )

    omitted_by: dict[tuple[str, str], dict[str, str]] = {}
    for reading in items:
        for miss in reading.omissions:
            a, b = sorted((canonical(miss.a), canonical(miss.b)))
            omitted_by.setdefault((a, b), {})[reading.pack_id] = miss.reason

    verdicts: list[Verdict] = []
    for (a, b, angle), found_by in buckets.items():
        # A pack that does not read Pluto at all has not been silent about
        # Pluto; it was never asked. Counting that as silence would make every
        # outer-planet contact look like a disagreement with Hellenistic
        # astrology, which never offered an opinion. This is checked before
        # omission, because not reading a body at all is the more basic fact.
        absent = tuple(
            pid
            for pid in pack_ids
            if pid not in found_by and not {a, b} <= carried.get(pid, frozenset())
        )
        omitted = {
            pid: reason
            for pid, reason in omitted_by.get((a, b), {}).items()
            if pid not in absent
        }
        silent = tuple(
            pid
            for pid in pack_ids
            if pid not in found_by and pid not in omitted and pid not in absent
        )
        could_see = [pid for pid in pack_ids if pid not in absent]
        if any(hit.kind == "aversion" for hit in found_by.values()) and any(
            hit.kind == "aspect" and hit.strength > 0 for hit in found_by.values()
        ):
            kind: Literal["agreed", "split", "contradicted", "unique"] = "contradicted"
        elif len(found_by) == 1 and len(could_see) > 1:
            kind = "unique"
        elif len(found_by) == len(could_see):
            kind = "agreed"
        else:
            kind = "split"
        caveat = None
        if {a, b} & {"north_node", "south_node"}:
            kinds = {pid: node_type_of.get(pid) for pid in found_by}
            distinct = {v for v in kinds.values() if v}
            if len(distinct) > 1:
                caveat = (
                    "these packs do not mean the same point by 'node': "
                    + ", ".join(f"{pid} uses the {k} node" for pid, k in sorted(kinds.items()) if k)
                )
        verdicts.append(
            Verdict(
                a=a,
                b=b,
                geometry=angle,
                found_by=found_by,
                silent=silent,
                omitted=omitted,
                not_carried=absent,
                kind=kind,
                caveat=caveat,
            )
        )

    order = {"contradicted": 0, "unique": 1, "split": 2, "agreed": 3}
    return tuple(
        sorted(
            verdicts,
            key=lambda v: (
                order[v.kind],
                -v.spread,
                -max(v.strengths.values(), default=0.0),
                v.a,
                v.b,
            ),
        )
    )


def summarise(verdicts: tuple[Verdict, ...]) -> str:
    """A one-line tally. Agreement is reported too, not just disagreement."""
    counts = {"agreed": 0, "split": 0, "contradicted": 0, "unique": 0}
    for verdict in verdicts:
        counts[verdict.kind] += 1
    widest = max(verdicts, key=lambda v: v.spread, default=None)
    lines = [
        f"{len(verdicts)} configurations: {counts['agreed']} every pack that reads "
        f"both bodies agrees, {counts['split']} some packs see and others do not, "
        f"{counts['unique']} seen by one pack only, "
        f"{counts['contradicted']} where packs directly contradict each other"
    ]
    if widest is not None and widest.spread > 0:
        ranked = sorted(widest.strengths.items(), key=lambda kv: -kv[1])
        lines.append(
            f"widest disagreement on how much something matters: "
            f"{widest.a}-{widest.b} {widest.geometry:g}°, spread {widest.spread:.3f} "
            f"({ranked[0][0]} {ranked[0][1]:.3f} against "
            f"{ranked[-1][0]} {ranked[-1][1]:.3f}) -- both packs see it; they "
            f"disagree about its weight, which no single-pack reading would show"
        )
    return "\n".join(lines)
