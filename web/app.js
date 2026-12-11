// ADNSong — interfaz. Sin dependencias ni build.
// Todo texto que viene de la API se inserta con textContent (nunca innerHTML).

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";
const KINDS = { original: "Original", version: "Versión", popurri: "Popurrí", mashup: "Mashup", desconocido: "Sin identificar" };
const RELATIONS = { original: "Obra original", version: "Versión", sample_o_interpolacion: "Sample o interpolación", coincidencia_dudosa: "Coincidencia dudosa" };

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const thumb = (id) => `https://i.ytimg.com/vi/${id}/mqdefault.jpg`;
const watch = (id, t = 0) => `https://www.youtube.com/watch?v=${id}&t=${Math.floor(t)}s`;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
// Cuatro colores, como las cuatro bases del ADN (A, C, G, T), para las cuatro primeras obras
// por orden de aparición; a partir de la quinta, gris.
const color = (i) => (i >= 0 && i < 4 ? `var(--s${i + 1})` : "var(--other)");
const plain = (text) => (text || "").normalize("NFKD").replace(/[^\w\s]/g, "").toLowerCase();

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "style") Object.assign(node.style, value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}

function svg(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

// ── Tooltip único ────────────────────────────────────────────────────────────
const tooltip = $("tooltip");
function showTip(event, title, detail) {
  tooltip.replaceChildren(el("b", { text: title }), detail ? el("span", { text: detail }) : null);
  tooltip.hidden = false;
  const { innerWidth: w, innerHeight: h } = window;
  const box = tooltip.getBoundingClientRect();
  tooltip.style.left = `${clamp(event.clientX + 14, 8, w - box.width - 8)}px`;
  tooltip.style.top = `${event.clientY + 18 + box.height > h ? event.clientY - box.height - 12 : event.clientY + 18}px`;
}
const hideTip = () => { tooltip.hidden = true; };
function withTip(node, title, detail) {
  node.addEventListener("pointermove", (e) => showTip(e, title, detail));
  node.addEventListener("pointerleave", hideTip);
}

// ── Lectura del streaming (un JSON por línea) ────────────────────────────────
async function stream(url, onEvent) {
  const response = await fetch(url);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || "El servidor no ha podido atender la petición.");
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) if (line.trim()) onEvent(JSON.parse(line));
  }
}

function setStatus(id, text, isError = false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", isError);
}

// ── Doble hélice ─────────────────────────────────────────────────────────────
class Helix {
  constructor(container) {
    this.container = container;
    this.phase = 0;
    this.speed = 1;
    this.rungs = [];
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let last = performance.now();
    const tick = (now) => {
      const dt = now - last;
      last = now;
      if (!still && this.rungs.length && this.container.offsetParent !== null) {
        this.phase += dt * 0.0007 * this.speed;
        this.draw();
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /** Hélice gris del tamaño de la canción, a la espera de datos. */
  reset(duration, videoId) {
    const W = 1000, H = 180, pad = 16;
    this.cy = H / 2;
    this.amp = 62;
    this.duration = duration;
    const n = clamp(Math.round(duration / 2.5), 40, 140);
    this.turns = clamp(duration / 45, 2.5, 7);
    const step = (W - 2 * pad) / (n - 1);
    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Línea de tiempo de la canción en forma de doble hélice" });
    this.rungs = Array.from({ length: n }, (_, i) => {
      const x = pad + i * step;
      const t = ((i + 0.5) / n) * duration;
      const line = (extra) => svg("line", { x1: x, x2: x, "stroke-width": 3, "stroke-linecap": "round", stroke: "var(--none)", ...extra });
      const rung = { x, t, a: (i / (n - 1)) * this.turns * 2 * Math.PI, top: line(), bottom: line(),
        b1: svg("circle", { cx: x, fill: "var(--strand)" }), b2: svg("circle", { cx: x, fill: "var(--strand)" }),
        hit: svg("rect", { x: x - step / 2, y: 0, width: step, height: H, fill: "transparent", class: "hit" }),
        title: clock(t), detail: "Analizando…" };
      rung.top.style.opacity = rung.bottom.style.opacity = 0.45;
      rung.hit.addEventListener("pointermove", (e) => showTip(e, rung.title, rung.detail));
      rung.hit.addEventListener("pointerleave", hideTip);
      rung.hit.addEventListener("click", () => window.open(watch(videoId, rung.t), "_blank", "noopener"));
      return rung;
    });
    for (const key of ["top", "bottom", "b1", "b2", "hit"]) root.append(...this.rungs.map((r) => r[key]));
    this.container.replaceChildren(root);
    this.speed = 3; // gira más rápido mientras se analiza
    this.draw();
  }

  /** Tramo ya analizado por BMAT (aún sin colores). */
  markScanned(from, to) {
    for (const r of this.rungs) if (r.t >= from && r.t < to) r.top.style.opacity = r.bottom.style.opacity = 0.9;
  }

  /** Colorea cada peldaño con la obra (o las dos obras) que suena en ese instante. */
  paint(dna) {
    const index = new Map(dna.works.map((w, i) => [w.id, i]));
    for (const r of this.rungs) {
      const playing = dna.segments.filter((s) => s.start <= r.t && r.t < s.end).sort((a, b) => index.get(a.work) - index.get(b.work));
      const [first, second = first] = playing;
      r.top.setAttribute("stroke", first ? color(index.get(first.work)) : "var(--none)");
      r.bottom.setAttribute("stroke", second ? color(index.get(second.work)) : "var(--none)");
      r.top.style.opacity = first ? (first.weak ? 0.45 : 1) : 0.9;
      r.bottom.style.opacity = second ? (second.weak ? 0.45 : 1) : 0.9;
      r.title = clock(r.t);
      r.detail = playing.length
        ? playing.map((s) => { const w = dna.works[index.get(s.work)]; return `${w.title} — ${w.artist}${s.weak ? " (débil)" : ""}`; }).join(" + ")
        : "Sin identificar";
    }
    this.speed = 1;
    this.draw();
  }

  draw() {
    for (const r of this.rungs) {
      const sin = Math.sin(r.a + this.phase), cos = Math.cos(r.a + this.phase);
      const y1 = this.cy + this.amp * sin, y2 = this.cy - this.amp * sin;
      r.top.setAttribute("y1", y1); r.top.setAttribute("y2", this.cy);
      r.bottom.setAttribute("y1", this.cy); r.bottom.setAttribute("y2", y2);
      r.b1.setAttribute("cy", y1); r.b1.setAttribute("r", 3.3 + 1.7 * cos); r.b1.style.opacity = 0.6 + 0.4 * cos;
      r.b2.setAttribute("cy", y2); r.b2.setAttribute("r", 3.3 - 1.7 * cos); r.b2.style.opacity = 0.6 - 0.4 * cos;
    }
  }
}

// ── Secuenciar ───────────────────────────────────────────────────────────────
const helix = new Helix($("seq-helix"));
let seqRun = 0;

function renderLanes(dna) {
  const total = dna.video.duration;
  const rows = dna.works.flatMap((work, i) => {
    const track = el("div", { class: "track" });
    for (const s of dna.segments.filter((seg) => seg.work === work.id)) {
      const a = el("a", { href: watch(dna.video.id, s.start), target: "_blank", rel: "noopener", class: s.weak ? "weak" : "",
        "aria-label": `${work.title}, de ${clock(s.start)} a ${clock(s.end)}`,
        style: { left: `${(100 * s.start) / total}%`, width: `${(100 * (s.end - s.start)) / total}%`, background: color(i) } });
      withTip(a, `${clock(s.start)}–${clock(s.end)}`, `${work.title} — ${work.artist} · confianza ${Math.round(s.confidence)}${s.weak ? " (débil)" : ""}`);
      track.append(a);
    }
    const name = el("span", { class: "name", text: work.title });
    withTip(name, work.title, work.artist);
    return [name, track];
  });
  $("seq-lanes").replaceChildren(...rows);
  $("seq-lanes-box").hidden = dna.works.length < 2; // con una sola obra, la hélice ya lo dice todo
}

/** Lo que es la canción, en una frase y sin jerga. */
function summarize(dna) {
  const main = dna.works.find((w) => w.id === dna.main_work);
  const n = dna.works.length;
  if (!main) return "BMAT no ha reconocido ninguna obra en este vídeo.";
  if (dna.kind === "mashup") return `Es un mashup: ${n} obras, con tramos en los que suenan dos a la vez.`;
  if (dna.kind === "popurri") return `Es un popurrí: ${n} obras distintas, una detrás de otra.`;
  const extra = n > 1 ? ` También aparecen otras ${n - 1} obra(s).` : "";
  if (dna.kind === "version") return `Es una versión de «${main.title}», cuya grabación más conocida es de ${main.artist}.${extra}`;
  return `Es «${main.title}», de ${main.artist}: una obra original.${extra}`;
}

function renderWorks(dna) {
  $("seq-works").replaceChildren(...dna.works.map((w, i) => {
    const facts = [`Suena ${clock(w.seconds)}`];
    if (w.broadcast_plays) facts.push(`${w.broadcast_plays.toLocaleString("es")} emisiones en radio y TV al año`);
    if (w.spotify_popularity != null) facts.push(`popularidad en Spotify ${w.spotify_popularity}/100`);
    const card = el("article", { class: "card", "data-work": w.id },
      el("div", { class: "work-title" }, el("span", { class: "dot", style: { background: color(i) } }),
        el("div", {}, el("strong", { text: w.title }), el("span", { class: "muted", text: ` — ${w.artist}` }))),
      el("p", { class: "muted small", text: facts.join(" · ") }),
      el("p", { class: "label", text: "Autores (sus genes)" }),
      w.writers.length
        ? el("div", { class: "genes" }, ...w.writers.map((name) => el("span", { class: "gene", text: name })))
        : el("p", { class: "muted small", text: "BMAT no tiene autores registrados para esta grabación." }));
    if (w.versions_total) {
      card.append(el("p", { class: "label", text: `Otras grabaciones de la misma obra (${w.versions_total})` }),
        el("ul", { class: "versions" }, ...w.versions.slice(0, 5).map((v) => el("li", { text: `${v.artist} — ${v.title}` }))));
    }
    card.append(similarityPicker(dna, w));
    return card;
  }));
}

function renderDna(dna) {
  const pct = Math.round((100 * dna.identified_seconds) / Math.max(1, dna.video.duration));
  $("seq-thumb").src = thumb(dna.video.id);
  $("seq-kind").textContent = KINDS[dna.kind] || dna.kind;
  $("seq-title").textContent = dna.video.title || dna.video.id;
  $("seq-meta").textContent = [dna.video.channel, `${dna.works.length} obra(s)`, `reconocido el ${pct} % de ${clock(dna.video.duration)}`,
    dna.failed_windows ? `${dna.failed_windows} tramo(s) sin analizar por fallos de BMAT` : null].filter(Boolean).join(" · ");
  $("seq-end").textContent = `fin · ${clock(dna.video.duration)}`;
  $("seq-summary").textContent = summarize(dna);
  $("seq-legend").replaceChildren(
    ...dna.works.map((w, i) => el("span", {}, el("i", { style: { background: color(i) } }), el("span", { text: `${w.title} — ${w.artist}` }))),
    el("span", { class: "muted" }, el("i", { style: { background: "var(--none)" } }), el("span", { text: "sin reconocer" })));
  $("seq-credits").hidden = dna.works.length === 0;
  $("seq-how").hidden = true;
  if (helix.duration !== dna.video.duration || !helix.rungs.length) helix.reset(dna.video.duration, dna.video.id);
  helix.paint(dna);
  renderLanes(dna);
  renderWorks(dna);
  currentDna = dna;
  $("seq-story").hidden = true;
  $("seq-result").hidden = false;
}

function renderStory(story) {
  if (!story) return;
  $("seq-headline").textContent = story.headline;
  $("seq-text").textContent = story.text;
  $("seq-story").hidden = false;
  for (const card of $("seq-works").children) {
    const origin = story.origins[card.dataset.work];
    if (!origin) continue;
    // Marca los autores que, según Claude, vienen de la canción anterior.
    const inherited = origin.inherited_writers.flatMap((n) => plain(n).split(/\s+/).filter((t) => t.length >= 4));
    for (const gene of card.querySelectorAll(".gene")) {
      if (plain(gene.textContent).split(/\s+/).some((t) => inherited.includes(t))) gene.classList.add("inherited");
    }
    const source = origin.source_title ? ` ← ${origin.source_title} (${origin.source_artist})` : "";
    // Antes del selector de parecido musical, que cierra la tarjeta.
    card.insertBefore(el("div", { class: "origin" },
      el("strong", { text: `${RELATIONS[origin.relation] || origin.relation}${source}` }),
      el("span", { text: `${origin.explanation} Deducción de Claude, certeza ${origin.certainty}.` })), card.querySelector(".sim-pick"));
  }
}

async function sequence(url) {
  const run = ++seqRun;
  const button = $("seq-form").querySelector("button");
  $("seq-url").value = url;
  $("seq-result").hidden = true;
  $("sim").hidden = true;
  simRun++;
  button.disabled = true;
  setStatus("seq-status", "Descargando el audio… con BMAT puede tardar desde medio minuto hasta varios minutos.");
  let failed = false, videoId = null, event_title = "";
  try {
    await stream(`/api/analyze?url=${encodeURIComponent(url)}`, (event) => {
      if (run !== seqRun) return;
      if (event.event === "start") { videoId = event.video.id; event_title = event.video.title || ""; }
      if (event.event === "audio") {
        $("seq-thumb").src = thumb(videoId);
        $("seq-kind").textContent = "Analizando";
        $("seq-title").textContent = event_title;
        $("seq-meta").textContent = "";
        $("seq-summary").textContent = "";
        $("seq-end").textContent = `fin · ${clock(event.duration)}`;
        $("seq-legend").replaceChildren();
        $("seq-lanes-box").hidden = true;
        $("seq-credits").hidden = true;
        $("seq-how").hidden = true;
        $("seq-lanes").replaceChildren();
        $("seq-works").replaceChildren();
        $("seq-story").hidden = true;
        helix.reset(event.duration, videoId);
        $("seq-result").hidden = false;
      }
      if (event.event === "window") {
        helix.markScanned(event.start, event.start + 60);
        setStatus("seq-status", `Escuchando la canción… tramo ${event.done} de ${event.total}`);
      }
      if (event.event === "dna") { renderDna(event.dna); setStatus("seq-status", "Claude está leyendo los créditos…"); }
      if (event.event === "story") renderStory(event.story);
      if (event.event === "error") { failed = true; setStatus("seq-status", event.message, true); }
    });
    if (!failed && run === seqRun) setStatus("seq-status", "");
  } catch (error) {
    setStatus("seq-status", error.message, true);
  } finally {
    button.disabled = false;
    loadSamples();
  }
}

async function loadSamples() {
  try {
    const library = await (await fetch("/api/library")).json();
    const songs = library.songs.filter((s) => s.works.length).slice(-8).reverse();
    $("seq-samples").replaceChildren(
      songs.length ? el("span", { class: "muted small", text: "Ya analizadas:" }) : null,
      ...songs.map((song) => {
        const chip = el("button", { type: "button", class: "chip", text: song.title });
        chip.addEventListener("click", () => sequence(song.id));
        return chip;
      }));
  } catch { /* sin biblioteca no hay atajos; el formulario sigue funcionando */ }
}

$("seq-form").addEventListener("submit", (e) => { e.preventDefault(); sequence($("seq-url").value); });

// ── Parecido musical por secciones (Essentia) ────────────────────────────────
const DIMS = { melody: "Melodía", harmony: "Armonía", rhythm: "Ritmo", timbre: "Timbre", genre: "Género" };
const LEVELS = { alta: "similitud alta", media: "similitud media", baja: "similitud baja" };
const NOTES = { C: "Do", "C#": "Do♯", D: "Re", Eb: "Mi♭", E: "Mi", F: "Fa", "F#": "Fa♯", G: "Sol", Ab: "La♭", A: "La", Bb: "Si♭", B: "Si" };
const keyName = (key, scale) => `${NOTES[key] || key} ${scale === "minor" ? "menor" : "mayor"}`;
const score100 = (v) => (v == null ? "—" : String(Math.round(v * 100)));
// Escala secuencial de un solo tono: del fondo (nada en común) al acento (muy parecido).
const shade = (v) => (v == null ? "var(--none)" : `color-mix(in oklab, var(--accent) ${Math.round(12 + 88 * v)}%, var(--surface-2))`);
let currentDna = null, simRun = 0, simResult = null, simDim = "total";

function similarityPicker(dna, work) {
  const pick = (label, cand) => {
    const chip = el("button", { type: "button", class: "chip", text: label });
    chip.addEventListener("click", () => similar(dna.video.id, cand));
    return chip;
  };
  const input = el("input", { type: "text", placeholder: "…o pega el enlace de otra grabación", "aria-label": "Enlace de YouTube del candidato" });
  const form = el("form", { class: "bar mini-bar" }, input, el("button", { class: "primary", text: "Comparar" }));
  form.addEventListener("submit", (e) => { e.preventDefault(); if (input.value.trim()) similar(dna.video.id, { link: input.value.trim(), label: "el enlace pegado" }); });
  return el("div", { class: "sim-pick" },
    el("p", { class: "label", text: "¿Cuánto se parece musicalmente? (Essentia)" }),
    el("div", { class: "chips" },
      pick(`${work.artist} (referencia)`, { title: work.title, artist: work.artist }),
      ...work.versions.slice(0, 4).map((v) => pick(v.artist, { title: v.title, artist: v.artist }))),
    form);
}

async function similar(videoId, cand) {
  const run = ++simRun;
  $("sim").hidden = false;
  $("sim-body").hidden = true;
  $("sim").scrollIntoView({ behavior: "smooth", block: "start" });
  setStatus("sim-status", "Preparando la comparación…");
  const params = new URLSearchParams({ url: videoId });
  if (cand.link) params.set("candidate", cand.link);
  else { params.set("title", cand.title); params.set("artist", cand.artist); }
  let failed = false;
  try {
    await stream(`/api/similarity?${params}`, (event) => {
      if (run !== simRun) return;
      if (event.event === "step") setStatus("sim-status", event.message);
      if (event.event === "similarity") renderSimilarity(event);
      if (event.event === "error") { failed = true; setStatus("sim-status", event.message, true); }
    });
    if (!failed && run === simRun) setStatus("sim-status", "");
  } catch (error) {
    if (run === simRun) setStatus("sim-status", error.message, true);
  }
}

function songFacts(song) {
  return [keyName(song.key, song.scale), `${Math.round(song.bpm)} BPM`, song.genres.slice(0, 2).map((g) => g.style).join(", ")].filter(Boolean).join(" · ");
}

function renderSimilarity({ query, candidate, comparison: c }) {
  simResult = { query, candidate, c };
  const side = (id, title, song, tag) => el("a", { class: "sim-song", href: watch(id), target: "_blank", rel: "noopener" },
    el("img", { src: thumb(id), alt: "", width: 160, height: 90 }),
    el("span", { class: "side", text: tag }), el("strong", { text: title || id }),
    el("span", { class: "muted small", text: songFacts(song) }));
  const shift = c.transposition === 0 ? "En el mismo tono" : `Candidato transportado ${c.transposition > 0 ? "+" : ""}${c.transposition} semitono(s)`;
  $("sim-head").replaceChildren(
    side(query.id, currentDna?.video.title, query, "Esta canción"),
    el("div", { class: "sim-score" },
      el("span", { class: "big", text: score100(c.overall.total) }),
      el("span", { class: "muted small", text: "de 100" }),
      el("strong", { text: LEVELS[c.level] }),
      el("span", { class: "muted small", text: shift })),
    side(candidate.id, candidate.title, candidate, "Candidato"));

  $("sim-dims").replaceChildren(...Object.entries(DIMS).map(([dim, name]) => {
    const v = c.overall[dim];
    const row = el("div", { class: "dim", role: "row" },
      el("span", { role: "rowheader", text: name }),
      el("span", { class: "meter", role: "cell" }, el("i", { style: { width: `${v == null ? 0 : Math.max(2, 100 * v)}%` } })),
      el("b", { role: "cell", text: v == null ? "sin datos" : score100(v) }));
    withTip(row, name, v == null ? "No se pudo medir (p. ej. sin voz principal)." : `${score100(v)} de 100, media de las mejores parejas de secciones`);
    return row;
  }));

  renderPairs(query, candidate, c);
  renderLists(query, candidate, c);
  renderMatrixControls();
  renderMatrix();
  $("sim-body").hidden = false;
}

const sectionName = (s) => `${s.label} · ${clock(s.start)}–${clock(s.end)}`;

function pairDetail(b, candidateSection) {
  const dims = Object.entries(DIMS).map(([d, n]) => `${n} ${b[d] == null ? "—" : score100(b[d])}`).join(" · ");
  return `Se parece más a ${sectionName(candidateSection)} del candidato. ${dims}`;
}

function renderPairs(query, candidate, c) {
  const W = 1000, H = 210, pad = 70, strip = 30, yq = 26, yc = H - strip - 14;
  const xq = (t) => pad + ((W - pad - 8) * t) / query.duration;
  const xc = (t) => pad + ((W - pad - 8) * t) / candidate.duration;
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Emparejamiento de secciones entre las dos canciones" });
  const text = (x, y, value, attrs = {}) => { const t = svg("text", { x, y, ...attrs }); t.textContent = value; return t; };
  root.append(text(0, yq + 20, "Esta", { class: "axis-label" }), text(0, yc + 20, "Candidato", { class: "axis-label" }));

  // Enlaces primero, para que queden por debajo de las secciones.
  for (const b of [...c.best].sort((a, b2) => a.total - b2.total)) {
    const q = query.sections[b.query], k = candidate.sections[b.candidate];
    const x1 = (xq(q.start) + xq(q.end)) / 2, x2 = (xc(k.start) + xc(k.end)) / 2;
    const path = svg("path", { d: `M${x1},${yq + strip} C${x1},${H / 2} ${x2},${H / 2} ${x2},${yc}`, fill: "none",
      stroke: shade(b.total), "stroke-width": 2 + 5 * b.total, "stroke-linecap": "round", class: "link-pair" });
    withTip(path, `${sectionName(q)} → ${score100(b.total)} (${LEVELS[b.level]})`, pairDetail(b, k));
    root.append(path);
  }
  const block = (x0, x1, y, fill, label, title, detail) => {
    const g = svg("g", { class: "sec" });
    g.append(svg("rect", { x: x0 + 1, y, width: Math.max(2, x1 - x0 - 2), height: strip, rx: 4, fill }));
    if (x1 - x0 > 18) g.append(text((x0 + x1) / 2, y + 20, label, { "text-anchor": "middle", class: "sec-label" }));
    withTip(g, title, detail);
    return g;
  };
  query.sections.forEach((s, i) => {
    const b = c.best[i], k = candidate.sections[b.candidate];
    root.append(block(xq(s.start), xq(s.end), yq, shade(b.total), s.label, `${sectionName(s)} · ${score100(b.total)} (${LEVELS[b.level]})`, pairDetail(b, k)));
  });
  const used = new Set(c.best.map((b) => b.candidate));
  candidate.sections.forEach((s, j) => {
    root.append(block(xc(s.start), xc(s.end), yc, used.has(j) ? "var(--surface-2)" : "var(--none)", s.label, sectionName(s),
      `${keyName(s.key, s.scale)} · ${Math.round(s.bpm)} BPM${used.has(j) ? "" : " · ninguna sección de esta canción la elige"}`));
  });
  root.append(text(pad, H - 1, "0:00", { class: "axis-label" }), text(W - 8, H - 1, clock(candidate.duration), { class: "axis-label", "text-anchor": "end" }),
    text(W - 8, 12, clock(query.duration), { class: "axis-label", "text-anchor": "end" }));
  $("sim-pairs").replaceChildren(root);
}

function reason(b, strong) {
  const dims = Object.entries(DIMS).filter(([d]) => b[d] != null).sort((x, y) => (strong ? b[y[0]] - b[x[0]] : b[x[0]] - b[y[0]]));
  const named = dims.slice(0, 2).map(([d, n]) => `${n.toLowerCase()} ${score100(b[d])}`).join(" y ");
  const noVoice = b.melody == null ? " Sin voz principal clara: la melodía no cuenta." : "";
  return `${strong ? "Sobre todo por" : "Falla en"} ${named}.${noVoice}`;
}

function renderLists(query, candidate, c) {
  const item = (b, strong) => {
    const q = query.sections[b.query], k = candidate.sections[b.candidate];
    const li = el("li", {},
      el("a", { href: watch(query.id, q.start), target: "_blank", rel: "noopener", text: sectionName(q) }),
      el("span", { class: "muted", text: ` ↔ ${k.label} ${clock(k.start)} del candidato · ` }),
      el("b", { text: score100(b.total) }),
      el("span", { class: "muted small block", text: reason(b, strong) }));
    li.prepend(el("i", { class: "swatch", style: { background: shade(b.total) } }));
    return li;
  };
  const high = c.best.filter((b) => b.level === "alta").sort((a, b) => b.total - a.total).slice(0, 4);
  const low = c.best.filter((b) => b.level === "baja").sort((a, b) => a.total - b.total).slice(0, 4);
  $("sim-high").replaceChildren(...(high.length ? high.map((b) => item(b, true)) : [el("li", { class: "muted", text: "Ninguna sección llega a similitud alta." })]));
  $("sim-low").replaceChildren(...(low.length ? low.map((b) => item(b, false)) : [el("li", { class: "muted", text: "Ninguna sección se queda en similitud baja." })]));
}

function renderMatrixControls() {
  $("sim-matrix-ctl").replaceChildren(...[["total", "Total"], ...Object.entries(DIMS)].map(([dim, name]) => {
    const chip = el("button", { type: "button", class: `chip${dim === simDim ? " on" : ""}`, text: name, "aria-pressed": String(dim === simDim) });
    chip.addEventListener("click", () => { simDim = dim; renderMatrixControls(); renderMatrix(); });
    return chip;
  }));
}

function renderMatrix() {
  const { query, candidate, c } = simResult;
  const values = simDim === "total" ? c.matrix : c.matrix_by_dimension[simDim];
  const grid = el("div", { class: "grid", role: "table", style: { gridTemplateColumns: `minmax(92px, auto) repeat(${candidate.sections.length}, minmax(22px, 1fr))` } });
  grid.append(el("span", { class: "corner muted small", text: "↓ esta · →" }),
    ...candidate.sections.map((s) => { const h = el("span", { class: "col-head", role: "columnheader", text: s.label }); withTip(h, sectionName(s), keyName(s.key, s.scale)); return h; }));
  query.sections.forEach((s, i) => {
    grid.append(el("span", { class: "row-head", role: "rowheader", text: sectionName(s) }));
    values[i].forEach((v, j) => {
      const cell = el("span", { class: `cell${c.best[i].candidate === j ? " best" : ""}`, role: "cell", style: { background: shade(v) },
        "aria-label": `${sectionName(s)} con ${sectionName(candidate.sections[j])}: ${score100(v)}` });
      withTip(cell, `${sectionName(s)} ↔ ${sectionName(candidate.sections[j])}`,
        `${simDim === "total" ? "Total" : DIMS[simDim]}: ${v == null ? "sin datos (sin voz principal)" : `${score100(v)} de 100`}${c.best[i].candidate === j ? " · su mejor pareja" : ""}`);
      grid.append(cell);
    });
  });
  $("sim-matrix").replaceChildren(grid);
}

// ── Prueba de paternidad ─────────────────────────────────────────────────────
function miniSong(song, side) {
  return [el("span", { class: "side", text: side }), el("br"),
    el("img", { src: thumb(song.id), alt: "", width: 220, height: 124 }),
    el("strong", { text: song.title }),
    el("span", { class: "muted", text: `${KINDS[song.kind] || song.kind} · ${song.writers.length} autor(es)` })];
}

function ring(score) {
  const r = 52, c = 2 * Math.PI * r;
  const root = svg("svg", { viewBox: "0 0 132 132", role: "img", "aria-label": `Parentesco ${Math.round(score * 100)} %` });
  root.append(svg("circle", { cx: 66, cy: 66, r, fill: "none", stroke: "var(--none)", "stroke-width": 10 }),
    svg("circle", { cx: 66, cy: 66, r, fill: "none", stroke: "var(--accent)", "stroke-width": 10, "stroke-linecap": "round",
      "stroke-dasharray": `${c * score} ${c}`, transform: "rotate(-90 66 66)" }));
  const label = svg("text", { x: 66, y: 75, "text-anchor": "middle", "font-size": 28, "font-weight": 700, fill: "var(--ink)" });
  label.textContent = `${Math.round(score * 100)}%`;
  root.append(label);
  return root;
}

function renderComparison(c) {
  $("cmp-song-a").replaceChildren(...miniSong(c.a, "A"));
  $("cmp-song-b").replaceChildren(...miniSong(c.b, "B"));
  $("cmp-ring").replaceChildren(ring(c.score));
  $("cmp-label").textContent = c.label;
  const basis = c.shared_works.length ? "Comparten obra." : "El porcentaje es la parte de autores que comparten sobre el total.";
  $("cmp-explanation").textContent = `${c.explanation} ${basis}`;

  const rows = [...c.shared_writers.map((n) => [n, true, true]), ...c.writers_only_a.map((n) => [n, true, false]),
    ...c.writers_only_b.map((n) => [n, false, true])];
  const band = (on, shared) => el("div", { class: `band${on ? (shared ? " shared" : " on") : ""}` });
  $("cmp-gel").replaceChildren(
    el("div", { class: "head", text: "CARRIL A" }), el("div", { class: "head", text: "AUTOR" }), el("div", { class: "head", text: "CARRIL B" }),
    ...(rows.length
      ? rows.flatMap(([name, inA, inB]) => [band(inA, inA && inB), el("div", { class: `who${inA && inB ? " shared" : ""}`, text: name }), band(inB, inA && inB)])
      : [el("div"), el("div", { class: "who muted", text: "BMAT no tiene autores de ninguna de las dos." }), el("div")]));
  $("cmp-result").hidden = false;
}

async function compare(a, b) {
  const button = $("cmp-form").querySelector("button");
  $("cmp-a").value = a; $("cmp-b").value = b;
  $("cmp-result").hidden = true;
  button.disabled = true;
  setStatus("cmp-status", "Preparando las muestras…");
  let failed = false;
  try {
    await stream(`/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`, (event) => {
      const side = (event.side || "").toUpperCase();
      if (event.event === "start" && !event.cached) setStatus("cmp-status", `Analizando la canción ${side}: descargando el audio…`);
      if (event.event === "window") setStatus("cmp-status", `Escuchando la canción ${side}… tramo ${event.done} de ${event.total}`);
      if (event.event === "comparison") renderComparison(event);
      if (event.event === "error") { failed = true; setStatus("cmp-status", event.message, true); }
    });
    if (!failed) setStatus("cmp-status", "");
  } catch (error) {
    setStatus("cmp-status", error.message, true);
  } finally {
    button.disabled = false;
  }
}

$("cmp-form").addEventListener("submit", (e) => { e.preventDefault(); compare($("cmp-a").value, $("cmp-b").value); });
for (const chip of document.querySelectorAll("[data-a]")) chip.addEventListener("click", () => compare(chip.dataset.a, chip.dataset.b));

// ── Árbol genealógico ────────────────────────────────────────────────────────
function layout(songs, links, W, H) {
  // Simulación de fuerzas mínima: las canciones se repelen y los vínculos tiran de ellas.
  const nodes = songs.map((song, i) => {
    const angle = (2 * Math.PI * i) / songs.length;
    return { song, x: W / 2 + 0.3 * W * Math.cos(angle), y: H / 2 + 0.3 * H * Math.sin(angle) };
  });
  const byId = new Map(nodes.map((n) => [n.song.id, n]));
  const edges = links.map((l) => ({ link: l, a: byId.get(l.a), b: byId.get(l.b) })).filter((e) => e.a && e.b);
  for (let step = 0; step < 400; step++) {
    for (const n of nodes) { n.fx = (W / 2 - n.x) * 0.006; n.fy = (H / 2 - n.y) * 0.014; }
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i], b = nodes[j];
      const dx = a.x - b.x || 0.1, dy = a.y - b.y || 0.1, d2 = Math.max(400, dx * dx + dy * dy), d = Math.sqrt(d2);
      const push = 60000 / d2;
      a.fx += (dx / d) * push; a.fy += (dy / d) * push; b.fx -= (dx / d) * push; b.fy -= (dy / d) * push;
    }
    for (const { a, b } of edges) {
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, pull = (d - 210) * 0.03;
      a.fx += (dx / d) * pull; a.fy += (dy / d) * pull; b.fx -= (dx / d) * pull; b.fy -= (dy / d) * pull;
    }
    for (const n of nodes) { n.x = clamp(n.x + n.fx, 90, W - 90); n.y = clamp(n.y + n.fy, 50, H - 70); }
  }
  return { nodes, edges };
}

async function loadTree() {
  setStatus("tree-status", "Cargando el árbol…");
  let library;
  try {
    library = await (await fetch("/api/library")).json();
  } catch {
    return setStatus("tree-status", "No se ha podido cargar el árbol.", true);
  }
  const songs = library.songs.filter((s) => s.works.length);
  setStatus("tree-status", songs.length
    ? `${songs.length} canciones · ${library.links.length} vínculo(s) entre ellas`
    : "Todavía no hay canciones analizadas. Empieza por la pestaña Analizar canción.");

  const W = 1000, H = clamp(240 + songs.length * 24, 360, 720), R = 30;
  const { nodes, edges } = layout(songs, library.links, W, H);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Grafo de canciones emparentadas" });
  const defs = svg("defs");
  root.append(defs);

  for (const { link, a, b } of edges) {
    const line = svg("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: `link ${link.verdict === "comparten_autores" ? "kin" : "same"}` });
    const why = link.shared_works.length ? link.shared_works.map((w) => w.title).join(", ") : link.shared_writers.join(", ");
    withTip(line, link.label, why);
    line.addEventListener("click", () => { location.hash = "#paternidad"; compare(link.a, link.b); });
    root.append(line);
  }
  nodes.forEach((n, i) => {
    const clip = svg("clipPath", { id: `face-${i}` });
    clip.append(svg("circle", { cx: n.x, cy: n.y, r: R }));
    defs.append(clip);
    const g = svg("g", { class: "node", tabindex: 0, role: "link", "aria-label": n.song.title });
    const label = svg("text", { x: n.x, y: n.y + R + 16, "text-anchor": "middle" });
    label.textContent = n.song.title.length > 26 ? `${n.song.title.slice(0, 25)}…` : n.song.title;
    g.append(svg("image", { href: thumb(n.song.id), x: n.x - R * 1.78, y: n.y - R, width: R * 3.56, height: R * 2,
      "clip-path": `url(#face-${i})`, preserveAspectRatio: "xMidYMid slice" }),
      svg("circle", { cx: n.x, cy: n.y, r: R, class: "rim" }), label);
    withTip(g, n.song.title, `${KINDS[n.song.kind] || n.song.kind} · ${n.song.writers.length} autor(es)`);
    const open = () => { location.hash = "#analizar"; sequence(n.song.id); };
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
    root.append(g);
  });
  $("tree-graph").replaceChildren(root);

  $("tree-writers").replaceChildren(...(library.shared_writers.length
    ? library.shared_writers.slice(0, 30).map((w) => el("span", { class: "chip" }, el("span", { text: `${w.name} ` }), el("b", { text: `×${w.songs.length}` })))
    : [el("span", { class: "muted small", text: "Ningún autor aparece todavía en más de una canción." })]));
}

// ── Pestañas ─────────────────────────────────────────────────────────────────
function route() {
  const tab = ["paternidad", "arbol"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "analizar";
  for (const view of document.querySelectorAll(".view")) view.hidden = view.id !== `view-${tab}`;
  for (const link of document.querySelectorAll(".tabs a")) link.classList.toggle("on", link.dataset.tab === tab);
  hideTip();
  if (tab === "arbol") loadTree();
}
window.addEventListener("hashchange", route);
route();
loadSamples();

// Enlaces directos: /?url=<enlace>  o  /?a=<enlace>&b=<enlace>#paternidad
const query = new URLSearchParams(location.search);
if (query.get("url")) sequence(query.get("url"));
if (query.get("a") && query.get("b")) compare(query.get("a"), query.get("b"));
