"""Cross-school comparison. The disagreement is the output, not a side effect."""

from __future__ import annotations

from astro.doctrine import aspects, compare, pack

PACKS = [pack.load(p) for p in ("hatch", "modern-western", "hellenistic", "uranian")]
BY_ID = {p.id: p for p in PACKS}


def moving(name: str, longitude: float, speed: float = 0.5) -> aspects.Point:
    return aspects.Point(name=name, longitude=longitude, speed=speed)


# --- doctrine, before any chart ----------------------------------------


def test_the_three_structural_axes_come_back_as_divergences() -> None:
    axes = {d.axis: d for d in compare.diff_doctrine(PACKS)}
    assert axes["what an orb attaches to"].answers == {
        "hatch": "asymmetric",
        "modern-western": "symmetric",
        "hellenistic": "moiety",
        "uranian": "symmetric",
    }
    assert "from sun" in axes["what houses are counted from"].answers["hatch"]
    assert "natal" in axes["what houses are counted from"].answers["modern-western"]


def test_the_150_is_flagged_as_a_direct_contradiction_not_a_difference() -> None:
    axes = {d.axis: d for d in compare.diff_doctrine(PACKS)}
    divergence = axes["150°"]
    assert divergence.note is not None
    assert "impossibility of relation" in divergence.note
    assert divergence.answers["hatch"].startswith("inconjunct")
    assert divergence.answers["hellenistic"] == "AVERSION (not an aspect)"
    assert divergence.answers["uranian"] == "excluded"


def test_packs_that_mean_different_points_by_node_are_called_out() -> None:
    axes = {d.axis: d for d in compare.diff_doctrine(PACKS)}
    divergence = axes["lunar node"]
    assert divergence.answers["hatch"] == "true node"
    assert divergence.answers["hellenistic"] == "mean node"
    assert divergence.note and "not reading the same sky" in divergence.note


def test_an_axis_every_pack_agrees_on_is_dropped_except_the_zodiac() -> None:
    pair = [BY_ID["hatch"], BY_ID["modern-western"]]
    axes = {d.axis for d in compare.diff_doctrine(pair)}
    assert "zodiac" in axes, "stated even when unanimous: it is the premise"
    # Both weight the square 0.85 and the trine 0.75; nothing to report.
    assert "90°" not in axes
    assert "120°" not in axes
    # But they weight the 150 at 0.85 and 0.30, which is the whole argument.
    assert "150°" in axes


def test_all_four_packs_weight_the_square_differently_so_it_is_reported() -> None:
    axes = {d.axis: d for d in compare.diff_doctrine(PACKS)}
    assert axes["90°"].answers["uranian"] == "square w=1"
    assert axes["90°"].answers["hatch"] == "square w=0.85"


# --- readings ----------------------------------------------------------


def _readings(points: dict[str, aspects.Point]) -> dict[str, aspects.Aspectarian]:
    return {
        school.id: aspects.aspectarian(school, points)
        for school in PACKS
    }


def test_an_aspect_to_one_pack_and_an_aversion_to_another_is_a_contradiction() -> None:
    # Saturn at 10 Aries, Sun at 160: 150 degrees apart, and five signs apart.
    points = {
        "saturn": moving("saturn", 10.0, -0.06),
        "sun": moving("sun", 160.0, 1.0),
    }
    verdicts = compare.diff_readings(_readings(points), PACKS)
    found = [v for v in verdicts if v.geometry == 150.0]
    assert found, "the 150 should have produced a row"
    verdict = found[0]
    assert verdict.kind == "contradicted"
    assert verdict.found_by["hatch"].kind == "aspect"
    assert verdict.found_by["hellenistic"].kind == "aversion"


def test_a_pack_that_does_not_read_a_body_is_not_counted_as_disagreeing() -> None:
    """Hellenistic astrology has no opinion about Pluto. Treating its silence
    as disagreement would manufacture a dispute that nobody is having."""
    points = {
        "pluto": moving("pluto", 100.0, 0.02),
        "venus": moving("venus", 101.0, 1.2),
    }
    verdicts = compare.diff_readings(_readings(points), PACKS)
    conjunction = next(v for v in verdicts if v.geometry == 0.0)
    assert "hellenistic" in conjunction.not_carried
    assert "hellenistic" not in conjunction.silent


def test_packs_can_agree_a_contact_exists_and_disagree_sharply_on_its_weight() -> None:
    points = {
        "moon": moving("moon", 100.5, 13.2),
        "chiron": moving("chiron", 100.0, 0.02),
    }
    verdicts = compare.diff_readings(_readings(points), PACKS)
    conjunction = next(v for v in verdicts if v.geometry == 0.0)
    assert conjunction.kind == "agreed"
    assert conjunction.spread > 0.5, "hatch mutes the Moon; modern western does not"
    assert conjunction.strengths["modern-western"] > conjunction.strengths["hatch"]


def test_the_summary_names_the_widest_weight_disagreement() -> None:
    points = {
        "moon": moving("moon", 100.5, 13.2),
        "chiron": moving("chiron", 100.0, 0.02),
    }
    text = compare.summarise(compare.diff_readings(_readings(points), PACKS))
    assert "widest disagreement" in text
    assert "moon" in text and "chiron" in text


def test_node_readings_carry_the_caveat_that_the_packs_mean_different_points() -> None:
    points = {
        "sun": moving("sun", 10.0, 1.0),
        "true_node": moving("true_node", 100.0, -0.05),
        "mean_node": moving("mean_node", 100.0, -0.05),
    }
    readings = {
        "hatch": aspects.aspectarian(
            BY_ID["hatch"], {"sun": points["sun"], "true_node": points["true_node"]}
        ),
        "uranian": aspects.aspectarian(
            BY_ID["uranian"], {"sun": points["sun"], "mean_node": points["mean_node"]}
        ),
    }
    verdicts = compare.diff_readings(readings, [BY_ID["hatch"], BY_ID["uranian"]])
    square = next(v for v in verdicts if v.geometry == 90.0)
    assert square.caveat is not None
    assert "do not mean the same point" in square.caveat


def test_omissions_are_reported_as_distinct_from_finding_nothing() -> None:
    points = {
        "sun": moving("sun", 10.0, 1.0),
        "mean_node": moving("mean_node", 100.0, -0.05),
    }
    readings = {
        school.id: aspects.aspectarian(school, points)
        for school in (BY_ID["hellenistic"], BY_ID["uranian"])
    }
    verdicts = compare.diff_readings(readings, [BY_ID["hellenistic"], BY_ID["uranian"]])
    square = next(v for v in verdicts if v.geometry == 90.0)
    assert "hellenistic" in square.omitted
    assert "hellenistic" not in square.silent


def test_the_summary_counts_agreement_as_well_as_disagreement() -> None:
    points = {
        "sun": moving("sun", 236.3, 1.0),
        "mercury": moving("mercury", 221.9, 1.3),
        "jupiter": moving("jupiter", 311.9, 0.05),
    }
    text = compare.summarise(compare.diff_readings(_readings(points), PACKS))
    assert "agree" in text and "contradict" in text
