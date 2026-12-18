"""The aspect engine. Every number it uses must come from a pack, not from here."""

from __future__ import annotations

import pytest

from astro.doctrine import aspects, pack

HATCH = pack.load("hatch")
MODERN = pack.load("modern-western")
HELLENISTIC = pack.load("hellenistic")
URANIAN = pack.load("uranian")

# Typical daily motion, used only to give a pair a direction of travel.
FAST = 1.0
SLOW = 0.03


def moving(name: str, longitude: float, speed: float = FAST) -> aspects.Point:
    return aspects.Point(name=name, longitude=longitude, speed=speed)


def fixed(name: str, longitude: float) -> aspects.Point:
    return aspects.Point(name=name, longitude=longitude, speed=None, kind="natal")


def square_of(school: pack.Pack) -> pack.Aspect:
    return next(a for a in school.aspects() if a.angle == 90.0)


# --- geometry ----------------------------------------------------------


def test_an_aspect_is_solved_in_both_directions() -> None:
    """Every aspect but 0 and 180 has two solutions; a sextile is a sextile
    whether the second body is 60 degrees ahead or 60 behind."""
    sextile = next(a for a in MODERN.aspects() if a.angle == 60.0)
    ahead = aspects.contact(MODERN, moving("mars", 10.0), fixed("sun", 70.0), sextile)
    behind = aspects.contact(MODERN, moving("mars", 70.0), fixed("sun", 10.0), sextile)
    assert ahead is not None and behind is not None
    assert ahead.offset == pytest.approx(0.0, abs=1e-9)
    assert behind.offset == pytest.approx(0.0, abs=1e-9)


def test_an_opposition_is_found_whichever_way_round_the_pair_is_given() -> None:
    """Regression. wrap180 returns a value in (-180, 180], so an opposition can
    come back as -179.5. Solving only +180 made the offset -359.5 and the
    aspect vanished -- and because the sign depends on the order of the two
    bodies, the same opposition was visible one way round and invisible the
    other."""
    opposition = next(a for a in MODERN.aspects() if a.angle == 180.0)
    forward = aspects.contact(
        MODERN, moving("neptune", 300.0, SLOW), fixed("ic", 120.5), opposition
    )
    backward = aspects.contact(
        MODERN, moving("neptune", 120.5, SLOW), fixed("ic", 300.0), opposition
    )
    assert forward is not None and backward is not None
    assert abs(forward.offset) == pytest.approx(0.5)
    assert abs(backward.offset) == pytest.approx(0.5)


def test_an_aspect_across_zero_aries_is_found() -> None:
    conjunction = next(a for a in MODERN.aspects() if a.angle == 0.0)
    hit = aspects.contact(MODERN, moving("mars", 359.0), fixed("sun", 1.0), conjunction)
    assert hit is not None
    assert hit.separation == pytest.approx(2.0)


def test_applying_and_separating_are_read_from_relative_motion() -> None:
    square = square_of(MODERN)
    # Mars at 8 degrees closing on a square to a natal Sun at 100.
    closing = aspects.contact(MODERN, moving("mars", 8.0), fixed("sun", 100.0), square)
    assert closing is not None and closing.applying and closing.phase == "applying"
    # Mars past it at 12 degrees, still moving forward: separating.
    past = aspects.contact(MODERN, moving("mars", 12.0), fixed("sun", 100.0), square)
    assert past is not None and not past.applying and past.phase == "separating"


def test_a_retrograde_body_past_exact_is_applying_again() -> None:
    square = square_of(MODERN)
    hit = aspects.contact(
        MODERN, moving("mars", 12.0, speed=-FAST), fixed("sun", 100.0), square
    )
    assert hit is not None and hit.applying


# --- strength ----------------------------------------------------------


def test_symmetric_strength_falls_off_evenly_on_both_sides() -> None:
    square = square_of(MODERN)
    before = aspects.contact(MODERN, moving("mars", 7.0), fixed("sun", 100.0), square)
    after = aspects.contact(MODERN, moving("mars", 13.0), fixed("sun", 100.0), square)
    assert before is not None and after is not None
    assert before.strength == pytest.approx(after.strength)


def test_mars_peaks_before_exact_and_jupiter_after_in_the_hatch_model() -> None:
    """The distinctive claim of the book: a transit's force is not centred on
    exactitude. Mars often concludes before it; Jupiter often has not begun."""
    square = square_of(HATCH)

    def strength(body: str, offset: float) -> float:
        hit = aspects.contact(
            HATCH, moving(body, 10.0 + offset), fixed("sun", 100.0), square,
            context="transit",
        )
        return hit.strength if hit else 0.0

    assert strength("mars", -2.0) > strength("mars", 0.0)
    assert strength("mars", -2.0) > strength("mars", +0.5)
    assert strength("jupiter", +2.0) > strength("jupiter", 0.0)
    assert strength("jupiter", +2.0) > strength("jupiter", -0.5)


def test_mars_has_almost_no_separating_window_and_jupiter_almost_no_applying() -> None:
    square = square_of(HATCH)

    def seen(body: str, offset: float) -> bool:
        return (
            aspects.contact(
                HATCH, moving(body, 10.0 + offset), fixed("sun", 100.0), square,
                context="transit",
            )
            is not None
        )

    assert seen("mars", -5.0) and not seen("mars", +3.0)
    assert seen("jupiter", +5.0) and not seen("jupiter", -3.0)


def test_the_moon_is_deliberately_quiet_in_hatch_and_loud_in_modern_western() -> None:
    """Not a bug in either pack: a real disagreement about what the Moon weighs."""
    conj_h = next(a for a in HATCH.aspects() if a.angle == 0.0)
    conj_m = next(a for a in MODERN.aspects() if a.angle == 0.0)
    hatch_hit = aspects.contact(
        HATCH, moving("moon", 100.5), fixed("chiron", 100.0), conj_h, context="transit"
    )
    modern_hit = aspects.contact(
        MODERN, moving("moon", 100.5), fixed("chiron", 100.0), conj_m
    )
    assert hatch_hit is not None and modern_hit is not None
    assert hatch_hit.strength < 0.3 < modern_hit.strength


def test_a_contact_outside_the_window_is_not_reported() -> None:
    square = square_of(MODERN)
    assert aspects.contact(MODERN, moving("mars", 0.0), fixed("sun", 100.0), square) is None


def test_the_semisextile_is_surfaced_by_hatch_even_at_zero_strength() -> None:
    """The pack marks it always_surface: minor in force, but it marks a cycle
    opening or closing, and dropping it would hide the cycle."""
    semisextile = next(a for a in HATCH.aspects() if a.angle == 30.0)
    assert semisextile.always_surface
    far = aspects.contact(
        HATCH, moving("sun", 100.0), fixed("saturn", 300.0), semisextile, context="transit"
    )
    assert far is not None
    assert far.strength == 0.0
    assert far.surfaced_because is not None


# --- aversion ----------------------------------------------------------


def test_hellenistic_aversion_is_a_sign_relation_and_carries_no_orb() -> None:
    # Aries 29 and Taurus 1 are two degrees apart but one sign apart: averse.
    found = aspects.aversions(HELLENISTIC, moving("sun", 29.0), fixed("saturn", 31.0))
    assert [c.aspect.angle for c in found] == [30.0]
    assert found[0].window.lead == 0.0
    assert "sign relation, not degrees" in found[0].window.basis


def test_a_pack_without_aversion_emits_none() -> None:
    assert aspects.aversions(MODERN, moving("sun", 29.0), fixed("saturn", 31.0)) == ()


# --- omissions ---------------------------------------------------------


def test_hellenistic_declines_the_nodes_as_doctrine_and_the_angles_as_a_gap() -> None:
    points = (
        moving("sun", 10.0, SLOW),
        fixed("mean_node", 100.0),
        aspects.Point.angle("asc", 190.0),
    )
    reading = aspects.aspectarian(HELLENISTIC, points)
    kinds = {(o.a, o.b): o.kind for o in reading.omissions}
    assert kinds[("sun", "mean_node")] == "doctrine"
    assert kinds[("sun", "asc")] == "gap"


def test_an_omission_is_not_the_same_as_finding_nothing() -> None:
    points = (moving("sun", 10.0, SLOW), fixed("mean_node", 100.0))
    reading = aspects.aspectarian(HELLENISTIC, points)
    assert reading.contacts == ()
    assert len(reading.omissions) == 1, "silence would have looked identical"


# --- mirrors -----------------------------------------------------------


def test_an_axis_is_reported_once_and_the_other_end_labelled() -> None:
    points = (
        moving("neptune", 300.0, SLOW),
        aspects.Point.angle("mc", 300.5),
        aspects.Point.angle("ic", 120.5),
    )
    reading = aspects.aspectarian(MODERN, points)
    assert len(reading.distinct) == 1
    assert len(reading.mirrors) == 1
    assert reading.distinct[0].aspect.name == "conjunction"
    assert reading.mirrors[0].redundant_with is not None


def test_the_stronger_end_of_a_mirrored_pair_is_the_one_kept() -> None:
    """Hatch weights the 150 at 0.85 and the 30 at 0.35, so the same geometry
    read from the two ends of the nodal axis is a major finding one way and a
    minor one the other. The pack disagreeing with itself is worth printing."""
    points = (
        moving("mars", 100.0),
        fixed("north", 250.0),
        fixed("south", 70.0),
    )
    # north/south are 180 apart; mars is 150 from one and 30 from the other.
    reading = aspects.aspectarian(HATCH, points, context="transit")
    primary = [c for c in reading.distinct if c.b in ("north", "south")]
    assert any(c.aspect.name == "inconjunct" for c in primary)
    mirrored = [c for c in reading.mirrors if c.aspect.name == "semisextile"]
    assert mirrored, "the 30 should be labelled as the mirror, not the 150"
    assert "weights semisextile 0.35 against inconjunct 0.85" in (
        mirrored[0].redundant_with or ""
    )


def test_an_axis_against_itself_is_not_called_a_mirror() -> None:
    points = (moving("north", 100.0, SLOW), moving("south", 280.0, SLOW))
    reading = aspects.aspectarian(MODERN, points)
    assert [c.aspect.name for c in reading.distinct] == ["opposition"]
    assert reading.mirrors == ()


# --- ranking and the Phase 2 acceptance criterion ----------------------


def _chart() -> dict[str, aspects.Point]:
    """A fixed set of points, so the comparison below is about the packs."""
    return {
        "sun": moving("sun", 236.3, 1.01),
        "moon": moving("moon", 233.0, 13.2),
        "mercury": moving("mercury", 221.9, 1.3),
        "venus": moving("venus", 231.4, 1.2),
        "mars": moving("mars", 176.2, 0.6),
        "jupiter": moving("jupiter", 311.9, 0.05),
        "saturn": moving("saturn", 28.2, -0.06),
        "uranus": moving("uranus", 309.2, 0.04),
        "neptune": moving("neptune", 299.8, 0.03),
        "pluto": moving("pluto", 247.5, 0.02),
        "chiron": moving("chiron", 233.9, 0.02),
    }


def test_swapping_the_pack_changes_the_aspect_list_and_the_ordering() -> None:
    """Phase 2's acceptance criterion, stated in docs/PLAN.md."""
    points = _chart()
    hatch = aspects.aspectarian(HATCH, points)
    modern = aspects.aspectarian(MODERN, points)

    def rows(reading: aspects.Aspectarian) -> list[tuple[str, str, str]]:
        return [(c.a, c.b, c.aspect.name) for c in reading.distinct]

    assert rows(hatch) != rows(modern), "the list must change"
    assert rows(hatch)[:3] != rows(modern)[:3], "the ordering must change"
    shared = set(rows(hatch)) & set(rows(modern))
    assert shared, "they should still agree about something"


def test_ranking_puts_the_strongest_first_and_mirrors_last() -> None:
    points = _chart()
    points["mc"] = aspects.Point.angle("mc", 299.9)
    points["ic"] = aspects.Point.angle("ic", 119.9)
    reading = aspects.aspectarian(MODERN, points)
    strengths = [c.strength for c in reading.distinct]
    assert strengths == sorted(strengths, reverse=True)
    assert all(c.redundant_with is None for c in reading.contacts[: len(reading.distinct)])


def test_a_stub_pack_refuses_to_run_the_engine() -> None:
    with pytest.raises(pack.PackUnusable):
        aspects.aspectarian(pack.load("cosmodynamics"), _chart())


def test_transits_key_the_window_to_the_transiting_body_not_the_faster_one() -> None:
    """A transiting Jupiter over a natal Moon uses Jupiter's window, although
    the Moon is far faster. In the natal case the faster body is used instead,
    and that substitution is recorded."""
    transiting = (moving("jupiter", 100.5, 0.05),)
    natal = (fixed("moon", 100.0),)
    reading = aspects.transits(HATCH, transiting, natal)
    assert reading.contacts
    hit = reading.contacts[0]
    assert hit.moving == "jupiter"
    assert (hit.window.lead, hit.window.lag) == (1.0, 6.0)
    assert not hit.window.substituted
