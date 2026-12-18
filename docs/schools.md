# Comparison targets

The point of making doctrine into data is that these can be run against the same chart and
diffed. This file records what each pack is for and what state it's in.

| Pack | State | What it contributes to the comparison |
|---|---|---|
| `hatch` | **drafted** | The book's method. Asymmetric influence windows, promoted 150°, whole-sign-from-the-Sun house frame, cumulative transits. |
| `modern-western` | **drafted** | The control. Symmetric orbs by aspect, Placidus, full aspect set, modern rulers. Deliberately untuned — differences against this pack *are* the other schools' contributions. |
| `hellenistic` | **drafted** | Structural opposite of modern practice: seven visible planets, Ptolemaic aspects only, orbs by *body* (moiety), whole-sign from the *Ascendant*, sect, dignity, and time-lord techniques that decide which transits even count. |
| `uranian` | **drafted** | Meaning lives in **midpoints**, not signs or houses. Hard aspects only, ~1.5° orbs, 90° dial, solar arc ahead of transits. Needs a dial view in the UI. |
| `cosmodynamics` | **stub — blocked** | Logan Cross's method, as used by astrologerapp.org. See below. |
| `yours` | *later* | Forked from `hatch`, diverges as you train it. |

## Three structural axes the packs disagree on

Worth naming, because these are what the compare view should highlight — not individual
aspect readings, but the shape of the disagreement:

1. **What an orb attaches to.** The aspect (`modern-western`), the body symmetrically
   (`uranian`), the body *asymmetrically* (`hatch`), or the pair by moiety (`hellenistic`).
2. **What houses are counted from.** The Ascendant by quadrant (`modern-western`), the
   Ascendant by whole sign (`hellenistic`), the **Sun sign** by whole sign (`hatch`, for
   transit delineation), or barely at all (`uranian`).
3. **Whether the 150° is an aspect.** `hatch` promotes it to a major with a specific
   signature; `modern-western` treats it as a weak minor; `hellenistic` says it is *aversion*
   — a relationship of non-relation; `uranian` excludes it. Four schools, four incompatible
   answers to one angle. This alone justifies the compare view.

## Cosmodynamics — what's blocking it

I could not reach anything technical. `astrologerapp.org` and `mysticrebels.com` are both
blocked by this sandbox's network egress proxy, and every search result is promotional copy:
"mechanics-first," "removes mythology and symbolic projection," "verifiable," built on free
will and alignment, using natal + relocated + progressed + transits with astrocartography,
electional and synastry. That tells us the system's *posture* and its *chart types*. It tells
us nothing about its zodiac, bodies, aspect set, orb model, or house logic — the five things
a pack actually needs.

**I did not guess them.** A pack of plausible-looking invented values would generate readings
attributed to a method that never said them, which is worse than having no pack.

The path is the same one that worked for the book: get the primary text — *I Fixed Astrology:
A Treatise on Alchemystic Cosmodynamics*, Vols 1–2, ~1,000+ pages — ingest it locally, extract
the doctrine spec, fill the pack. If you can get the ebook editions, that pipeline is already
designed.

Two of its named techniques are real engine work regardless of whether the pack ever gets
filled, and they're now on the roadmap:

- **Astrocartography** — planetary lines over a world map (MC/IC/ASC/DSC lines, paran
  latitudes, local space). New geometry in `ephem/`, plus a map view.
- **Electional** — search *forward* for a datetime satisfying a constraint set. That's an
  inverse solver, not a chart renderer, and it's the most interesting piece of engineering in
  the whole project.
- **Relocation** — recompute angles and houses for a different place. Cheap once the core
  exists, and useful to every pack.

---

## What the engine measured (Phase 2)

The three structural axes below were stated as predictions when this document was first
written. They have now been run. Figures are from one chart; the point is the shape of the
disagreement, not the particular numbers.

### Axis 1 — what an orb attaches to

| Pack | Model | Consequence |
|---|---|---|
| `modern-western` | symmetric: orb belongs to the **aspect** | conjunction 8°, quincunx 3°, regardless of which bodies |
| `hellenistic` | moiety: orb belongs to the **bodies**, halved and summed | Sun–Saturn gets (15+9)/2 = 12°; Mercury–Venus gets 7° |
| `uranian` | symmetric, but ≤1.5° throughout | almost nothing is in orb at any moment |
| `hatch` | **no orb at all** — a lead/lag window keyed to the *moving* body, with a peak that need not sit at exactitude | Mars 6° applying / 1° separating, peak 2° *before* exact; Jupiter 1° / 6°, peak 2° *after* |

The hatch model is the only one of the four under which an aspect can be at its strongest
when it is not exact, and the only one that is not symmetric about exactitude. Everything
else in this table is a parameter change; that is a different shape of claim.

### Axis 2 — what houses are counted from

`hatch` reads transits through whole signs counted **from the Sun sign**. Every other pack
counts from the Ascendant or from a quadrant system. Two charts with the same Ascendant and
different Sun signs get different house delineations under hatch and identical ones
elsewhere.

### Axis 3 — whether 150° is an aspect

This is the one that produces a flat contradiction rather than a difference of degree:

| Pack | 150° |
|---|---|
| `hatch` | inconjunct, weight **0.85** — promoted deliberately; the mainstream's low weight is called an error |
| `modern-western` | quincunx, weight 0.30 |
| `hellenistic` | **aversion** — signs that cannot see each other; a relation of *non-relation* |
| `uranian` | excluded outright; soft and minor aspects held non-diagnostic |

The same 30° angle is read the same four ways. `astro compare` labels these rows
`[contradicted]` rather than folding them into a spread, because no weighting reconciles
"this is a major aspect" with "no relationship is possible here".

### A fourth axis the comparison found on its own

Packs do not all mean the same thing by "the node". `hatch` and `modern-western` read the
**true** node; `hellenistic` and `uranian` are set here to the **mean** node, which is an
editorial choice recorded in both packs rather than a sourced one. The two points differ by
up to about 1.8°, so packs disagreeing here are not reading the same sky, and any row
involving a node carries that caveat.

### What the packs do *not* say

Reported as omissions rather than as silence, because they are not the same thing:

- `hellenistic` holds that only the seven cast rays. The nodes and the lots are read by sign
  and place, so they are not aspected. That is doctrine.
- `hellenistic` has no moiety for an angle, so planet-to-Ascendant contacts are not scored.
  That is a gap, and it is labelled as one rather than filled with an invented orb.
- `hatch` defines its windows for *transiting* bodies. Applying them to a natal pair keys
  them to the faster of the two, which is a substitution; every such contact is flagged.
- `hatch` supplies no numeric orbs anywhere. Every figure in `influence_windows` is seeded
  and is expected to be tuned against logged events, never presented as the book's.
