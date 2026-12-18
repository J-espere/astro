"""The aspect engine. Every number it uses comes from a school pack.

There is no default aspect set, no default orb and no default falloff curve in
this module. Given a pack and two points it answers: does this pack see a
relationship here, how strong, and on what basis. Given two packs it will
answer differently, and that difference is the output of `compare`.

Three orb models are supported, because the three schools loaded disagree about
what an orb even attaches to:

* `symmetric` -- the orb belongs to the aspect (modern Western, Uranian).
* `moiety`    -- the orb belongs to the bodies, halved and summed (Hellenistic).
* `asymmetric` -- there is no orb; there is a lead/lag window keyed to the
  moving body, with a peak that need not sit at exactitude (hatch).

A pack can also hold that an angle is a relation of NON-relation. Hellenistic
aversion at 30° and 150° is the exact inverse of the hatch pack's promotion of
the 150° to full weight. Both are emitted, so the contradiction appears on the
page instead of as a missing row.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from astro.doctrine.pack import Aspect, Disclosure, Pack, PackError, Window
from astro.ephem.positions import SIGNS, Position
from astro.ephem.search import wrap180

Context = Literal["transit", "natal"]


@dataclass(frozen=True, slots=True)
class Point:
    """One end of a possible aspect.

    `speed` is None for a point that does not move in the relevant frame: an
    angle, or a natal position being transited. A point with no speed is never
    treated as the moving body.
    """

    name: str
    longitude: float
    speed: float | None = None
    kind: Literal["body", "angle", "natal"] = "body"

    @property
    def retrograde(self) -> bool:
        return self.speed is not None and self.speed < 0.0

    @property
    def sign_index(self) -> int:
        return int(self.longitude // 30) % 12

    @property
    def sign(self) -> str:
        return SIGNS[self.sign_index]

    @classmethod
    def of(cls, position: Position, *, kind: Literal["body", "natal"] = "body") -> Point:
        return cls(
            name=position.body,
            longitude=position.longitude,
            speed=position.speed if kind == "body" else None,
            kind=kind,
        )

    @classmethod
    def angle(cls, name: str, longitude: float) -> Point:
        return cls(name=name, longitude=longitude, speed=None, kind="angle")


@dataclass(frozen=True, slots=True)
class Contact:
    """One relationship a pack sees between two points.

    `offset` is signed degrees from exactitude, negative while the aspect is
    still closing and positive once it has separated. The sign is what makes an
    asymmetric window mean anything.
    """

    pack_id: str
    a: str
    b: str
    aspect: Aspect
    separation: float        # actual angular separation, 0-180
    offset: float            # signed degrees from exact; negative = applying
    window: Window
    strength: float
    moving: str              # whose motion is closing or opening it
    kind: Literal["aspect", "aversion"] = "aspect"
    surfaced_because: str | None = None   # set when kept despite low strength
    redundant_with: str | None = None     # a mirror of another contact, not new information

    @property
    def applying(self) -> bool:
        return self.offset < 0.0

    @property
    def phase(self) -> str:
        if self.kind == "aversion":
            return "averse"
        if abs(self.offset) < 1e-6:
            return "exact"
        return "applying" if self.applying else "separating"

    def describe(self) -> str:
        tail = f"  [mirror of {self.redundant_with}]" if self.redundant_with else ""
        if self.kind == "aversion":
            return (
                f"{self.a} is averse to {self.b} "
                f"({self.separation:.2f}° apart, {self.aspect.angle:g}° sign relation)"
                + tail
            )
        return (
            f"{self.a} {self.aspect.name} {self.b}  "
            f"{self.offset:+.2f}° ({self.phase}), strength {self.strength:.3f}" + tail
        )


def _signed_offset(a: Point, b: Point, aspect: Aspect) -> tuple[float, float, str]:
    """Signed degrees from exactitude, the separation, and the moving body.

    The sign convention: negative while |separation - angle| is shrinking.
    Which of ±angle is solved for is whichever the pair is actually near, since
    for every aspect but 0° and 180° there are two.
    """
    delta = wrap180(b.longitude - a.longitude)
    # Always solve both +angle and -angle. The 180 needs it as much as the 60:
    # wrap180 returns a value in (-180, 180], so an opposition can land at
    # -179.5, and solving only +180 made the offset -359.5 and the aspect
    # invisible. Which sign wrap180 returns depends on the order of the two
    # bodies, so the bug appeared and vanished with the pair order.
    candidates = (aspect.angle, -aspect.angle)
    raw = min(candidates, key=lambda target: abs(delta - target))
    offset = delta - raw

    speed_a = a.speed or 0.0
    speed_b = b.speed or 0.0
    rate = speed_b - speed_a          # d(delta)/dt, so also d(offset)/dt

    # Applying when |offset| is shrinking. If nothing moves, call it separating
    # rather than guess -- a motionless pair has no direction.
    signed = -abs(offset) if offset * rate < 0.0 else abs(offset)

    movers = [p for p in (a, b) if p.speed is not None]
    moving = (
        max(movers, key=lambda p: abs(p.speed or 0.0)).name if movers else a.name
    )
    return signed, abs(delta), moving


def _strength(aspect: Aspect, window: Window, offset: float) -> float:
    """Amplitude at this offset, 0 outside the window.

    The peak need not sit at exactitude. Mars peaks two degrees before and is
    often finished by the time the aspect perfects; Jupiter peaks two degrees
    after and frequently has not begun. Falloff is linear from the peak to each
    end of the window, which is the simplest curve that honours the shape the
    pack describes; a better curve is a tuning question, not a doctrine one.
    """
    if offset < -window.lead or offset > window.lag:
        return 0.0
    reach = (
        window.peak + window.lead if offset < window.peak else window.lag - window.peak
    )
    if reach <= 0.0:
        falloff = 1.0 if abs(offset - window.peak) < 1e-9 else 0.0
    else:
        falloff = max(0.0, 1.0 - abs(offset - window.peak) / reach)
    return aspect.weight * window.amplitude * falloff


def contact(
    pack: Pack,
    a: Point,
    b: Point,
    aspect: Aspect,
    *,
    context: Context = "natal",
    moving: str | None = None,
) -> Contact | None:
    """The one contact this pack sees for this aspect between these points, if any."""
    pack.require_usable()
    offset, separation, inferred_moving = _signed_offset(a, b, aspect)
    mover = moving or inferred_moving
    other = b.name if mover == a.name else a.name
    retrograde = (a if a.name == mover else b).retrograde

    window = pack.window(
        aspect, moving=mover, other=other, retrograde=retrograde, context=context
    )
    strength = _strength(aspect, window, offset)
    if strength <= 0.0 and not aspect.always_surface:
        return None
    return Contact(
        pack_id=pack.id,
        a=a.name,
        b=b.name,
        aspect=aspect,
        separation=separation,
        offset=offset,
        window=window,
        strength=strength,
        moving=mover,
        surfaced_because=(
            "pack marks this aspect always_surface: it is minor in force but marks "
            "a cycle opening or closing"
            if strength <= 0.0 and aspect.always_surface
            else None
        ),
    )


def aversions(pack: Pack, a: Point, b: Point) -> tuple[Contact, ...]:
    """Aversion relations, which are a matter of signs rather than degrees.

    Hellenistic aversion is a sign relation -- signs that cannot see each other
    -- so it is computed from sign distance and carries no orb. Giving it one
    would be inventing a figure the doctrine does not have.
    """
    angles = pack.aversions()
    if not angles:
        return ()
    distance = (b.sign_index - a.sign_index) % 12
    found: list[Contact] = []
    for angle in angles:
        steps = int(round(angle / 30.0))
        if distance in (steps, (12 - steps) % 12):
            definition = Aspect(name="aversion", angle=angle, weight=0.0)
            found.append(
                Contact(
                    pack_id=pack.id,
                    a=a.name,
                    b=b.name,
                    aspect=definition,
                    separation=abs(wrap180(b.longitude - a.longitude)),
                    offset=0.0,
                    window=Window(
                        lead=0.0,
                        lag=0.0,
                        basis=(
                            f"sign relation, not degrees: {a.sign} to {b.sign} is "
                            f"{distance} sign(s) ({pack.id} holds this to be aversion)"
                        ),
                    ),
                    strength=0.0,
                    moving=a.name,
                    kind="aversion",
                    surfaced_because="a relation of non-relation is still a finding",
                )
            )
    return tuple(found)


def between(
    pack: Pack,
    a: Point,
    b: Point,
    *,
    context: Context = "natal",
    moving: str | None = None,
    include_aversion: bool = True,
) -> tuple[Contact, ...]:
    """Everything this pack sees between two points."""
    found: list[Contact] = []
    for aspect in pack.aspects():
        try:
            hit = contact(pack, a, b, aspect, context=context, moving=moving)
        except PackError:
            raise
        if hit is not None:
            found.append(hit)
    if include_aversion:
        found.extend(aversions(pack, a, b))
    return tuple(found)


@dataclass(frozen=True, slots=True)
class Omission:
    """A pair this pack was not asked about, and why.

    An omission is a result. A pack that holds the nodes do not cast rays is
    saying something, and a pack that has no orb for an angle is admitting a
    gap. Both would otherwise look identical to "no aspect found".
    """

    a: str
    b: str
    reason: str
    kind: Literal["doctrine", "gap"]

    def __str__(self) -> str:
        return f"{self.a} / {self.b} -- not assessed ({self.kind}): {self.reason}"


@dataclass(frozen=True, slots=True)
class Aspectarian:
    """What one pack sees in one set of points, plus what it declined to see."""

    pack_id: str
    pack_name: str
    contacts: tuple[Contact, ...]
    omissions: tuple[Omission, ...] = ()
    disclosures: tuple[Disclosure, ...] = ()
    points: tuple[str, ...] = ()          # what this pack was given to look at

    def __iter__(self):
        return iter(self.contacts)

    def __len__(self) -> int:
        return len(self.contacts)

    @property
    def distinct(self) -> tuple[Contact, ...]:
        """Contacts that are not a mirror of another across an axis."""
        return tuple(c for c in self.contacts if c.redundant_with is None)

    @property
    def mirrors(self) -> tuple[Contact, ...]:
        return tuple(c for c in self.contacts if c.redundant_with is not None)

    def by_strength(self, minimum: float) -> tuple[Contact, ...]:
        """Contacts at or above a strength, plus the ones the pack always surfaces."""
        return tuple(
            c
            for c in self.contacts
            if c.strength >= minimum or c.surfaced_because is not None
        )


def opposed_points(points: tuple[Point, ...], *, tolerance: float = 0.01) -> dict[str, str]:
    """Points that sit 180 degrees apart, so an aspect to one implies one to the other.

    MC and IC, ASC and DSC, and the two nodes are each a single axis drawn at
    both ends. Every square to the MC is also a square to the IC. These are not
    suppressed, because suppressing them would hide a row the chart really
    contains; they are labelled, so a count of contacts is not mistaken for a
    count of distinct findings.
    """
    pairs: dict[str, str] = {}
    for index, first in enumerate(points):
        for second in points[index + 1 :]:
            if abs(abs(wrap180(second.longitude - first.longitude)) - 180.0) <= tolerance:
                earlier, later = sorted((first.name, second.name))
                # Both ends map to one canonical name, the earlier one to itself.
                # Mapping only the later end was a bug: the contact naming the
                # earlier end then never registered, so neither of a mirrored
                # pair was ever recognised as a mirror of the other.
                pairs[later] = earlier
                pairs[earlier] = earlier
    return pairs


def mark_mirrors(
    contacts: tuple[Contact, ...] | list[Contact], points: tuple[Point, ...]
) -> tuple[Contact, ...]:
    """Label contacts that restate another contact across an axis.

    An axis is drawn at both ends, so a body at angle θ to one end is at
    180 − θ to the other: Neptune conjunct the MC is Neptune opposite the IC,
    and Mars inconjunct the south node is Mars semisextile the north node. One
    configuration, two rows.

    Which row is kept is not arbitrary and not first-come: the strongest is
    primary. That matters because a pack can weight the two ends of one
    geometry differently -- the hatch pack puts 0.85 on the 150° and 0.35 on
    the 30°, so the same Mars-to-nodal-axis contact is a major finding read
    from one end and a minor one read from the other. When that happens the
    label says so, because the disagreement is between the pack and itself.
    """
    mirrored = opposed_points(points)
    if not mirrored:
        return tuple(contacts)

    groups: dict[tuple[str, str, float], list[int]] = {}
    passthrough: list[int] = []
    items = list(contacts)
    for index, item in enumerate(items):
        left = mirrored.get(item.a, item.a)
        right = mirrored.get(item.b, item.b)
        if (item.a not in mirrored and item.b not in mirrored) or left == right:
            # left == right is the axis reported against itself (the nodes'
            # opposition, ASC opposite DSC). That is the axis, not a mirror of
            # something else, so it stands.
            passthrough.append(index)
            continue
        groups.setdefault(
            (*sorted((left, right)), round(abs(item.offset), 6)), []
        ).append(index)

    out = list(items)
    for members in groups.values():
        if len(members) == 1:
            continue
        primary = max(members, key=lambda i: (items[i].strength, -abs(items[i].offset)))
        for index in members:
            if index == primary:
                continue
            head = items[primary]
            label = f"{head.a} {head.aspect.name} {head.b}"
            if items[index].aspect.name != head.aspect.name:
                label += (
                    f"; same geometry, but this pack weights {items[index].aspect.name} "
                    f"{items[index].aspect.weight:g} against {head.aspect.name} "
                    f"{head.aspect.weight:g}"
                )
            out[index] = replace(items[index], redundant_with=label)
    _ = passthrough
    return tuple(out)


def _assessable(
    pack: Pack, a: Point, b: Point
) -> Omission | None:
    """Whether this pack will assess this pair at all."""
    casting = pack.casting_bodies()
    if casting is not None:
        for point in (a, b):
            if point.kind != "angle" and point.name not in casting:
                return Omission(
                    a.name,
                    b.name,
                    pack.casting_note()
                    or f"{point.name} is not among the bodies this pack holds to cast aspects",
                    "doctrine",
                )
    can_aspect_angles, why_not = pack.aspects_angles()
    if not can_aspect_angles and (a.kind == "angle" or b.kind == "angle"):
        return Omission(a.name, b.name, why_not or "no orb defined for an angle", "gap")
    return None


def aspectarian(
    pack: Pack,
    points: dict[str, Point] | tuple[Point, ...],
    *,
    context: Context = "natal",
    include_aversion: bool = True,
) -> Aspectarian:
    """Every contact this pack sees among a set of points, ranked.

    Each unordered pair is considered once. Pairs the pack declines to assess
    come back as omissions rather than as silence.
    """
    pack.require_usable()
    items = tuple(points.values()) if isinstance(points, dict) else tuple(points)
    found: list[Contact] = []
    skipped: list[Omission] = []
    for index, first in enumerate(items):
        for second in items[index + 1 :]:
            if first.speed is None and second.speed is None:
                # Neither point moves in this frame, so the pair has no applying
                # or separating direction and no pack keys a window to it. An
                # angle-to-angle "aspect" (ASC square MC) is a property of the
                # house system, not a contact, so it is not reported as one.
                continue
            omission = _assessable(pack, first, second)
            if omission is not None:
                skipped.append(omission)
                continue
            found.extend(
                between(
                    pack,
                    first,
                    second,
                    context=context,
                    include_aversion=include_aversion,
                )
            )
    return Aspectarian(
        pack_id=pack.id,
        pack_name=pack.name,
        contacts=rank(mark_mirrors(found, items)),
        omissions=tuple(skipped),
        disclosures=pack.disclosures(),
        points=tuple(p.name for p in items),
    )


def transits(
    pack: Pack,
    moving_points: dict[str, Point] | tuple[Point, ...],
    natal_points: dict[str, Point] | tuple[Point, ...],
    *,
    include_aversion: bool = True,
) -> Aspectarian:
    """Every contact this pack sees from transiting bodies to natal positions.

    This is the case the hatch pack's windows are actually written for: the
    window is keyed to the transiting body, which is passed explicitly rather
    than inferred from speed.
    """
    pack.require_usable()
    movers = (
        tuple(moving_points.values())
        if isinstance(moving_points, dict)
        else tuple(moving_points)
    )
    targets = (
        tuple(natal_points.values())
        if isinstance(natal_points, dict)
        else tuple(natal_points)
    )
    found: list[Contact] = []
    skipped: list[Omission] = []
    for mover in movers:
        fixed = Point(
            name=mover.name, longitude=mover.longitude, speed=mover.speed, kind="body"
        )
        for target in targets:
            still = Point(
                name=target.name, longitude=target.longitude, speed=None, kind="natal"
            )
            omission = _assessable(pack, fixed, still)
            if omission is not None:
                skipped.append(omission)
                continue
            found.extend(
                between(
                    pack,
                    fixed,
                    still,
                    context="transit",
                    moving=mover.name,
                    include_aversion=include_aversion,
                )
            )
    return Aspectarian(
        pack_id=pack.id,
        pack_name=pack.name,
        contacts=rank(mark_mirrors(found, movers + targets)),
        omissions=tuple(skipped),
        disclosures=pack.disclosures(),
        points=tuple(p.name for p in movers + targets),
    )


def rank(contacts: list[Contact] | tuple[Contact, ...]) -> tuple[Contact, ...]:
    """Strongest first; ties broken by tightness, then by name for stability.

    Aversions and always-surface contacts have no strength, so they sort last
    among themselves rather than being dropped.
    """
    return tuple(
        sorted(
            contacts,
            key=lambda c: (
                c.redundant_with is not None,
                -c.strength,
                c.kind != "aspect",
                abs(c.offset),
                c.a,
                c.b,
                c.aspect.name,
            ),
        )
    )
