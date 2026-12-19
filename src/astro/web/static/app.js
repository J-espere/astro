"use strict";

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, kids = []) => {
  const node = document.createElementNS(
    tag === "svg" || SVG_TAGS.has(tag) ? "http://www.w3.org/2000/svg" : "http://www.w3.org/1999/xhtml",
    tag
  );
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined) continue;
    if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else if (k === "class") node.setAttribute("class", v);
    else node.setAttribute(k, v);
  }
  for (const kid of [].concat(kids)) if (kid) node.appendChild(kid);
  return node;
};
const SVG_TAGS = new Set(["g", "circle", "line", "path", "text", "tspan", "rect", "defs"]);

const SIGN_NAMES = ["Aries","Taurus","Gemini","Cancer","Leo","Virgo",
                    "Libra","Scorpio","Sagittarius","Capricorn","Aquarius","Pisces"];

const state = { chart: null, reading: null, schools: [], compareOn: new Set() };

// ---------------------------------------------------------------- helpers

/** A prompt, not a failure. Reusing the error box for "you have not filled this
 *  in yet" told the user they had done something wrong when they had not. */
function showHint(message) {
  const box = $("error");
  box.innerHTML = "";
  if (message) box.appendChild(el("div", { class: "note", text: message }));
}

function showError(message, detail) {
  const box = $("error");
  box.innerHTML = "";
  if (!message) return;
  const node = el("div", { class: "err" });
  node.appendChild(el("b", { text: "Could not do that. " }));
  node.appendChild(document.createTextNode(message));
  if (detail) {
    const more = el("details");
    more.appendChild(el("summary", { text: "technical detail" }));
    more.appendChild(el("pre", { text: detail, class: "mono" }));
    node.appendChild(more);
  }
  box.appendChild(node);
  box.scrollIntoView({ block: "nearest" });
}

async function api(path, params) {
  const url = new URL(path, location.origin);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  const response = await fetch(url);
  const data = await response.json();
  if (!response.ok || data.error) {
    const error = new Error(data.error || `HTTP ${response.status}`);
    error.detail = data.detail;
    throw error;
  }
  return data;
}

function birthParams() {
  return {
    date: $("date").value,
    time: $("time").value,
    tz: $("tz").value.trim(),
    lat: $("lat").value,
    lon: $("lon").value,
    system: $("system").value,
  };
}

function fmtSigned(value, digits = 2) {
  return (value >= 0 ? "+" : "\u2212") + Math.abs(value).toFixed(digits);
}

function titleCase(s) { return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()); }

function aspectColour(klass, name) {
  const k = (klass || name || "").toLowerCase();
  if (k.includes("friction") || k === "square" || k === "opposition") return "var(--friction)";
  if (k.includes("harmon") || k === "trine" || k === "sextile") return "var(--harmonious)";
  if (k.includes("cycle") || k === "conjunction") return "var(--accent)";
  if (k.includes("evaluation")) return "var(--friction)";
  return "var(--neutral)";
}

// ---------------------------------------------------------------- the wheel

function polar(cx, cy, r, degrees) {
  const rad = (degrees * Math.PI) / 180;
  return [cx + r * Math.cos(rad), cy - r * Math.sin(rad)];
}

function arcPath(cx, cy, rOuter, rInner, from, to) {
  const [x1, y1] = polar(cx, cy, rOuter, from);
  const [x2, y2] = polar(cx, cy, rOuter, to);
  const [x3, y3] = polar(cx, cy, rInner, to);
  const [x4, y4] = polar(cx, cy, rInner, from);
  const large = Math.abs(to - from) > 180 ? 1 : 0;
  return `M${x1} ${y1} A${rOuter} ${rOuter} 0 ${large} 0 ${x2} ${y2} `
       + `L${x3} ${y3} A${rInner} ${rInner} 0 ${large} 1 ${x4} ${y4} Z`;
}

/** Spread glyphs that would otherwise sit on top of each other. */
function spread(longitudes, minGap) {
  const order = longitudes.map((lon, i) => ({ i, lon, at: lon })).sort((a, b) => a.lon - b.lon);
  for (let pass = 0; pass < 60; pass++) {
    let moved = false;
    for (let k = 0; k < order.length; k++) {
      const a = order[k], b = order[(k + 1) % order.length];
      let gap = b.at - a.at;
      while (gap < 0) gap += 360;
      if (gap < minGap) {
        const push = (minGap - gap) / 2;
        a.at = (a.at - push + 360) % 360;
        b.at = (b.at + push) % 360;
        moved = true;
      }
    }
    if (!moved) break;
  }
  const out = new Array(longitudes.length);
  for (const item of order) out[item.i] = item.at;
  return out;
}

function drawWheel(chart, reading) {
  const S = 760, c = S / 2;
  const rSignOuter = 360, rSignInner = 318, rTick = 306, rGlyph = 288,
        rDegree = 254, rHouseOuter = 236, rHouseNum = 222, rAspect = 206;
  const asc = chart.frame.angles.asc;
  const screen = (lon) => 180 + (lon - asc);

  const svg = el("svg", { class: "wheel", viewBox: `-14 -14 ${S + 28} ${S + 28}` });

  // sign band, coloured by element
  for (let s = 0; s < 12; s++) {
    const from = screen(s * 30), to = screen(s * 30 + 30);
    svg.appendChild(el("path", {
      d: arcPath(c, c, rSignOuter, rSignInner, from, to),
      fill: `var(--${chart.elements[s]})`, "fill-opacity": 0.30, stroke: "var(--line)",
    }));
    const [gx, gy] = polar(c, c, (rSignOuter + rSignInner) / 2, from + 15);
    svg.appendChild(el("text", {
      x: gx, y: gy + 7, "text-anchor": "middle", "font-size": 21,
      fill: `var(--${chart.elements[s]})`, text: chart.sign_glyphs[s],
    }));
  }

  // degree ticks
  for (let d = 0; d < 360; d++) {
    const long = d % 10 === 0, half = d % 5 === 0;
    const [x1, y1] = polar(c, c, rSignInner, screen(d));
    const [x2, y2] = polar(c, c, rSignInner - (long ? 13 : half ? 8 : 4), screen(d));
    svg.appendChild(el("line", {
      x1, y1, x2, y2, stroke: "var(--line)", "stroke-width": long ? 1.1 : 0.6,
    }));
  }

  svg.appendChild(el("circle", { cx: c, cy: c, r: rHouseOuter, fill: "none", stroke: "var(--line)" }));
  svg.appendChild(el("circle", { cx: c, cy: c, r: rAspect, fill: "none", stroke: "var(--line)" }));

  // house cusps
  chart.frame.cusps.forEach((cusp, index) => {
    const angled = index % 3 === 0;   // 1, 4, 7, 10 are the angles
    const [x1, y1] = polar(c, c, rAspect, screen(cusp));
    const [x2, y2] = polar(c, c, rTick, screen(cusp));
    svg.appendChild(el("line", {
      x1, y1, x2, y2, stroke: angled ? "var(--accent)" : "var(--line)",
      "stroke-width": angled ? 1.8 : 0.9,
    }));
    const next = chart.frame.cusps[(index + 1) % 12];
    let mid = screen(cusp) + ((((next - cusp) % 360) + 360) % 360) / 2;
    const [nx, ny] = polar(c, c, rHouseNum, mid);
    svg.appendChild(el("text", {
      x: nx, y: ny + 4, "text-anchor": "middle", "font-size": 12,
      fill: "var(--ink-faint)", text: String(index + 1),
    }));
  });

  // angle labels
  for (const [label, lon] of Object.entries(chart.frame.angles)) {
    const [x, y] = polar(c, c, rSignOuter + 14, screen(lon));
    svg.appendChild(el("text", {
      x, y: y + 4, "text-anchor": "middle", "font-size": 11, "font-weight": 600,
      fill: "var(--accent)", text: label.toUpperCase().replace("ASC", "AC").replace("DSC", "DC"),
    }));
  }

  // bodies
  const placed = spread(chart.bodies.map((b) => screen(b.longitude)), 9);
  const coords = {};
  chart.bodies.forEach((body, i) => {
    const at = placed[i], trueAt = screen(body.longitude);
    const [gx, gy] = polar(c, c, rGlyph, at);
    const [dx, dy] = polar(c, c, rDegree, at);
    const [lx, ly] = polar(c, c, rHouseOuter, trueAt);
    const [mx, my] = polar(c, c, rGlyph - 20, at);
    coords[body.name] = polar(c, c, rAspect, trueAt);
    svg.appendChild(el("line", { x1: lx, y1: ly, x2: mx, y2: my, stroke: "var(--ink-faint)", "stroke-width": 0.6 }));
    const g = el("g");
    g.appendChild(el("text", {
      x: gx, y: gy + 7, "text-anchor": "middle", "font-size": 23,
      fill: body.retrograde ? "var(--warn)" : "var(--ink)", text: body.glyph,
    }));
    g.appendChild(el("text", {
      x: dx, y: dy + 4, "text-anchor": "middle", "font-size": 10,
      fill: "var(--ink-faint)", text: body.degree.replace(/'.*$/, "'"),
    }));
    g.appendChild(el("title", {
      text: `${titleCase(body.name)} ${body.degree} ${titleCase(body.sign)}`
          + `${body.retrograde ? " retrograde" : ""} \u2014 house ${body.house}, solar house ${body.solar_house}`,
    }));
    svg.appendChild(g);
  });
  for (const [label, lon] of Object.entries(chart.frame.angles)) {
    coords[label] = polar(c, c, rAspect, screen(lon));
  }

  // aspect lines
  if (reading) {
    for (const hit of reading.contacts) {
      if (hit.redundant_with || hit.kind !== "aspect" || hit.strength <= 0) continue;
      const a = coords[hit.a], b = coords[hit.b];
      if (!a || !b) continue;
      const line = el("line", {
        x1: a[0], y1: a[1], x2: b[0], y2: b[1],
        stroke: aspectColour(hit.class, hit.aspect),
        "stroke-width": 0.5 + 2.2 * hit.strength,
        "stroke-opacity": 0.25 + 0.6 * hit.strength,
        "stroke-dasharray": hit.weight < 0.5 ? "3 3" : null,
      });
      line.appendChild(el("title", {
        text: `${titleCase(hit.a)} ${hit.aspect} ${titleCase(hit.b)} `
            + `${fmtSigned(hit.offset)}\u00b0 ${hit.phase}, strength ${hit.strength.toFixed(3)}`,
      }));
      svg.appendChild(line);
    }
  }

  $("wheel").innerHTML = "";
  $("wheel").appendChild(svg);
}

// ---------------------------------------------------------------- tables

function renderBodies(chart) {
  const table = $("bodies");
  table.innerHTML = "";
  table.appendChild(el("tr", {}, [
    el("th", { text: "" }), el("th", { text: "body" }), el("th", { text: "position" }),
    el("th", { class: "num", text: "house" }), el("th", { class: "num", text: "solar" }),
    el("th", { class: "num", text: "speed °/day" }),
  ]));
  for (const body of chart.bodies) {
    table.appendChild(el("tr", { class: body.retrograde ? "retro" : null }, [
      el("td", { class: "glyph", text: body.glyph }),
      el("td", { text: titleCase(body.name) }),
      el("td", { class: "deg mono", text: `${body.degree} ${titleCase(body.sign)}` }),
      el("td", { class: "num", text: body.house }),
      el("td", { class: "num", text: body.solar_house }),
      el("td", { class: "num", text: fmtSigned(body.speed, 4) }),
    ]));
  }
}

function renderCusps(chart) {
  const table = $("cusps");
  table.innerHTML = "";
  const frame = chart.frame;
  table.appendChild(el("tr", {}, [
    el("th", { text: "" }), el("th", { text: "position" }), el("th", { class: "num", text: "span" }),
  ]));
  for (const [label, lon] of Object.entries(frame.angles)) {
    table.appendChild(el("tr", {}, [
      el("td", { text: label.toUpperCase() }),
      el("td", { class: "mono", text: degreeIn(lon) }),
      el("td", { class: "num", text: "" }),
    ]));
  }
  frame.cusps.forEach((cusp, i) => {
    table.appendChild(el("tr", {}, [
      el("td", { class: "muted", text: `cusp ${i + 1}` }),
      el("td", { class: "mono", text: degreeIn(cusp) }),
      el("td", { class: "num", text: frame.spans[i].toFixed(2) + "\u00b0" }),
    ]));
  });
}

function degreeIn(longitude) {
  const within = longitude % 30;
  const d = Math.floor(within);
  const m = (within - d) * 60;
  return `${String(d).padStart(2, " ")}\u00b0${m.toFixed(2).padStart(5, "0")}' ${SIGN_NAMES[Math.floor(longitude / 30) % 12]}`;
}

function renderAspectTable(table, reading) {
  table.innerHTML = "";
  table.appendChild(el("tr", {}, [
    el("th", { text: "" }), el("th", { text: "contact" }), el("th", { text: "aspect" }),
    el("th", { class: "num", text: "from exact" }), el("th", { text: "phase" }),
    el("th", { class: "num", text: "strength" }), el("th", { text: "" }),
  ]));
  for (const hit of reading.contacts) {
    const row = el("tr", { class: hit.redundant_with ? "mirror" : null });
    row.appendChild(el("td", { class: "glyph", text: `${hit.a_glyph}\u2009${hit.b_glyph}` }));
    row.appendChild(el("td", { text: `${titleCase(hit.a)} \u2013 ${titleCase(hit.b)}` }));
    const name = el("td");
    name.appendChild(el("span", {
      text: hit.aspect, style: `color:${aspectColour(hit.class, hit.aspect)}`,
    }));
    if (hit.kind === "aversion") name.appendChild(el("span", { class: "tag aversion", text: "aversion" }));
    row.appendChild(name);
    row.appendChild(el("td", { class: "num", text: hit.kind === "aversion" ? "\u2014" : fmtSigned(hit.offset) + "\u00b0" }));
    row.appendChild(el("td", { class: "muted", text: hit.phase }));
    const strength = el("td", { class: "num" });
    strength.appendChild(document.createTextNode(hit.strength.toFixed(3)));
    const bar = el("div", { class: "bar" });
    bar.appendChild(el("i", { style: `width:${Math.round(hit.strength * 100)}%` }));
    strength.appendChild(bar);
    row.appendChild(strength);
    const why = el("td", { class: "muted", style: "font-size:11.5px" });
    const bits = [];
    if (hit.redundant_with) bits.push("mirror of " + hit.redundant_with);
    if (hit.surfaced_because) bits.push(hit.surfaced_because);
    if (hit.window.substituted) bits.push("window substituted");
    if (hit.window.seeded) bits.push("window seeded");
    why.textContent = bits.join("; ");
    why.setAttribute("title", hit.window.basis);
    row.appendChild(why);
    table.appendChild(row);
  }
}

function renderReadingNotes(container, reading) {
  container.innerHTML = "";
  const counts = el("div", { class: "muted", style: "font-size:12px;margin-bottom:8px" });
  counts.textContent =
    `${reading.distinct_count} distinct contacts, ${reading.mirror_count} axis mirrors, `
    + `${reading.omissions.length} pairs not assessed. `
    + `Orbs: ${reading.window_model}. Nodes: ${reading.node_type}.`;
  container.appendChild(counts);

  const substituted = reading.contacts.filter((h) => h.window.substituted && !h.redundant_with).length;
  if (substituted) {
    container.appendChild(el("div", {
      class: "note substituted",
      html: `<b>substituted \u2014 influence windows:</b> ${substituted} contacts used a window `
          + `this pack does not define for this case. Hover the right-hand column for the basis `
          + `of each. The pack writes its windows for <i>transiting</i> bodies; a natal pair has `
          + `no transiting body, so the faster of the two was used.`,
    }));
  }
  if (reading.not_computed && reading.not_computed.length) {
    container.appendChild(el("div", {
      class: "note unknown",
      html: `<b>not computed \u2014 ${reading.not_computed.join(", ")}:</b> this pack reads these `
          + `points and the ephemeris layer does not compute them yet, so they are missing here `
          + `rather than absent from the doctrine.`,
    }));
  }
  for (const d of reading.disclosures) {
    const node = el("div", { class: `note ${d.kind}` });
    node.appendChild(el("b", { text: `${d.kind} \u2014 ${d.where}: ` }));
    node.appendChild(document.createTextNode(d.detail));
    container.appendChild(node);
  }
  const byKind = {};
  for (const o of reading.omissions) (byKind[o.reason] ||= []).push(`${o.a}\u2013${o.b}`);
  for (const [reason, pairs] of Object.entries(byKind)) {
    const kind = reading.omissions.find((o) => o.reason === reason).kind;
    const node = el("details");
    node.appendChild(el("summary", { html: `<span class="tag ${kind}">${kind}</span> ${pairs.length} pairs not assessed \u2014 ${reason.slice(0, 110)}\u2026` }));
    node.appendChild(el("div", { class: "note", text: reason }));
    node.appendChild(el("div", { class: "muted mono", style: "font-size:11px", text: pairs.join(", ") }));
    container.appendChild(node);
  }
}

// ---------------------------------------------------------------- actions

async function cast() {
  showError(null);
  const params = birthParams();
  try {
    state.chart = await api("/api/chart", params);
  } catch (exc) {
    if (/undefined|no house system was substituted/i.test(exc.message)) {
      showError(exc.message
        + "\n\nNothing was substituted on your behalf. Pick a different house system above, "
        + "or press Cast again to accept Porphyry for this chart only.", exc.detail);
      // Next press opts in explicitly.
      $("cast").dataset.fallback = "1";
      return;
    }
    showError(exc.message, exc.detail);
    return;
  }
  renderBodies(state.chart);
  renderCusps(state.chart);
  $("provenance").innerHTML = state.chart.ephemeris
    .map((f) => `${f.slot.padEnd(10)} ${f.file} &nbsp; DE${f.jpl_denum} &nbsp; ${f.size_bytes.toLocaleString()} B &nbsp; sha256 ${f.sha256}`)
    .join("<br>");
  if (state.chart.frame.substituted) {
    showError(`House system substituted: ${state.chart.frame.undefined_reason} `
            + `Showing ${state.chart.frame.system} where you asked for ${state.chart.frame.requested_system}.`);
  }
  await loadReading();
}

async function loadReading() {
  if (!state.chart) return;
  const school = $("school").value;
  if (!school) return;
  try {
    state.reading = await api("/api/aspects", { ...birthParams(), school, fallback: "1" });
  } catch (exc) {
    showError(exc.message, exc.detail);
    return;
  }
  renderAspectTable($("aspects"), state.reading);
  renderReadingNotes($("reading-notes"), state.reading);
  drawWheel(state.chart, state.reading);
}

async function runTransits() {
  showError(null);
  try {
    const data = await api("/api/transits", {
      ...birthParams(), fallback: "1",
      school: $("tschool").value,
      tdate: $("tdate").value, ttime: $("ttime").value, ttz: $("ttz").value.trim(),
    });
    const table = $("moving");
    table.innerHTML = "";
    table.appendChild(el("tr", {}, [el("th", { text: "" }), el("th", { text: "body" }), el("th", { text: "position" })]));
    for (const body of data.moving) {
      table.appendChild(el("tr", { class: body.retrograde ? "retro" : null }, [
        el("td", { class: "glyph", text: body.glyph }),
        el("td", { text: titleCase(body.name) }),
        el("td", { class: "deg mono", text: `${body.degree} ${titleCase(body.sign)}` }),
      ]));
    }
    renderAspectTable($("transit-aspects"), data);
    renderReadingNotes($("transit-notes"), { ...data, window_model: "", node_type: "" });
  } catch (exc) {
    showError(exc.message, exc.detail);
  }
}

async function runCompare() {
  showError(null);
  const chosen = [...state.compareOn];
  if (chosen.length < 2) { showError("Pick at least two packs to compare."); return; }
  let data;
  try {
    data = await api("/api/compare", { ...birthParams(), fallback: "1", schools: chosen.join(",") });
  } catch (exc) { showError(exc.message, exc.detail); return; }

  const doctrine = $("doctrine");
  doctrine.innerHTML = "";
  for (const axis of data.doctrine) {
    const row = el("div", { class: "axis" });
    row.appendChild(el("div", { text: axis.axis }));
    const answers = el("div");
    for (const [pid, answer] of Object.entries(axis.answers).sort()) {
      const line = el("div", { class: "ans" });
      line.appendChild(el("b", { text: pid + ": " }));
      line.appendChild(document.createTextNode(answer));
      answers.appendChild(line);
    }
    if (axis.note) answers.appendChild(el("div", { class: "note", text: axis.note }));
    row.appendChild(answers);
    doctrine.appendChild(row);
  }

  $("verdict-summary").textContent = data.summary;
  const table = $("verdicts");
  table.innerHTML = "";
  table.appendChild(el("tr", {}, [
    el("th", { text: "" }), el("th", { text: "configuration" }), el("th", { class: "num", text: "angle" }),
    el("th", { text: "what each pack says" }), el("th", { text: "who did not weigh in" }),
  ]));
  for (const v of data.verdicts) {
    const row = el("tr");
    row.appendChild(el("td", { class: "glyph", text: `${v.a_glyph}\u2009${v.b_glyph}` }));
    const what = el("td");
    what.appendChild(el("span", { class: `tag ${v.kind}`, text: v.kind }));
    what.appendChild(document.createTextNode(`${titleCase(v.a)} \u2013 ${titleCase(v.b)}`));
    if (v.caveat) what.appendChild(el("div", { class: "note", text: v.caveat }));
    row.appendChild(what);
    row.appendChild(el("td", { class: "num", text: v.geometry + "\u00b0" }));
    const said = el("td");
    const list = el("div", { class: "strengths" });
    for (const [pid, hit] of Object.entries(v.found_by).sort()) {
      const line = el("span");
      line.appendChild(el("em", { text: pid }));
      line.appendChild(document.createTextNode(
        hit.kind === "aversion" ? "aversion (no relation possible)"
                                : `${hit.aspect} ${hit.strength.toFixed(3)}`));
      list.appendChild(line);
    }
    said.appendChild(list);
    if (v.spread > 0.001) said.appendChild(el("div", { class: "muted", style: "font-size:11px", text: `spread ${v.spread.toFixed(3)}` }));
    row.appendChild(said);
    const absent = el("td", { class: "muted", style: "font-size:11.5px" });
    const bits = [];
    if (v.silent.length) bits.push("looked, found nothing: " + v.silent.join(", "));
    if (Object.keys(v.omitted).length) bits.push("declined to look: " + Object.keys(v.omitted).join(", "));
    if (v.not_carried.length) bits.push("does not read these bodies: " + v.not_carried.join(", "));
    absent.textContent = bits.join(" \u00b7 ");
    row.appendChild(absent);
    table.appendChild(row);
  }

  const perPack = $("per-pack");
  perPack.innerHTML = "";
  for (const p of data.packs) {
    const block = el("div", { style: "margin-bottom:18px" });
    block.appendChild(el("h3", {
      style: "margin:0 0 4px;font-size:14px",
      text: `${p.pack_name} [${p.pack_id}]`,
    }));
    block.appendChild(el("div", {
      class: "muted", style: "font-size:12px;margin-bottom:6px",
      text: `${p.window_model} orbs \u00b7 ${p.distinct_count} distinct \u00b7 `
          + `${p.mirror_count} mirrors \u00b7 ${p.omission_count} not assessed`,
    }));
    for (const d of p.disclosures) {
      const node = el("div", { class: `note ${d.kind}` });
      node.appendChild(el("b", { text: `${d.kind} \u2014 ${d.where}: ` }));
      node.appendChild(document.createTextNode(d.detail));
      block.appendChild(node);
    }
    const top = el("table");
    renderAspectTable(top, { contacts: p.top });
    block.appendChild(top);
    perPack.appendChild(block);
  }
}

function renderSchools() {
  const box = $("school-cards");
  box.innerHTML = "";
  for (const s of state.schools) {
    const card = el("div", { class: "card" });
    card.appendChild(el("h2", { text: `${s.name} [${s.id}] \u00b7 v${s.version}` }));
    card.appendChild(el("div", { class: "muted", style: "margin-bottom:8px", text: s.source }));
    if (!s.usable) {
      card.appendChild(el("div", {
        class: "note unusable",
        html: `<b>not usable:</b> this pack is a declared stub`
            + (s.blocked_on ? `, blocked on ${s.blocked_on}` : "")
            + `. Its doctrine fields were deliberately left unguessed, so it will not produce a reading.`,
      }));
    } else {
      card.appendChild(el("div", {
        class: "muted mono", style: "font-size:12px;margin-bottom:8px",
        text: `orbs: ${s.window_model} \u00b7 transit houses: ${s.delineation_frame} \u00b7 nodes: ${s.node_type}`,
      }));
      const table = el("table");
      table.appendChild(el("tr", {}, [
        el("th", { class: "num", text: "angle" }), el("th", { text: "name" }),
        el("th", { class: "num", text: "weight" }), el("th", { text: "class" }), el("th", { text: "note" }),
      ]));
      for (const a of s.aspects) {
        table.appendChild(el("tr", {}, [
          el("td", { class: "num", text: a.angle + "\u00b0" }),
          el("td", { text: a.name, style: `color:${aspectColour(a.class, a.name)}` }),
          el("td", { class: "num", text: a.weight }),
          el("td", { class: "muted", text: a.class || "" }),
          el("td", { class: "muted", style: "font-size:11.5px", text: a.note || (a.always_surface ? "always surfaced" : "") }),
        ]));
      }
      for (const angle of s.aversions) {
        table.appendChild(el("tr", {}, [
          el("td", { class: "num", text: angle + "\u00b0" }),
          el("td", { html: `<span class="tag aversion">aversion</span>` }),
          el("td", { class: "num", text: "\u2014" }), el("td", { text: "" }),
          el("td", { class: "muted", style: "font-size:11.5px", text: "a relation of non-relation, not an aspect" }),
        ]));
      }
      for (const angle of s.excluded) {
        table.appendChild(el("tr", {}, [
          el("td", { class: "num", text: angle + "\u00b0" }),
          el("td", { class: "muted", text: "excluded" }),
          el("td", { class: "num", text: "\u2014" }), el("td", { text: "" }),
          el("td", { class: "muted", style: "font-size:11.5px", text: "rejected by this pack" }),
        ]));
      }
      card.appendChild(table);
    }
    for (const d of s.disclosures) {
      const node = el("div", { class: `note ${d.kind}` });
      node.appendChild(el("b", { text: `${d.kind} \u2014 ${d.where}: ` }));
      node.appendChild(document.createTextNode(d.detail));
      card.appendChild(node);
    }
    box.appendChild(card);
  }
}

// ---------------------------------------------------------------- boot

function remember() {
  try {
    localStorage.setItem("astro.birth", JSON.stringify(birthParams()));
    $("remember").textContent = "Remembered";
    setTimeout(() => ($("remember").textContent = "Remember"), 1500);
  } catch (exc) { showError("Could not save to this browser: " + exc.message); }
}

function recall() {
  try {
    const saved = JSON.parse(localStorage.getItem("astro.birth") || "null");
    if (!saved) return;
    for (const key of ["date", "time", "tz", "lat", "lon", "system"]) {
      if (saved[key] !== undefined && $(key)) $(key).value = saved[key];
    }
  } catch { /* a browser that refuses storage is not an error worth showing */ }
}

async function boot() {
  // Nothing personal is baked into the page: this repository is public. The
  // form starts empty, and anything typed here is kept only in this browser,
  // and only if Remember is pressed.
  recall();
  $("tdate").value = new Date().toISOString().slice(0, 10);
  if (!$("ttz").value) $("ttz").value = $("tz").value;
  for (const button of document.querySelectorAll("nav.tabs button")) {
    button.addEventListener("click", () => {
      for (const other of document.querySelectorAll("nav.tabs button")) other.classList.toggle("on", other === button);
      for (const view of document.querySelectorAll(".view")) {
        view.classList.toggle("on", view.id === "view-" + button.dataset.view);
      }
    });
  }
  $("cast").addEventListener("click", cast);
  $("remember").addEventListener("click", remember);
  $("school").addEventListener("change", loadReading);
  $("run-transits").addEventListener("click", runTransits);
  $("run-compare").addEventListener("click", runCompare);

  try {
    const data = await api("/api/schools", {});
    state.schools = data.schools;
  } catch (exc) { showError(exc.message, exc.detail); return; }

  const usable = state.schools.filter((s) => s.usable);
  for (const select of [$("school"), $("tschool")]) {
    select.innerHTML = "";
    for (const s of usable) select.appendChild(el("option", { value: s.id, text: s.name }));
  }
  const picker = $("compare-picker");
  for (const s of usable) {
    state.compareOn.add(s.id);
    const button = el("button", { class: "ghost on", text: s.name });
    button.addEventListener("click", () => {
      if (state.compareOn.has(s.id)) state.compareOn.delete(s.id); else state.compareOn.add(s.id);
      button.classList.toggle("on", state.compareOn.has(s.id));
    });
    picker.appendChild(button);
  }
  for (const s of state.schools) {
    if (s.usable) continue;
    const button = el("button", { class: "ghost", text: s.name + " (stub)", disabled: "disabled" });
    picker.appendChild(button);
  }
  renderSchools();
  if ($("date").value && $("time").value && $("tz").value && $("lat").value && $("lon").value) {
    await cast();
  } else {
    showHint("Enter a date, time, time zone and coordinates, then press Cast. "
           + "Press Remember to keep them in this browser; they are never written "
           + "into the repository, which is public.");
  }
}

boot();
