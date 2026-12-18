"""The school-pack loader. A pack is doctrine as data; this is the data layer."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from astro.doctrine import pack

ALL = pack.available()


def test_every_pack_on_disk_loads() -> None:
    assert ALL, "no school packs found"
    for name in ALL:
        loaded = pack.load(name)
        assert loaded.id == name


def test_load_reports_what_is_available_when_asked_for_a_pack_that_is_not() -> None:
    with pytest.raises(pack.PackError) as caught:
        pack.load("not-a-school")
    assert "available" in str(caught.value)


@pytest.mark.parametrize("name", ALL)
def test_pack_declares_a_window_model_or_is_a_declared_stub(name: str) -> None:
    """Silence about the orb model is not allowed; a stub must say it is one."""
    loaded = pack.load(name)
    if loaded.window_model == pack.UNKNOWN:
        assert not loaded.usable, (
            f"pack '{name}' is usable but declares no influence-window model"
        )


def test_the_cosmodynamics_stub_refuses_to_produce_a_reading() -> None:
    stub = pack.load("cosmodynamics")
    assert not stub.usable
    assert stub.blocked_on == "primary_text"
    with pytest.raises(pack.PackUnusable) as caught:
        stub.require_usable()
    assert "deliberately not guessed" in str(caught.value)


def test_unknown_fields_surface_as_disclosures_rather_than_defaults() -> None:
    stub = pack.load("cosmodynamics")
    unknown = {d.where for d in stub.disclosures() if d.kind == "unknown"}
    assert {"zodiac", "aspects", "rulerships", "influence_windows"} <= unknown


def test_seeded_values_are_disclosed_however_deeply_nested() -> None:
    hatch = pack.load("hatch")
    seeded = {d.where for d in hatch.disclosures() if d.kind == "seeded"}
    assert "influence_windows" in seeded
    # Two levels down, which an earlier non-recursive walk missed entirely.
    assert "emphasis.sun_moon_shift" in seeded


def test_an_authors_own_dissent_from_his_pack_is_recorded() -> None:
    hatch = pack.load("hatch")
    contested = {d.where: d.detail for d in hatch.disclosures() if d.kind == "contested"}
    assert "rulerships.taurus" in contested
    assert "rulerships.virgo" in contested


def test_packs_disagree_about_what_an_orb_attaches_to() -> None:
    """The structural axis, not a detail: three models across four packs."""
    models = {p.id: p.window_model for p in pack.load_all(usable_only=True)}
    assert models["modern-western"] == "symmetric"
    assert models["hellenistic"] == "moiety"
    assert models["hatch"] == "asymmetric"


def test_hatch_counts_transit_houses_from_the_sun_and_the_others_do_not() -> None:
    hatch = pack.load("hatch")
    assert hatch.delineation_frame() == "zodiac"
    assert hatch.house_frames()["zodiac"]["counted_from"] == "sun"
    for other in ("modern-western", "hellenistic", "uranian"):
        assert pack.load(other).delineation_frame() == "natal"


def test_the_inconjunct_is_promoted_in_hatch_and_denied_in_hellenistic() -> None:
    hatch = {a.angle: a for a in pack.load("hatch").aspects()}
    modern = {a.angle: a for a in pack.load("modern-western").aspects()}
    assert hatch[150.0].weight == 0.85
    assert modern[150.0].weight == 0.30
    assert 150.0 in pack.load("hellenistic").aversions()
    assert 150.0 not in pack.load("hellenistic").aspect_angles()
    assert 150.0 in pack.load("uranian").excluded_angles()


def test_a_disabled_aspect_is_excluded_unless_asked_for() -> None:
    modern = pack.load("modern-western")
    assert 72.0 not in modern.aspect_angles()
    assert 72.0 in {a.angle for a in modern.aspects(include_disabled=True)}


# --- bodies ------------------------------------------------------------


def test_node_names_are_resolved_by_doctrine_not_by_default() -> None:
    assert pack.load("hatch").resolve_body("north_node") == "true_node"
    assert pack.load("hellenistic").resolve_body("north_node") == "mean_node"
    assert pack.load("hellenistic").resolve_body("south_node") == "mean_south_node"


def test_a_pack_that_does_not_say_which_node_it_means_gets_an_error(tmp_path: Path) -> None:
    """Silently choosing the true node would be choosing doctrine."""
    path = tmp_path / "mute.yaml"
    path.write_text(
        textwrap.dedent(
            """
            id: mute
            name: Mute
            bodies:
              planets: [sun]
              points: [north_node]
            """
        )
    )
    mute = pack.load(path)
    assert mute.node_type == pack.UNKNOWN
    with pytest.raises(pack.PackError) as caught:
        mute.resolve_body("north_node")
    assert "doctrine" in str(caught.value)


# --- windows -----------------------------------------------------------


def _aspect(angle: float, **kwargs: object) -> pack.Aspect:
    return pack.Aspect(name=f"{angle:g}", angle=angle, **kwargs)  # type: ignore[arg-type]


def test_symmetric_window_is_the_aspects_orb_on_both_sides() -> None:
    modern = pack.load("modern-western")
    trine = next(a for a in modern.aspects() if a.angle == 120.0)
    window = modern.window(trine, moving="mars", other="sun")
    assert (window.lead, window.lag, window.peak) == (7.0, 7.0, 0.0)
    assert "symmetric orb 7.0" in window.basis


def test_moiety_window_is_half_the_sum_of_the_two_bodies_orbs() -> None:
    hellenistic = pack.load("hellenistic")
    square = next(a for a in hellenistic.aspects() if a.angle == 90.0)
    window = hellenistic.window(square, moving="sun", other="saturn")
    assert window.lead == window.lag == (15 + 9) / 2
    assert "moiety" in window.basis


def test_a_missing_moiety_is_an_error_not_an_invented_number() -> None:
    hellenistic = pack.load("hellenistic")
    square = next(a for a in hellenistic.aspects() if a.angle == 90.0)
    with pytest.raises(pack.PackError) as caught:
        hellenistic.window(square, moving="pluto", other="sun")
    assert "not a value to invent" in str(caught.value)


def test_asymmetric_windows_are_keyed_to_the_moving_body_and_are_not_symmetric() -> None:
    hatch = pack.load("hatch")
    square = next(a for a in hatch.aspects() if a.angle == 90.0)
    mars = hatch.window(square, moving="mars", other="sun")
    jupiter = hatch.window(square, moving="jupiter", other="sun")
    assert (mars.lead, mars.lag, mars.peak) == (6.0, 1.0, -2.0)
    assert (jupiter.lead, jupiter.lag, jupiter.peak) == (1.0, 6.0, 2.0)
    assert mars.lead != mars.lag, "the whole point of the model"
    assert mars.seeded and jupiter.seeded


def test_hatch_windows_applied_to_a_natal_pair_are_flagged_as_substituted() -> None:
    """The pack defines windows for TRANSITING bodies. Natal use is a stand-in."""
    hatch = pack.load("hatch")
    square = next(a for a in hatch.aspects() if a.angle == 90.0)
    transit = hatch.window(square, moving="mars", other="sun", context="transit")
    natal = hatch.window(square, moving="mars", other="sun", context="natal")
    assert not transit.substituted
    assert natal.substituted
    assert "SUBSTITUTED" in natal.basis


def test_mercury_retrograde_raises_its_own_amplitude_by_the_packs_own_rule() -> None:
    hatch = pack.load("hatch")
    square = next(a for a in hatch.aspects() if a.angle == 90.0)
    direct = hatch.window(square, moving="mercury", other="sun")
    retro = hatch.window(square, moving="mercury", other="sun", retrograde=True)
    assert direct.amplitude == 0.4
    assert retro.amplitude == 1.0


def test_a_body_with_no_window_is_an_error_naming_the_ones_defined() -> None:
    hatch = pack.load("hatch")
    square = next(a for a in hatch.aspects() if a.angle == 90.0)
    with pytest.raises(pack.PackError) as caught:
        hatch.window(square, moving="ceres", other="sun")
    assert "defines none for 'ceres'" in str(caught.value)
    assert "mars" in str(caught.value)


def test_hellenistic_says_which_bodies_cast_rays_and_which_do_not() -> None:
    hellenistic = pack.load("hellenistic")
    casting = hellenistic.casting_bodies()
    assert casting is not None
    assert "saturn" in casting and "mean_node" not in casting
    can_aspect_angles, why_not = hellenistic.aspects_angles()
    assert not can_aspect_angles
    assert why_not and "invented orb" in why_not


def test_a_pack_that_names_no_casting_set_lets_every_body_cast() -> None:
    assert pack.load("modern-western").casting_bodies() is None
    assert pack.load("modern-western").aspects_angles()[0] is True
