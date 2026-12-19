// OL Video Maker: sidan i appfönstret. Läget (filmer, markeringar …) finns i Python-servern;
// sidan frågar efter det med /api/state och skickar knapptryck till /api/<åtgärd>.
"use strict";

const TOKEN = new URLSearchParams(location.search).get("k") || "";
let S = null;            // senaste läget från servern
let current = 0;         // vilken sida som visas
let page = null;         // den visade sidans objekt (build/update)
let lastErrSeq = 0;      // fel från en video visas bara en gång

// ---------------------------------------------------------------------------
// Hjälpfunktioner
// ---------------------------------------------------------------------------

const $ = (id) => document.getElementById(id);

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
}

// 02:15,4 (svenskt decimaltecken), som format_time i core.py
function fmt(t) {
  if (t === null || t === undefined) return "–";
  t = Math.max(0, t);
  let tenths = Math.round(t * 10);
  const h = Math.floor(tenths / 36000); tenths -= h * 36000;
  const m = Math.floor(tenths / 600); tenths -= m * 600;
  const s = (tenths / 10).toFixed(1).padStart(4, "0").replace(".", ",");
  const mm = String(m).padStart(2, "0");
  return h ? `${h}:${mm}:${s}` : `${mm}:${s}`;
}

function fmtLong(sec) {
  let s = Math.round(sec);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  s = s % 60;
  if (h) return `${h} tim ${m} min`;
  if (m) return `${m} min ${s} s`;
  return `${s} s`;
}

// Klockslag om sec sekunder, t.ex. "15:42".
function clockIn(sec) {
  const d = new Date(Date.now() + sec * 1000);
  return `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function leftText(sec) {
  if (sec < 60) return "under 1 minut kvar";
  const m = Math.round(sec / 60);
  return m < 60 ? `om ca ${m} min` : `om ca ${Math.floor(m / 60)} tim ${m % 60} min`;
}

function fmtEstimate(sec) {
  if (sec === null || sec === undefined) return "beräknar tid…";
  if (sec < 60) return "under 1 minut";
  const m = Math.round(sec / 60);
  return m < 60 ? `ca ${m} min` : `ca ${Math.floor(m / 60)} tim ${m % 60} min`;
}

// Pulszonerna: samma färger, namn och skyltar som i videon (pulse_video.py). 0 = under zon 1.
const ZONE_RGB = [[110, 110, 110], [160, 166, 174], [59, 143, 224], [63, 191, 95], [240, 150, 46], [232, 67, 79]];
const ZONE_COLORS = ZONE_RGB.map((c) => `rgb(${c.join(",")})`);
const ZONE_NAMES = ["under zon 1", "Uppvärmning", "Lätt", "Aerob", "Tröskel", "Maximal"];
const ZONE_CHIPS = ["VILA", "ZON 1", "ZON 2", "ZON 3", "ZON 4", "ZON 5"];
const MONTHS = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
function clock(t, seconds = true) {
  const d = new Date(t * 1000), p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}` + (seconds ? `:${p(d.getSeconds())}` : "");
}
function day(t) { const d = new Date(t * 1000); return `${d.getDate()} ${MONTHS[d.getMonth()]}`; }

// Siffermärket vid en knapp eller ett kort blir en grön bock när den delen är klar.
function num(n) { return h("span", {class: "num"}, n); }
function setDone(el, done) { if (el) el.classList.toggle("ok", !!done); }

function setRange(input, v) {
  input.value = v;
  paintRange(input);
}
function paintRange(input) {
  const min = +input.min, max = +input.max;
  const p = max > min ? ((+input.value - min) / (max - min)) * 100 : 0;
  input.style.setProperty("--p", p + "%");
}

// ---------------------------------------------------------------------------
// Prata med servern
// ---------------------------------------------------------------------------

const VIS_NAMES = {pulse: "♥ Puls", placing: "🏃 Placering", terrain: "⛰️ Höjd och fart", clock: "⏱ Klocka"};
// Är saken ikryssad under "I videon" i steg 1 (#67)?
function visOn(what) { return !!(S && S.vis && S.vis.includes(what)); }

async function api(name, body) {
  let res;
  try {
    const r = await fetch("/api/" + name, {
      method: "POST", headers: {"Content-Type": "application/json", "X-OLVM-Token": TOKEN},
      body: JSON.stringify(body || {}),
    });
    res = await r.json();
  } catch (e) {
    return {};
  }
  if (res.state) setState(res.state);
  if (res.error) showModal(res.error.title, `<p>${esc(res.error.text)}</p>`, [{text: "OK", primary: true}]);
  if (res.confirm) {
    const c = res.confirm;
    let body = `<p>${esc(c.text)}</p>`;
    if (c.list) body += "<ul>" + c.list.map((x) => `<li>${esc(x)}</li>`).join("") + "</ul>";
    if (c.question) body += `<p>${esc(c.question)}</p>`;
    showModal(c.title, body, [{text: "Avbryt"}, {text: c.yes || "Ja", primary: true,
      run: () => api(c.action, c.body)}]);
  }
  return res;
}

function url(path, params) {
  const q = new URLSearchParams({...params, k: TOKEN});
  return `${path}?${q}`;
}

let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  try {
    const r = await fetch(url("/api/state", {}));
    if (r.ok) setState(await r.json());
  } catch (e) { /* servern är stängd */ }
  polling = false;
}
function schedulePoll() {
  const busy = S && (S.running || S.loading.headcam || S.loading.livelox || S.loading.fit ||
                     S.benchRunning);
  setTimeout(async () => { await poll(); schedulePoll(); }, busy ? 300 : 1200);
}

function setState(s) {
  const first = S === null;
  S = s;
  // Första start: villkoren måste godkännas innan något annat visas.
  if (!S.termsAccepted) { if (!termsShown) showTerms(); return; }
  if (termsShown) { leaveTerms(); show(0); return; }
  const r = S.render;
  if (r && r.ok === false && r.error && r.seq !== lastErrSeq) {
    lastErrSeq = r.seq;
    showModal("Något gick fel", `<p>${esc(r.error)}</p>`, [{text: "OK", primary: true}]);
  }
  if (first) show(0); else refresh();
}

// ---------------------------------------------------------------------------
// Villkoren (visas före steg 1 första gången, skiss A från UX-designern)
// ---------------------------------------------------------------------------

let termsShown = false;

// Villkorstexten använder bara **fet** och *kursiv*.
function inline(s) {
  return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>");
}

function showTerms() {
  const t = S.terms;
  termsShown = true;
  document.body.classList.add("terms-mode");
  $("terms-link").classList.add("cur");
  hideModal();
  $("kicker").textContent = t.title;
  $("optional").hidden = true;
  $("title").textContent = "Läs och godkänn villkoren";
  $("lead").innerHTML = esc(t.intro) + " Du behöver bara göra detta första gången.";
  // Sidomenyn: stegen syns men är låsta.
  const ul = $("steps");
  ul.innerHTML = "";
  NAMES.forEach((name, j) => {
    if (PAGES[j].sub) return;
    ul.append(h("li", {class: "todo locked dim"}, h("span", {class: "ctrl"}, PAGES[j].number), name));
  });
  const list = h("ol", {class: "terms"});
  t.points.forEach((p, i) => {
    const li = h("li", {}, h("span", {class: "tn"}, `${i + 1}.`), h("b", {html: inline(p.title)}));
    for (const b of p.blocks) {
      if (b.type === "ul") li.append(h("ul", {}, b.content.map((x) => h("li", {html: inline(x)}))));
      else li.append(h("p", {html: inline(b.content)}));
    }
    list.append(li);
  });
  // Rullar listan? Visa märket tills man har rullat till botten.
  const card = h("div", {class: "termcard"}, list);
  const fade = h("div", {class: "fade"}, h("span", {}, `Rulla ner för att läsa alla ${t.points.length} punkter ↓`));
  const checkFade = () => {
    fade.hidden = card.scrollTop + card.clientHeight >= card.scrollHeight - 4;
  };
  card.addEventListener("scroll", checkFade);
  window.addEventListener("resize", () => { if (termsShown) checkFade(); });
  const box = h("input", {type: "checkbox", id: "terms-ok"});
  const accept = h("button", {class: "btnp", disabled: true, onclick: async () => {
    if (!box.checked) return;
    accept.disabled = true;
    await api("accept_terms", {version: t.version});
    if (!S.termsAccepted) accept.disabled = !box.checked;
  }}, t.accept + " ›");
  const n1 = h("span", {class: "anum"}, "1");
  box.addEventListener("change", () => {
    accept.disabled = !box.checked;
    agree.classList.toggle("on", box.checked);
    setDone(n1, box.checked);
  });
  const agree = h("label", {class: "agree", for: "terms-ok"}, box, h("span", {class: "cb"}), t.checkbox);
  const decline = h("button", {class: "btng", onclick: quitApp}, t.decline);
  const root = $("page");
  root.innerHTML = "";
  root.append(
    h("div", {class: "termwrap"}, card, fade),
    h("div", {class: "tfoot"},
      h("div", {class: "act"}, n1, agree),
      h("div", {class: "trow"}, decline, h("span", {class: "spacer"}),
        h("div", {class: "act"}, h("span", {class: "anum"}, "2"), accept))));
  checkFade();
}

function leaveTerms() {
  termsShown = false;
  document.body.classList.remove("terms-mode");
  $("terms-link").classList.remove("cur");
}

// "Avsluta": stäng programmet utan att spara något.
async function quitApp() {
  await api("decline_terms");
  window.close();
  // Gick fönstret inte att stänga (stängs annars av programmet strax efter).
  $("page").innerHTML = "";
  $("title").textContent = "Programmet är avslutat";
  $("lead").textContent = "Du kan stänga fönstret.";
}

// ---------------------------------------------------------------------------
// Ruta ovanpå (fel, frågor, hjälp)
// ---------------------------------------------------------------------------

function showModal(title, html, buttons) {
  $("modal").querySelector(".dialog").classList.remove("llguide");
  $("m-title").textContent = title;
  $("m-body").innerHTML = html;
  $("m-body").classList.remove("kapsplits");
  const row = $("m-btns");
  row.innerHTML = "";
  for (const b of buttons) {
    row.append(h("button", {class: "big" + (b.primary ? "" : " second"), onclick: () => {
      hideModal();
      if (b.run) b.run();
    }}, b.text));
  }
  $("modal").hidden = false;
  const last = row.lastChild;
  if (last) last.focus();
}
function hideModal() { $("modal").hidden = true; $("modal").querySelector(".dialog").classList.remove("llguide"); }

// Livelox-instruktionen: alla nio steg i en lista man rullar i (skiss A, ux-design/livelox).
// Skärmbilderna kommer från Livelox; namnen i deltagarlistan är utbytta mot påhittade.
const LIVELOX_GUIDE = [
  {group: "I Livelox", text: "<b>Välj löparen</b> som ska visas. Kryssa i dig själv i listan <b>Participants</b>.",
   more: "Vill du visa flera? Kryssa i dem också.",
   pic: `<img src="/static/livelox/deltagare.png" width="99" height="160" alt="Listan Participants i Livelox">`},
  {text: "<b>Välj uppspelningshastighet 4x.</b> Reglaget längst ner står på 1x från början (som på bilden). Dra det åt höger tills det står 4x.",
   more: "Då tar inspelningen en fjärdedel av tiden. Programmet saktar sedan ner kartan så att den går i takt med headcam-filmen.",
   pic: `<img src="/static/livelox/hastighet.png" width="118" alt="Reglaget för hastighet, här på 1x">`},
  {text: "<b>Välj Follow selected participant.</b> Klicka på knappen uppe till vänster på kartan och välj det nedersta alternativet.",
   more: "Då följer kartan med dig hela loppet.",
   pic: `<img src="/static/livelox/folj.png" width="241" alt="Menyn för att följa löpare"><span class="ring" style="left:0.7%;top:76%;width:98.6%;height:20.5%"></span>`},
  {group: "Spela in med Windows",
   text: `<b>Öppna skärminspelningen.</b> Tryck <kbd>⊞ Windows</kbd><span class="plus">+</span><kbd>Shift</kbd><span class="plus">+</span><kbd>S</kbd>`,
   more: "Klippverktyget öppnas. Det ingår i Windows 11. Har du Windows 10? Läs i guiden hur du gör med Xbox Game Bar."},
  {text: "<b>Välj Video</b> (kameran) och dra en <b>smal, hög rektangel</b> över kartan. Den ska täcka hela sträckan från start till kontroll 1.",
   more: "Rekommenderad storlek: <span class=\"pill\">640 × 1080 pixlar</span>, lika stort som kartan i videon på YouTube. " +
         "Får den inte plats? Tryck <kbd>F11</kbd> eller välj <span class=\"pill\">540 × 900</span>. " +
         "Zooma in så att kartan syns tydligt, men så att din längsta sträcka får plats.",
   pic: `<img src="/static/livelox/rektangel.svg" width="300" alt="En smal, hög rektangel över kartan">`},
  {text: "<b>Starta videoinspelningen.</b> Klicka på <b>Starta</b> i Klippverktyget."},
  {text: "<b>Starta uppspelningen i Livelox.</b> Klicka på play-knappen."},
  {group: "Medan den spelar in", text: "<b>Vänta tills hela banan är klar.</b> I 4x tar det en fjärdedel av tiden för ditt lopp.",
   more: "Till exempel 15 minuter för ett lopp på en timme. Koka kaffe så länge! ☕"},
  {text: "<b>Stoppa inspelningen</b> när du har gått i mål på kartan. Windows sparar filmen i mappen " +
         "<b>Skärminspelningar</b> under <b>Videoklipp</b>.",
   more: "Välj sedan den filen i steg 1 här i programmet."},
];
const FIT_STEPS = [
  "Gå till connect.garmin.com i webbläsaren och logga in.",
  "Öppna aktiviteten för ditt lopp.",
  "Klicka på kugghjulet uppe till höger och välj Export File.",
  "Du får en zip-fil. Välj den direkt här i programmet (eller packa upp .fit-filen först).",
];
function stepsModal(title, intro, steps, foot) {
  showModal(title, `<p>${esc(intro)}</p><ol>${steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>` +
            `<p class="foot">${esc(foot)}</p>`,
            [{text: "Öppna hela guiden", run: () => api("open_help")}, {text: "Stäng", primary: true}]);
}
function liveloxHelp() {
  showModal("Så spelar du in Livelox", "", []);
  $("modal").querySelector(".dialog").classList.add("llguide");
  const list = h("div", {class: "llscroll", tabindex: 0});
  LIVELOX_GUIDE.forEach((x, i) => {
    if (x.group) list.append(h("div", {class: "llgrp"}, x.group));
    list.append(h("div", {class: "llstep"},
      h("span", {class: "llnum"}, i + 1),
      h("div", {class: "lltext"}, h("div", {html: x.text}), x.more ? h("p", {html: x.more}) : null),
      x.pic ? h("div", {class: "llpic", html: x.pic}) : null));
  });
  const body = $("m-body");
  body.innerHTML = "";
  body.append(h("p", {class: "llintro"},
    "Du spelar själv in det du ser på skärmen. Programmet hämtar aldrig något från Livelox."), list);
  const row = $("m-btns");
  row.innerHTML = "";
  row.append(
    h("span", {class: "llsrc"}, "Skärmbilder: Livelox (namnen är påhittade)"),
    h("button", {class: "big second", onclick: () => api("open_help")}, "Öppna hela guiden"),
    h("button", {class: "big", onclick: hideModal}, "Stäng"));
  list.focus();
}
function fitHelp() {
  stepsModal("Hämta filen från Garmin Connect",
    "Filen innehåller pulsen, höjden och farten från ditt lopp. Den läses bara på din dator.", FIT_STEPS,
    "Utan internet: anslut klockan till datorn med USB-kabeln. Filerna ligger i mappen " +
    "GARMIN\\Activity på klockan. Den senaste är ditt senaste pass.");
}

// ---------------------------------------------------------------------------
// Bilder ur filmerna: bara den senaste beställningen räknas, så reglaget känns snabbt
// ---------------------------------------------------------------------------

class FrameLoader {
  constructor(img, src, onError) {
    this.img = img; this.src = src; this.onError = onError;
    this.want = null; this.busy = false; this.objUrl = null; this.box = null;
  }
  request(t, w, h) {
    this.want = {t, w: Math.round(w), h: Math.round(h)};
    if (!this.busy) this._next();
  }
  async _next() {
    const want = this.want;
    if (!want) return;
    this.want = null;
    this.busy = true;
    try {
      const r = await fetch(url("/frame", {src: this.src, t: want.t.toFixed(3), w: want.w, h: want.h}));
      if (r.ok) {
        const blob = await r.blob();
        if (!this.want) {  // en nyare beställning hinner annars visa sig först
          const old = this.objUrl;
          this.objUrl = URL.createObjectURL(blob);
          this.img.src = this.objUrl;
          this.img.hidden = false;
          if (old) URL.revokeObjectURL(old);
        }
      } else if (r.status === 500 && this.onError) {
        this.onError(await r.text());
      }
    } catch (e) { /* fönstret stängs */ }
    this.busy = false;
    if (this.want) this._next();
  }
  showLast() { if (this.objUrl) this.img.src = this.objUrl; }
}

function px(el) {
  const r = el.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  return [Math.max(32, Math.min(1920, r.width * d)), Math.max(18, Math.min(1080, r.height * d))];
}

// ---------------------------------------------------------------------------
// Film med reglage, spela/pausa, fart, stegknappar och stor huvudknapp ("Starten är här")
// Uppspelningen är en MJPEG-ström från programmets ffmpeg (/play) i bitar om högst
// PLAY_CHUNK sekunder och en fil i taget. Headcam-ljudet kommer som WAV (/audio).
// Edge behöver alltså ingen egen codec, inte heller för GoPro-filmer i HEVC.
// ---------------------------------------------------------------------------

const PLAY_CHUNK = 60;
const PLAY_RATES = [[0.25, "¼x"], [0.5, "½x"], [1, "1x"], [2, "2x"]];
const sound = {on: true};  // ljud på/av gäller alla headcam-spelare
const VIEWERS = new Set();  // alla spelare, så att de kan pausas när man byter sida

class Viewer {
  constructor(o) {
    this.o = o; this.t = 0; this.info = null; this.playing = null; this.rate = 1;
    const flip = o.flip ? h("label", {class: "flipbox", title: "Kameran satt upp och ner? Bilden vänds även i videon."},
      this.flipInput = h("input", {type: "checkbox", onchange: (e) => this._flip(e.target.checked)}), "Vänd bilden") : null;
    this.name = h("small");
    this.img = h("img", {alt: "", hidden: true});
    this.msg = h("div", {class: "msg"}, "Ingen film vald");
    this.vid = h("div", {class: "vid", tabindex: 0, onkeydown: (e) => this._key(e),
                         onclick: () => this.vid.focus()}, this.img, this.msg);
    this.range = h("input", {type: "range", min: 0, max: 1, step: "any", value: 0, "aria-label": "Tid i filmen",
                             oninput: () => { paintRange(this.range); this.seek(+this.range.value, true); }});
    this.time = h("span", {class: "time"}, "00:00,0");
    this.total = h("span", {class: "tot"});
    this.playBtn = h("button", {class: "pbtn", onclick: () => { this.toggle(); this.vid.focus(); }});
    this.audio = o.src === "hc" ? h("audio", {preload: "none"}) : null;
    this.soundBtn = this.audio ? h("button", {class: "snd", title: "Hör startsignalen. Ljudet följer med i farten du valt.",
                                              onclick: () => this._toggleSound()}) : null;
    this.rateBtns = {};
    const rates = h("div", {class: "rates", role: "group", "aria-label": "Fart"},
      PLAY_RATES.map(([r, t]) => this.rateBtns[r] = h("button", {onclick: () => this.setRate(r)}, t)));
    this.markBtn = h("button", {class: "big", onclick: () => { if (!this.info) return; this.pause(); o.onMark(this.t); }});
    this.status = h("div", {class: "status"});
    const nudges = [["« 10 s", -10], ["‹ 1 s", -1], ["‹ bild", "-f"], ["bild ›", "+f"], ["1 s ›", 1], ["10 s »", 10]];
    this.el = h("div", {class: "card"},
      h("h2", {}, this.num = o.step ? num(o.step) : null, o.title, this.name, flip),
      this.vid, this.range,
      h("div", {class: "pl"}, this.playBtn, this.time, this.total, this.soundBtn, rates),
      h("div", {class: "nudge"}, nudges.map(([t, d]) => h("button", {class: "ghost", onclick: () => this.step(d)}, t))),
      this.markBtn, this.status);
    this.loader = new FrameLoader(this.img, o.src, (m) => this._error(m));
    new ResizeObserver(() => this._resized()).observe(this.vid);
    this._showPlay(); this._showRate(); this._showSound();
    VIEWERS.add(this);
  }
  setInfo(info, t) {
    this.pause();
    this.info = info;
    const n = info?.files?.length || 0;
    this.name.textContent = !info ? "" : (n > 1 ? `${n} filer` : info.names);
    this.name.title = n > 1 ? info.files.join("\n") : "";
    this.total.textContent = info ? "/ " + fmtClock(info.duration) : "";
    if (!info) { this.msg.textContent = "Ingen film vald"; this.img.hidden = true; return; }
    this.range.max = Math.max(0.1, info.duration);
    this.seek(t || 0);
  }
  setMarked(t) {
    const o = this.o, b = this.markBtn;
    if (t === null || t === undefined) {
      b.className = "big";
      b.innerHTML = `${o.icon}<span>${esc(o.markText)}</span>`;
      this.status.textContent = o.unmarked || "Inte markerad än";
    } else {
      b.className = "big marked";
      b.textContent = "✓ " + o.markedText.replace("{}", fmt(t));
      this.status.textContent = "Ändra genom att trycka igen";
    }
    setDone(this.num, t !== null && t !== undefined);
  }
  _lastFrame() { return 1 / (this.info.fps || 30); }
  seek(t, fromRange) {
    if (!this.info) return;
    this._stopPlay();
    this.t = Math.max(0, Math.min(t, this.info.duration - this._lastFrame()));
    if (!fromRange) setRange(this.range, this.t);
    this.time.textContent = fmt(this.t);
    this.msg.textContent = "";
    this.msg.className = "msg";
    this._fetch();
  }
  _fetch() { const [w, hh] = px(this.vid); this.loader.request(this.t, w, hh); }
  _resized() {
    clearTimeout(this._rz);
    this._rz = setTimeout(() => { if (this.info && !this.playing) this._fetch(); }, 200);
  }
  step(d) {
    if (!this.info) return;
    if (d === "-f" || d === "+f") d = (d === "-f" ? -1 : 1) / (this.info.fps || 30);
    this.seek(this.t + d);
    this.vid.focus();
  }
  toggle() { if (this.playing) this.pause(); else this.play(); }
  // Spela från start (sekunder i filmen) i farten rate. Utan värden: härifrån i vald fart.
  play(start, rate) {
    if (!this.info) return;
    this._restart = true;  // ett byte av fart eller ljud är ingen paus: sidan ska inte tro att filmen stannat
    this._stopPlay();
    this._restart = false;
    if (start === undefined) start = this.t;
    if (start >= this.info.duration - this._lastFrame() - 0.05) start = 0;  // i slutet: börja om
    this.playing = {rate: rate || this.rate};
    this._showPlay();
    this._chunk(Math.max(0, start));
    this.tick = setInterval(() => this._tick(), 100);
    if (this.o.onPlay) this.o.onPlay(true);
  }
  pause() {
    if (!this.playing) return;
    const t = this.t;
    this._stopPlay();
    this.seek(t);
  }
  _chunk(start) {
    const p = this.playing;
    let end = this.info.duration;
    for (const c of this.info.clips || []) if (c > start + 0.05) { end = c; break; }  // en fil i taget
    p.start = start; p.secs = Math.max(0.1, Math.min(PLAY_CHUNK, end - start));
    p.t0 = performance.now(); p.loaded = false;
    const [w, hh] = px(this.vid);
    const q = {src: this.o.src, t: start.toFixed(3), s: p.secs.toFixed(3), w: Math.round(w), h: Math.round(hh)};
    this.img.onload = () => {  // första bilden har kommit: räkna tiden därifrån
      if (this.playing === p && !p.loaded) { p.loaded = true; p.t0 = performance.now(); }
    };
    this.img.hidden = false;
    this.msg.textContent = "";
    this.img.src = url("/play", {...q, r: p.rate});
    if (this.audio && sound.on) {
      this.audio.src = url("/audio", q);
      this.audio.playbackRate = p.rate;
      this.audio.play().catch(() => {});  // filmen saknar ljud: spela ändå utan
    }
  }
  _tick() {
    const p = this.playing;
    if (!p) return;
    const now = performance.now();
    if (!p.loaded && now - p.t0 > 2000) { p.loaded = true; p.t0 = now; }  // om bilden inte säger till
    const run = p.loaded ? (now - p.t0) / 1000 * p.rate : 0;
    this.t = p.start + Math.min(run, p.secs);
    setRange(this.range, this.t);
    this.time.textContent = fmt(this.t);
    if (this.o.onTime) this.o.onTime(this.t);
    if (run < p.secs) return;
    const next = p.start + p.secs;
    if (next >= this.info.duration - this._lastFrame() - 0.05) this.pause();
    else this._chunk(next);
  }
  _stopPlay() {
    if (!this.playing) return;
    clearInterval(this.tick);
    this.playing = null;
    this.img.onload = null;
    this._stopAudio();
    this.loader.showLast();  // byter bild, så strömmen stängs
    this._showPlay();
    if (this.o.onPlay && !this._restart) this.o.onPlay(false);
  }
  _stopAudio() {
    if (!this.audio || !this.audio.getAttribute("src")) return;
    this.audio.pause();
    this.audio.removeAttribute("src");
    this.audio.load();
  }
  setRate(r) {
    this.rate = r;
    this._showRate();
    if (this.playing) this.play(this.t);
  }
  _toggleSound() {
    sound.on = !sound.on;
    this._showSound();
    if (!sound.on) this._stopAudio();
    else if (this.playing) this.play(this.t, this.playing.rate);
  }
  _showPlay() {
    const on = !!this.playing;
    this.playBtn.textContent = on ? "❚❚" : "▶";
    this.playBtn.title = (on ? "Pausa" : "Spela") + " (mellanslag)";
    this.playBtn.setAttribute("aria-label", on ? "Pausa" : "Spela");
    this._showRate();
  }
  // Visa farten filmen spelas i just nu. Spelas Livelox långsammare i ruta 3 (t.ex. ¼x för en
  // 4x-inspelning) och farten saknas bland knapparna är ingen av dem vald.
  _showRate() {
    const now = this.playing ? this.playing.rate : this.rate;
    for (const [r] of PLAY_RATES) this.rateBtns[r].className = r === now ? "on" : "";
  }
  _showSound() {
    if (!this.soundBtn) return;
    this.soundBtn.textContent = sound.on ? "🔊 Ljud på" : "🔇 Ljud av";
    this.soundBtn.className = "snd" + (sound.on ? " on" : "");
    this.soundBtn.setAttribute("aria-pressed", sound.on);
  }
  _key(e) {
    const map = {ArrowLeft: e.shiftKey ? -1 : "-f", ArrowRight: e.shiftKey ? 1 : "+f"};
    if (e.key in map) { this.step(map[e.key]); e.preventDefault(); }
    else if (e.key === " ") { this.toggle(); e.preventDefault(); }
  }
  _error(m) { this.img.hidden = true; this.msg.textContent = m; this.msg.className = "msg err"; }
  async _flip(on) {
    await api("set_flip", {on});
    if (this.playing) this.play(this.t, this.playing.rate); else this.seek(this.t);
  }
}

// Längd som 15:21 eller 1:00:00 (utan tiondelar).
function fmtClock(sec) {
  const s = Math.floor(sec), hh = Math.floor(s / 3600), mm = Math.floor(s / 60) % 60, ss = s % 60;
  const p2 = (x) => String(x).padStart(2, "0");
  return hh ? `${hh}:${p2(mm)}:${p2(ss)}` : `${mm}:${p2(ss)}`;
}

// ---------------------------------------------------------------------------
// Sidorna
// ---------------------------------------------------------------------------

const TRI = '<span class="tri"></span>';
const RING = '<span class="ring2"></span>';
const HEART_SVG = (size, color = "#e8344e") =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24"><path fill="${color}" d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 2.9 4.5 6.6 4.5c2.2 0 3.6 1.2 5.4 3.2 1.8-2 3.2-3.2 5.4-3.2 3.7 0 5.7 3.9 4.2 7.3C19.5 16.4 12 21 12 21z"/></svg>`;

// Tid i Livelox-inspelningen för en tid i headcam-filmen. Är kartan inspelad i t.ex. 4x går
// inspelningen fyra gånger fortare: 4 s i headcam-filmen är 1 s i inspelningen.
function llTime(t) { return S.llSync + (t - S.hcSync) / (S.llSpeed || 1); }
function fmtMin(sec) {
  const m = Math.max(1, Math.round(sec / 60));
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} tim${m % 60 ? ` ${m % 60} min` : ""}`;
}

// --- 1. Välj filmer ---
const FilesPage = {
  number: 1, title: "Välj dina filmer", nextStep: 5, tip: "Klart! Tryck på Nästa.",
  lead: "Välj filmen från din headcam och filmen du spelade in från Livelox. Du kan också välja vad som visas i videon.",
  ready() {
    if (!S.hc) return "Välj din headcam-film för att gå vidare.";
    if (!S.ll) return "Välj din Livelox-inspelning för att gå vidare.";
    return null;
  },
  build(root) {
    this.cards = {};
    const row = h("div", {class: "row"});
    for (const [which, src, step, title, icon, btn, hint, link] of [
      ["headcam", "hc", 1, "Din headcam-film", "🎥", "Välj headcam-film…",
       "Tips: Har kameran delat upp loppet i flera filer (GS01…, GS02…)? Klicka på den första, håll ner Shift och klicka på den sista.", false],
      ["livelox", "ll", 2, "Din Livelox-inspelning", "🗺", "Välj Livelox-inspelning…",
       "Filmen du spelade in från skärmen när du tittade på loppet i Livelox.", true]]) {
      const c = {};
      c.img = h("img", {alt: "", hidden: true});
      c.thumb = h("div", {class: "vid thumb"}, c.img);
      c.empty = h("div", {class: "empty"}, "Ingen film vald än",
        link ? h("a", {class: "link", onclick: liveloxHelp}, "Hur spelar jag in Livelox?") : null);
      c.status = h("div", {class: "okline"});
      c.btn = h("button", {class: "big", onclick: () => api(which === "headcam" ? "pick_headcam" : "pick_livelox")}, btn);
      c.btnText = btn;
      c.hint = h("p", {}, hint);
      c.link = link ? h("a", {class: "link", onclick: liveloxHelp}, "Hur spelar jag in Livelox?") : null;
      c.loader = new FrameLoader(c.img, src);
      c.src = src;
      // Livelox: hastigheten när kartan spelades in (skiss B: programmet gissar, du kan rätta).
      if (which === "livelox") {
        c.speedTxt = h("div", {class: "gissa"});
        c.speedBtns = {};
        c.speed = h("div", {class: "fart", hidden: true},
          h("h3", {}, "⏩ Hastighet i Livelox när du spelade in"), c.speedTxt,
          h("div", {class: "seg", role: "group", "aria-label": "Hastighet i Livelox"},
            ...[1, 2, 4, 8, 16].map((x) => c.speedBtns[x] = h("button", {onclick: () => api("set_ll_speed", {speed: x})}, `${x}x`))),
          c.speedHelp = h("p"));
      }
      c.el = h("div", {class: "card pick"},
        h("h2", {}, c.num = num(step), `${icon} ${title}`),
        c.empty, c.thumb, c.status, c.speed, h("div", {}, c.btn), c.hint, c.link);
      this.cards[which] = c;
      row.append(c.el);
    }
    // 3. I videon (frivilligt): puls, höjd och fart, placering och/eller klocka (#67, skiss B).
    // Kryssrutor: man kan välja flera. Puls och höjd och fart läses ur samma .fit-fil.
    this.p = {};
    const p = this.p;
    p.opts = {};
    const opt = (what, icon, title, sub, disabled) => {
      const el = h("button", {class: "uopt" + (disabled ? " soon" : ""), disabled, role: "checkbox",
        onclick: () => !disabled && api("set_under", {what, on: !visOn(what)})},
        h("span", {class: "radio chk"}), h("span", {class: "ut"}, h("b", {html: (icon ? icon + " " : "") + title}), h("small", {}, sub)));
      if (!disabled) p.opts[what] = el;
      return el;
    };
    // Puls eller höjd och fart: filen från klockan
    p.status = h("div", {class: "okline"});
    p.facts = h("div", {class: "facts"});
    p.profile = h("div", {class: "tprofile"});
    p.remove = h("button", {class: "ghost lg", onclick: () => api("remove_fit")}, "Ta bort");
    p.pick = h("button", {class: "big", onclick: () => api("pick_fit")}, "Välj fil från klockan…");
    p.pulse = h("div", {class: "udetail"},
      h("div", {class: "pulsemid"}, p.status, p.facts, p.profile,
        h("a", {class: "link", onclick: fitHelp}, "Hur hämtar jag .fit-filen från Garmin?")),
      h("div", {class: "btnrow"}, p.remove, p.pick));
    // Placering: sträcktider från Livelox (klistras in på nästa sida)
    p.pstatus = h("div", {class: "okline"});
    p.pbtn = h("button", {class: "ghost lg", onclick: () => show(PAGES.indexOf(PlacingPage))}, "Ändra urval…");
    p.placing = h("div", {class: "udetail"}, h("div", {class: "pulsemid"}, p.pstatus), h("div", {class: "btnrow"}, p.pbtn));
    const under = h("div", {class: "card undercard"},
      h("h2", {}, p.num = num(3), "I videon ", h("span", {class: "tag"}, "Frivilligt")),
      h("p", {class: "usub"}, h("b", {}, "Kryssa i en eller flera."), " I steg 4 väljer du var de ska ligga och hur stora de är."),
      h("div", {class: "uopts"},
        opt("pulse", HEART_SVG(15), "Puls", ".fit-fil från klockan"),
        opt("terrain", "⛰️", "Höjd och fart", ".fit-fil från klockan"),
        opt("placing", "🏃", "Placering", "Sträcktider från Livelox"),
        opt("clock", "⏱", "Klocka", "Tid sedan start")),
      p.pulse, p.placing);
    root.append(row, under);
    this.shown = {};
  },
  updateSpeed(c, show) {
    c.speed.hidden = !show;
    if (!show) return;
    for (const [x, b] of Object.entries(c.speedBtns)) {
      b.classList.toggle("on", +x === S.llSpeed);
      b.setAttribute("aria-pressed", +x === S.llSpeed ? "true" : "false");
    }
    const g = S.llSpeedGuess;
    c.speedHelp.textContent = (S.llSpeedChosen ? "" : "Stämmer det inte? Klicka på rätt hastighet. ") +
      "Programmet saktar ner kartan så att den går i takt med headcam-filmen.";
    if (S.llSpeedChosen) {
      c.speedTxt.innerHTML = `✓ Du valde ${S.llSpeed}x` +
        (g && g !== S.llSpeed ? `<small>Programmet gissade ${g}x utifrån filmernas längd.</small>` : "");
    } else if (g && S.hc && S.llSpeedBasis) {
      const b = S.llSpeedBasis;
      c.speedTxt.innerHTML = `✓ Programmet tror att du spelade in i ${g}x` + (b.race
        ? `<small>Utifrån loppets längd: ${fmtMin(b.hc)} i headcam-filmen och ${fmtMin(b.ll)} i Livelox.</small>`
        : `<small>Utifrån filmernas längd (headcam ${fmtMin(b.hc)}, Livelox ${fmtMin(b.ll)}). ` +
          `Gissningen blir säkrare när du har markerat starten och målgången.</small>`);
    } else {
      c.speedTxt.innerHTML = `<small>Välj headcam-filmen, så gissar programmet hastigheten.</small>`;
    }
  },
  update() {
    const next = !S.hc ? "headcam" : (!S.ll ? "livelox" : null);
    for (const [which, c] of Object.entries(this.cards)) {
      const info = which === "headcam" ? S.hc : S.ll;
      const loading = S.loading[which], err = S.errors[which];
      c.empty.hidden = !!info; c.thumb.hidden = !info; c.status.title = "";
      if (loading) { c.status.className = "okline wait"; c.status.textContent = "Läser filen…"; }
      else if (err) { c.status.className = "okline err"; c.status.textContent = "⚠ " + err; }
      else if (info) {
        c.status.className = "okline";
        const files = info.files || [];
        if (files.length > 1) {
          const stem = (f) => f.replace(/\.[^.]+$/, "");
          c.status.innerHTML = `✓ ${files.length} filer sätts ihop till en film` +
            `<small>${esc(stem(files[0]))} → ${esc(stem(files[files.length - 1]))} · Längd: ${esc(info.length)}</small>`;
          c.status.title = files.join("\n");
        } else {
          c.status.innerHTML = `✓ ${esc(info.names)}<small>Längd: ${esc(info.length)}</small>`;
        }
      } else c.status.textContent = "";
      c.status.hidden = !c.status.textContent;
      setDone(c.num, info && !loading && !err);
      // En huvudknapp i taget: den film som ska väljas härnäst är lila.
      if (info) { c.btn.className = "ghost lg"; c.btn.textContent = "Byt film…"; }
      else { c.btn.className = which === next ? "big" : "big second"; c.btn.textContent = c.btnText; }
      if (c.link) c.link.hidden = !info;
      c.hint.hidden = !!info;
      if (c.speed) this.updateSpeed(c, info && !loading && !err);
      // Förhandsbild en bit in i filmen (början är ofta svart).
      const key = info ? info.names + "|" + S.flip : null;
      if (info && this.shown[which] !== key) {
        this.shown[which] = key;
        const t = which === "headcam" ? Math.min(10, info.duration / 2) : info.duration * 0.3;
        requestAnimationFrame(() => { const [w, hh] = px(c.thumb); c.loader.request(t, w, hh); });
      }
    }
    const p = this.p, hr = S.hr, err = S.errors.fit;
    for (const [what, el] of Object.entries(p.opts)) {
      el.classList.toggle("on", visOn(what));
      el.setAttribute("aria-checked", visOn(what) ? "true" : "false");
    }
    const watch = visOn("pulse") || visOn("terrain");
    p.pulse.hidden = !watch;
    const ter = hr && hr.terrain;
    const noTerrain = visOn("terrain") && hr && !ter;
    const noPulse = visOn("pulse") && hr && !hr.hasPulse;
    p.placing.hidden = !visOn("placing");
    if (S.loading.fit) { p.status.className = "okline wait"; p.status.textContent = "Läser filen…"; }
    else if (err) { p.status.className = "okline err"; p.status.textContent = "⚠ " + err; }
    else if (noTerrain) {
      p.status.className = "okline err";
      p.status.textContent = `⚠ ${hr.name} saknar höjd eller fart. Hade klockan GPS på under loppet?`;
    }
    else if (noPulse) {
      p.status.className = "okline err";
      p.status.textContent = `⚠ ${hr.name} saknar puls. Välj Höjd och fart i stället, eller en fil med puls.`;
    }
    else if (hr) { p.status.className = "okline"; p.status.textContent = "✓ " + hr.name; }
    else { p.status.className = "okline wait"; p.status.textContent = "Välj filen (.fit) från din klocka."; }
    p.facts.hidden = !hr;
    if (hr) {
      const head = `<span>Start <b>${day(hr.start)} ${clock(hr.start, false)}</b></span>` +
        `<span>Längd <b>${hr.minutes} min</b></span>`;
      p.facts.innerHTML = visOn("terrain") && !visOn("pulse") && ter
        ? head + `<span>Höjd <b>${ter.altMin}–${ter.altMax} m</b></span>` +
          `<span>Fart <b>${esc(ter.fast)}–${esc(ter.slow)}</b> min/km</span>`
        : head + (hr.hasPulse ? `<span>Puls <b>${hr.min}–${hr.max}</b> slag/min</span>` +
          (hr.zones ? `<span>Pulszoner <b>${hr.zoneSource === "klockan" ? "från klockan" : `från maxpuls ${hr.zones[5]}`}</b></span>` : "") : "");
      p.pick.className = "ghost lg"; p.pick.textContent = "Byt fil…";
    } else {
      p.pick.className = S.hc && S.ll ? "big" : "big second"; p.pick.textContent = "Välj fil från klockan…";
    }
    p.remove.hidden = !hr;
    const showProf = visOn("terrain") && !!ter;
    p.profile.hidden = !showProf;
    if (showProf && p.profile._id !== hr.id) { p.profile._id = hr.id; p.profile.innerHTML = terrainStrip(ter); }
    const pl = S.placing;
    if (pl && pl.runners.length) {
      const n = pl.shown.length + (pl.meIndex !== null && pl.meIndex !== undefined ? 1 : 0);
      p.pstatus.className = "okline";
      p.pstatus.textContent = `✓ Sträcktider inklistrade · ${n} löpare valda`;
      p.pbtn.textContent = "Ändra urval…";
    } else {
      p.pstatus.className = "okline wait";
      p.pstatus.textContent = "Du klistrar in sträcktiderna från Livelox på nästa sida.";
      p.pbtn.textContent = "Klistra in sträcktider…";
    }
    p.remove.hidden = !hr;
    // Klart när allt som är ikryssat har det som behövs. Inget ikryssat är också ett färdigt
    // val (#39).
    setDone(p.num, (!visOn("pulse") || (hr && hr.hasPulse)) && (!visOn("terrain") || !!ter) &&
      (!visOn("placing") || (pl && pl.runners.length)));
  },
};

// Liten höjdprofil i steg 1: ytan färgad efter farten (blå = långsamt, röd = snabbt).
function terrainStrip(ter) {
  const w = 520, hh = 34, pr = ter.profile, n = pr.length;
  const span = Math.max(1, ter.altMax - ter.altMin);
  let out = `<svg viewBox="0 0 ${w} ${hh}" preserveAspectRatio="none" role="img" aria-label="Höjdprofil färgad efter farten">`;
  for (let i = 0; i < n - 1; i++) {
    const a = pr[i], b = pr[i + 1];
    if (!a || !b) continue;
    const x0 = w * i / (n - 1), x1 = w * (i + 1) / (n - 1) + 0.6;
    const y0 = hh - 3 - (hh - 8) * (a[0] - ter.altMin) / span, y1 = hh - 3 - (hh - 8) * (b[0] - ter.altMin) / span;
    out += `<path d="M${x0.toFixed(1)} ${hh}L${x0.toFixed(1)} ${y0.toFixed(1)}L${x1.toFixed(1)} ${y1.toFixed(1)}L${x1.toFixed(1)} ${hh}Z" fill="${a[1]}"/>`;
  }
  return out + "</svg>";
}

// --- 1b. Placering (bara om man valt Placering under videon) ---
// Skärmbild av Livelox-menyn (inga namn). Ringarna visar var man klickar.
const LL_MENU = (ring, w) => `<img src="/static/livelox/tabell.png" width="${w}" alt="Menyn överst i Livelox med Table och kopieringsknappen">` +
  `<span class="ring" style="${ring}"></span>`;
const SPLIT_GUIDE = [
  {text: "<b>Öppna loppet i Livelox</b> och välj din klass.", more: "Samma sida som du spelade in kartan från."},
  {text: "<b>Klicka på Table</b> överst till höger.", more: "Då visas sträcktiderna som en tabell.",
   pic: (w) => LL_MENU("left:81.5%;top:1%;width:18%;height:47%", w)},
  {text: "<b>Klicka på kopieringsknappen</b> på rad 2, bredvid <b>Times</b>.", more: "Hela tabellen kopieras. Du behöver inte markera något.",
   pic: (w) => LL_MENU("left:19.6%;top:56%;width:8%;height:33%", w)},
  {text: `<b>Klistra in</b> i rutan <b>1 Klistra in sträcktiderna</b> med <kbd>Ctrl</kbd><span class="plus">+</span><kbd>V</kbd>.`,
   more: "Programmet skriver hur många löpare och kontroller det hittade."},
];
function splitsSteps(picW) {
  const list = h("div", {class: "llscroll", tabindex: 0});
  SPLIT_GUIDE.forEach((x, i) => list.append(h("div", {class: "llstep"},
    h("span", {class: "llnum"}, i + 1),
    h("div", {class: "lltext"}, h("div", {html: x.text}), h("p", {}, x.more)),
    x.pic ? h("div", {class: "llpic", html: x.pic(picW)}) : null)));
  return list;
}
function splitsHelp() {
  showModal("Kopiera sträcktiderna från Livelox", "", []);
  $("modal").querySelector(".dialog").classList.add("llguide");
  const body = $("m-body");
  body.innerHTML = "";
  const list = splitsSteps(330);
  body.append(h("p", {class: "llintro"},
    "Programmet läser tabellen du kopierar. Den sparas bara här på din dator och skickas inte någonstans. " +
    "Programmet hämtar aldrig något från Livelox själv."), list);
  const row = $("m-btns");
  row.innerHTML = "";
  row.append(
    h("span", {class: "llsrc"}, "Skärmbilder: Livelox"),
    h("button", {class: "big second", onclick: () => api("open_help")}, "Öppna hela guiden"),
    h("button", {class: "big", onclick: hideModal}, "Stäng"));
  list.focus();
}
function fmtRace(sec) {
  if (sec === null || sec === undefined) return "";
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
const STATUS_TEXT = {mp: "felstämplad", dns: "ej start", "ej start": "ej start", dnf: "bröt", "bröt": "bröt", dsq: "diskad", disk: "diskad"};

const PlacingPage = {
  number: 1, kicker: "Steg 1 av 5 · Placering", optional: true, sub: true, nextStep: 4,
  title: "Visa placeringen under loppet",
  lead: "Klistra in sträcktiderna från Livelox. Då syns du och de du väljer som prickar på en linje från start till mål.",
  active: () => visOn("placing"),
  ready: () => null,
  hint() {
    const pl = S.placing;
    if (!pl || !pl.runners.length) return "Du kan hoppa över det här. Då syns ingen placering i videon.";
    if (pl.me === null) return "Välj vem du är i 2, eller välj Ingen.";
    return "Kolumnen till höger visar hur namnet skrivs i videon.";
  },
  build(root) {
    const send = () => { clearTimeout(this._tt); this._tt = setTimeout(() => api("set_splits", {text: this.ta.value}), 250); };
    this.ta = h("textarea", {class: "paste", spellcheck: "false", placeholder: "Klistra in här\n(Ctrl + V)", oninput: send});
    this.ok = h("div", {class: "okline"});
    this.help = h("a", {class: "link", onclick: splitsHelp}, "Hur kopierar jag sträcktiderna från Livelox?");
    this.sel = h("select", {class: "mesel", onchange: () => api("set_me", {name: this.sel.value === "__ingen__" ? "" : this.sel.value})});
    this.meHelp = h("p", {class: "small"});
    this.forget = h("a", {class: "textlink", onclick: () => api("forget_me")}, "Glöm mitt namn");
    this.h2 = h("h2", {}, this.n2 = num(2), "Vem är du?");
    this.chips = {};
    const chip = (kind, text) => (this.chips[kind] = h("button", {class: "chip", onclick: () => api("preset_shown", {kind})}, text));
    this.count = h("span", {class: "count"});
    this.list = h("div", {class: "plist"});
    this.cbox = h("input", {type: "checkbox", id: "consent", onchange: () => api("set_consent", {on: this.cbox.checked})});
    this.consent = h("label", {class: "consent", for: "consent"}, this.cbox, h("span", {class: "cb"}),
      h("div", {}, h("b", {}, "De jag visar med namn vet om det och tycker att det är okej."), this.consentSub = h("small")));
    this.right = h("div", {class: "card pcol"},
      h("h2", {}, this.n3 = num(3), "Välj vilka som syns", this.count),
      h("div", {class: "chips"}, chip("top", "Topp 5 + du"), chip("near", "Närmast dig"), chip("club", "Din klubb"), chip("clear", "Rensa")),
      this.list, this.consent);
    this.left = h("div", {class: "card pcol pleft"},
      h("h2", {}, this.n1 = num(1), "Klistra in sträcktiderna"),
      this.ta, this.ok, this.help, this.h2, this.sel, this.meHelp, this.forget);
    // Guiden syns i högra rutan tills sträcktiderna är inklistrade (skiss B, #34)
    this.guide = h("div", {class: "card pcol sguide"},
      h("h2", {}, "Så kopierar du sträcktiderna från Livelox"),
      h("p", {class: "small"}, "Rutan försvinner när du har klistrat in. Sedan väljer du vilka som syns här."),
      splitsSteps(250), h("div", {class: "llsrc"}, "Skärmbilder: Livelox"));
    root.append(h("div", {class: "row grow"}, this.left, this.right, this.guide));
    this.shownId = null;
  },
  update() {
    const pl = S.placing || {runners: [], shown: []};
    if (document.activeElement !== this.ta && this.ta.value !== pl.text) this.ta.value = pl.text;
    const has = pl.runners.length > 0, sm = pl.summary;
    this.ta.classList.toggle("empty", !this.ta.value);
    if (has) {
      const extra = [];
      if (sm.mp) extra.push(`${sm.mp} ${sm.mp === 1 ? "felstämplad" : "felstämplade"}`);
      if (sm.dns) extra.push(`${sm.dns} ej ${sm.dns === 1 ? "startad" : "startade"}`);
      this.ok.className = "okline";
      this.ok.innerHTML = `✓ ${sm.runners} löpare och ${sm.controls} kontroller hittade` +
        (extra.length ? `<small>${esc(extra.join(" och "))} finns längst ned i listan.</small>` : "");
    } else if (this.ta.value.trim()) {
      this.ok.className = "okline err";
      this.ok.textContent = "⚠ Hittade inga sträcktider. Klicka på Table och sedan på kopieringsknappen i Livelox.";
    } else this.ok.textContent = "";
    this.ok.hidden = !this.ok.textContent;
    for (const el of [this.h2, this.sel, this.meHelp, this.right]) el.classList.toggle("dim", !has);
    this.right.hidden = !has;
    this.guide.hidden = has;
    this.help.textContent = has ? "Hur kopierar jag sträcktiderna från Livelox?" : "Visa guiden större";
    this.sel.disabled = !has;
    // Vem är du?
    const key = `${pl.id}|${pl.me}`;
    if (this._selKey !== key) {
      this._selKey = key;
      this.sel.innerHTML = "";
      this.sel.append(h("option", {value: "", disabled: true, selected: pl.me === null}, "Välj ditt namn"));
      this.sel.append(h("option", {value: "__ingen__", selected: pl.me === ""}, "Ingen, visa bara linjen"));
      pl.runners.forEach((r) => {
        if (!r.selectable) return;
        this.sel.append(h("option", {value: r.name, selected: r.name === pl.me},
          `${r.place ? r.place + "  " : ""}${r.name}${r.club ? " · " + r.club : ""}`));
      });
    }
    const none = pl.me === "", me = pl.meIndex ?? null;
    this.meHelp.textContent = none
      ? "Välj \"Ingen\" om du inte är med i listan eller vill ha mer plats för linjen. Då försvinner din stora placeringssiffra."
      : "Programmet minns ditt namn till nästa gång.";
    this.forget.hidden = !pl.saved;
    // Snabbval
    this.chips.top.textContent = me === null ? "Topp 5" : "Topp 5 + du";
    this.chips.near.disabled = me === null; this.chips.club.disabled = me === null;
    const n = pl.shown.length + (me === null ? 0 : 1);
    this.count.textContent = `${n} av max ${pl.max || 8}`;
    setDone(this.n1, has); setDone(this.n2, has && pl.me !== null); setDone(this.n3, has && n > 0);
    // Listan
    const lk = `${pl.id}|${me}|${pl.shown.join(",")}|${pl.consent}`;
    if (this.shownId !== lk) {
      this.shownId = lk;
      const top = this.list.scrollTop;
      this.list.innerHTML = "";
      const full = n >= (pl.max || 8);
      pl.runners.forEach((r, i) => {
        const isMe = i === me, on = isMe || pl.shown.includes(i);
        const st = r.status === "ok" ? fmtRace(r.time) : (STATUS_TEXT[r.status] || r.status);
        const vid = !on ? "" : (isMe ? "du" : (pl.consent ? r.short : "utan namn"));
        this.list.append(h("button", {class: "prow" + (on ? " on" : "") + (isMe ? " me" : "") + (!r.selectable ? " off" : ""),
          disabled: isMe || !r.selectable || (!on && full), title: !r.selectable ? "Går inte att visa (ingen tid)" : (!on && full ? "Max antal löpare är valda" : ""),
          onclick: () => {
            const next = on ? pl.shown.filter((x) => x !== i) : pl.shown.concat([i]);
            api("set_shown", {shown: next});
          }},
          h("span", {class: "cb"}, on ? "✓" : ""), h("span", {class: "pl"}, r.place || ""),
          h("span", {class: "nm"}, r.name), h("span", {class: "kl"}, r.club),
          h("span", {class: "tm"}, st), h("span", {class: "vn" + (vid === "utan namn" ? " anon" : "")}, vid)));
      });
      this.list.scrollTop = top;
    }
    this.cbox.checked = !!pl.consent;
    this.consent.classList.toggle("on", !!pl.consent);
    this.consentSub.textContent = me === null
      ? "Kryssar du inte visas alla bara med placering, utan namn."
      : "Kryssar du inte visas de andra bara med placering, utan namn.";
  },
};

// --- 2. Synka starten ---
// Skiss B (#82): spela och pausa i båda filmerna, och ruta 3 spelar båda i takt från starten.
const SYNC_LEAD = 5;  // "Spela båda" börjar så här många sekunder före starten
const SyncPage = {
  number: 2, title: "Hitta starten i båda filmerna", nextStep: 4,
  lead: "Spela filmerna med <b>▶</b>. Pausa vid starten och tryck på <b>Starten är här</b> under båda bilderna.",
  tip: "Klart! Tips: Klicka på bilden. Mellanslag spelar och pausar, ← → en bildruta, Shift + pil en sekund.",
  ready() {
    if (S.hcSync === null && S.llSync === null) return "Tryck på <b>Starten är här</b> under båda bilderna.";
    if (S.hcSync === null) return "Nästan klart! Tryck på <b>Starten är här</b> under headcam-bilden.";
    if (S.llSync === null) return "Nästan klart! Tryck på <b>Starten är här</b> under Livelox-bilden.";
    return null;
  },
  build(root) {
    const onPlay = () => this._showBoth();
    this.hc = new Viewer({src: "hc", step: 1, title: "🎥 Headcam", flip: true, icon: TRI, markText: "Starten är här",
      markedText: "Starten markerad vid {}", onMark: (t) => api("mark", {what: "hc", t}), onPlay});
    this.ll = new Viewer({src: "ll", step: 2, title: "🗺 Livelox", icon: TRI, markText: "Starten är här",
      markedText: "Starten markerad vid {}", onMark: (t) => api("mark", {what: "ll", t}), onPlay});
    root.append(h("div", {class: "row grow fit"}, this.hc.el, this.ll.el));
    // 3. Kontrollera att filmerna går i takt
    this.bothRate = 1; this.both = false; this.checked = false;
    this.rateBtns = {};
    this.checkTxt = h("span");
    this.bothBtn = h("button", {class: "big", onclick: () => this.playBoth()});
    this.check = h("div", {class: "check"},
      this.checkNum = num(3),
      h("div", {class: "txt"}, h("b", {}, "Kontrollera att filmerna går i takt"), this.checkTxt),
      h("div", {class: "rates", role: "group", "aria-label": "Fart"},
        PLAY_RATES.slice(1).map(([r, t]) => this.rateBtns[r] = h("button", {onclick: () => this.setBothRate(r)}, t))),
      this.bothBtn);
    root.append(this.check);
    this.shown = [null, null];
    this._showBoth();
  },
  update() {
    if (this.shown[0] !== S.hc?.names) { this.shown[0] = S.hc?.names; this.hc.setInfo(S.hc, S.hcSync || 0); }
    if (this.shown[1] !== S.ll?.names) { this.shown[1] = S.ll?.names; this.ll.setInfo(S.ll, S.llSync || 0); }
    this.hc.flipInput.checked = S.flip;
    this.hc.setMarked(S.hcSync);
    this.ll.setMarked(S.llSync);
    this._showBoth();
  },
  _canBoth() { return S.hc && S.ll && S.hcSync !== null && S.llSync !== null; },
  playBoth() {
    if (this.both) { this.hc.pause(); this.ll.pause(); return; }
    if (!this._canBoth()) return;
    // Börja lite före starten, men inte före början på någon av filmerna.
    const sp = S.llSpeed || 1;
    let lead = Math.min(SYNC_LEAD, S.hcSync, S.llSync * sp);
    lead = Math.max(0, lead);
    const hcStart = S.hcSync - lead, llStart = llTime(hcStart);
    this.hc.play(hcStart, this.bothRate);
    this.ll.play(Math.max(0, llStart), this.bothRate / sp);
    this.both = true; this.checked = true;
    this._showBoth();
  },
  setBothRate(r) {
    this.bothRate = r;
    if (this.both) {  // fortsätt i den nya farten
      this.hc.play(this.hc.t, r);
      this.ll.play(this.ll.t, r / (S.llSpeed || 1));
    }
    this._showBoth();
  },
  _showBoth() {
    if (!this.bothBtn) return;
    if (this.both && (!this.hc.playing || !this.ll.playing)) {  // en av dem pausades eller tog slut
      this.both = false;
      this.hc.pause(); this.ll.pause();
    }
    const can = !!this._canBoth();
    this.bothBtn.disabled = !can;
    this.bothBtn.textContent = this.both ? "❚❚ Pausa båda" : "▶ Spela båda från starten";
    const sp = S && S.llSpeed > 1 ? ` Livelox spelas ${S.llSpeed} gånger långsammare eftersom du spelade in i ${S.llSpeed}x.` : "";
    this.checkTxt.textContent = !can ? "Markera starten i båda filmerna först. Sedan kan du spela dem samtidigt."
      : "Båda spelas samtidigt, från strax före starten." + sp + " Ser det fel ut? Pausa och tryck på Starten är här igen.";
    for (const [r] of PLAY_RATES.slice(1)) this.rateBtns[r].className = r === this.bothRate ? "on" : "";
    this.check.classList.toggle("off", !can);
    setDone(this.checkNum, this.checked && !this.both);
  },
};

// --- 2b. Synka klockan (bara med fil från klockan) ---
// Kurvan följer valet under videon: pulsen vid Puls, farten vid Höjd och fart. Båda ger
// samma sak: var loppet startar i klockans tid.
function clockKind() {
  const hr = S && S.hr;
  if (!hr || (!visOn("pulse") && !visOn("terrain"))) return null;
  if (visOn("terrain") && !visOn("pulse") && hr.terrain) return "speed";
  return hr.hasPulse ? "pulse" : null;
}
const PulsePage = {
  number: 2, optional: true, nextStep: 3,
  sub: true, tip: "Klart! Tryck på Nästa.",
  get speed() { return clockKind() === "speed"; },
  get kicker() { return this.speed ? "Steg 2 av 5 · Fart" : "Steg 2 av 5 · Puls"; },
  get title() { return this.speed ? "Hitta starten i farten" : "Hitta starten i pulsen"; },
  get navName() { return this.speed ? "⛰️ Synka farten" : "♥ Synka pulsen"; },
  get lead() {
    return "Klockan vet inte var filmen börjar. Dra den lila linjen till där loppet startar. Där brukar " +
      (this.speed ? "farten <b>öka tydligt</b>." : "pulsen <b>stiga brant</b>.");
  },
  active: () => !!clockKind(),
  ready() { return S.hr && S.fitStart === null ? "Dra linjen och tryck på <b>Starten är här</b>." : null; },
  ML: 46, MR: 18, MT: 38, MB: 30,
  build(root) {
    this.range = h("small");
    this.svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    this.graph = h("div", {class: "graph", tabindex: 0, onkeydown: (e) => {
      const d = {ArrowLeft: -1, ArrowRight: 1}[e.key];
      if (d) { this.move(d * (e.shiftKey ? 10 : 1)); e.preventDefault(); }
    }}, this.svg);
    this.graph.addEventListener("pointerdown", (e) => { this.graph.setPointerCapture(e.pointerId); this.graph.focus(); this._drag(e); });
    this.graph.addEventListener("pointermove", (e) => { if (e.buttons) this._drag(e); });
    this.time = h("span", {class: "time"});
    this.bpm = h("span", {class: "pill"});
    this.markBtn = h("button", {class: "big", onclick: () => api("mark", {what: "fit", t: this.t})});
    this.status = h("div", {class: "status"});
    const nudges = [["« 1 min", -60], ["« 10 s", -10], ["‹ 1 s", -1], ["1 s ›", 1], ["10 s »", 10], ["1 min »", 60]];
    const left = h("div", {class: "card"},
      h("h2", {}, this.n1 = num(1), this.icon = h("span"), this.heading = h("span"), this.range),
      this.graph,
      h("div", {class: "timerow"}, this.time, this.bpm),
      h("div", {class: "nudge"}, nudges.map(([t, d]) => h("button", {class: "ghost", onclick: () => this.move(d)}, t))),
      h("div", {class: "btnrow"}, this.n2 = h("span", {class: "num", style: "margin-top:14px"}, 2), this.markBtn),
      this.status);
    this.hcImg = h("img", {alt: ""});
    this.hcTxt = h("p");
    const panel = h("div", {class: "panel"},
      h("div", {class: "box"}, h("h3", {}, "🎥 Starten i din headcam"), h("div", {class: "hcimg"}, this.hcImg), this.hcTxt),
      h("div", {class: "box"}, h("h3", {}, "Inte säker?"),
        h("p", {}, "Det gör inget om det skiljer några sekunder. Du kan kolla i provbiten i steg 4.")));
    root.append(h("div", {class: "row grow"}, left, panel));
    this.hcLoader = new FrameLoader(this.hcImg, "hc");
    this.data = null; this.t = 0;
    new ResizeObserver(() => this.draw()).observe(this.graph);
    this._shownHc = null;
  },
  async update() {
    const hr = S.hr, kind = clockKind();
    if (!hr || !kind) return;
    if (!this.data || this.data.id !== hr.id || this.data.kind !== kind) {
      const r = await fetch(url("/api/sync", {}));
      this.data = await r.json();
      const speed = this.data.kind === "speed";
      this.icon.innerHTML = speed ? "⛰️" : HEART_SVG(16, "#2a2a22");
      this.heading.textContent = speed ? "Din fart från klockan" : "Din puls från klockan";
      this.t = S.fitStart ?? this.data.suggestion;
      this.range.textContent = `${day(hr.start)} · ${clock(hr.start, false)}–${clock(hr.end, false)}`;
      this.draw();
    }
    const key = `${S.hcSync}|${S.flip}`;
    if (this._shownHc !== key && S.hc) {
      this._shownHc = key;
      this.hcTxt.innerHTML = `Du markerade starten vid <b>${fmt(S.hcSync || 0)}</b> i filmen. Klockans kurva ska börja där.`;
      requestAnimationFrame(() => { const [w, hh] = px(this.hcImg.parentNode); this.hcLoader.request(S.hcSync || 0, w, hh); });
    }
    this._labels();
  },
  at(t) {  // pulsen (eller farten) vid tiden t (linjärt), null i glapp
    const d = this.data, f = (t - d.start) / d.step, i = Math.floor(f);
    const a = d.values[i], b = d.values[Math.min(i + 1, d.values.length - 1)];
    if (a === null || a === undefined) return null;
    if (b === null || b === undefined) return a;
    return a + (f - i) * (b - a);
  },
  plot() {
    const r = this.graph.getBoundingClientRect();
    return [this.ML, this.MT, Math.max(10, r.width - this.ML - this.MR), Math.max(10, r.height - this.MT - this.MB), r.width, r.height];
  },
  x(t) { const [x0, , pw] = this.plot(), hr = S.hr; return x0 + (t - hr.start) / Math.max(1, hr.duration) * pw; },
  y(v) { const [, y0, , ph] = this.plot(); return y0 + (this.hi - v) / Math.max(1, this.hi - this.lo) * ph; },
  draw() {
    const hr = S && S.hr, d = this.data, svg = this.svg;
    if (!hr || !d) return;
    const [x0, y0, pw, ph, W, H] = this.plot();
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const speed = d.kind === "speed";
    let out = "";
    const gridLine = (v, label) => {
      const y = this.y(v);
      out += `<line x1="${x0}" x2="${x0 + pw}" y1="${y}" y2="${y}" stroke="#3a3a3a"/>` +
             `<text x="${x0 - 8}" y="${y + 4}" text-anchor="end">${label}</text>`;
    };
    if (speed) {
      // Farten i m/s, uppåt = snabbare. Linjerna märks med min/km som i videon.
      const top = Math.max(...d.values.filter((v) => v !== null), d.fast, 1);
      this.lo = 0; this.hi = top * 1.08;
      for (const pace of [3, 4, 6, 10, 20]) {
        const v = 1000 / (pace * 60);
        if (v < this.hi * 0.97 && v > this.hi * 0.06) gridLine(v, `${pace}:00`);
      }
      out += `<text x="6" y="${y0 - 18}" style="font-size:11px">min/km</text>`;
    } else {
      const lo = hr.min, hi = hr.max, grid = hi - lo < 60 ? 20 : 40;
      this.lo = lo - 8; this.hi = hi + 8;
      for (let v = (Math.floor(this.lo / grid) + 1) * grid; v < this.hi; v += grid) gridLine(v, v);
    }
    const step = hr.duration <= 1800 ? 300 : (hr.duration <= 5400 ? 600 : 1200);
    for (let t = (Math.floor(hr.start / step) + 1) * step; t < hr.end; t += step)
      out += `<text x="${this.x(t)}" y="${y0 + ph + 20}" text-anchor="middle">${clock(t, false)}</text>`;
    // Kurvan; glapp (klockan pausad) bryter linjen.
    if (speed) {
      // Färgad efter farten som i videon: blå = långsamt, röd = snabbt.
      const col = (v) => `hsl(${Math.round(230 * (1 - Math.max(0, Math.min(1, (v - d.slow) / Math.max(0.01, d.fast - d.slow)))))},95%,55%)`;
      for (let i = 0; i < d.values.length - 1; i++) {
        const a = d.values[i], b = d.values[i + 1];
        if (a === null || b === null) continue;
        const t = d.start + i * d.step;
        out += `<line x1="${this.x(t).toFixed(1)}" y1="${this.y(a).toFixed(1)}" x2="${this.x(t + d.step).toFixed(1)}" ` +
               `y2="${this.y(b).toFixed(1)}" stroke="${col((a + b) / 2)}" stroke-width="2.2" stroke-linecap="round"/>`;
      }
    } else {
      let path = "", pen = false;
      d.values.forEach((v, i) => {
        if (v === null) { pen = false; return; }
        const t = d.start + i * d.step;
        path += `${pen ? "L" : "M"}${this.x(t).toFixed(1)} ${this.y(v).toFixed(1)}`;
        pen = true;
      });
      out += `<path d="${path}" fill="none" stroke="#ff5a6a" stroke-width="2" stroke-linejoin="round"/>`;
    }
    const sx = this.x(d.suggestion), sv = this.at(d.suggestion) ?? this.lo;
    // Med farten hoppar kurvan mycket, så texten står längst ner vid handtaget.
    const sy = speed ? y0 + ph - 10 : Math.min(y0 + ph - 10, this.y(sv) + 30);
    const right = sx > x0 + pw - 220;
    out += `<text x="${sx + (right ? -8 : 8)}" y="${sy}" text-anchor="${right ? "end" : "start"}" style="fill:#f2c94c;font-size:13px">↑ Förslag: ${speed ? "farten ökar" : "pulsen stiger"} här</text>`;
    out += `<g id="cursor"></g>`;
    svg.innerHTML = out;
    this._cursor();
  },
  _cursor() {
    const g = this.svg.querySelector("#cursor");
    if (!g) return;
    const [x0, y0, pw, ph] = this.plot(), x = this.x(this.t), tw = 84;
    const lx = x + 6 + tw <= x0 + pw ? Math.max(x + 6, x0) : x - 6 - tw;
    g.innerHTML = `<line x1="${x}" x2="${x}" y1="${y0 - 26}" y2="${y0 + ph + 4}" stroke="#b0127f" stroke-width="3"/>` +
      `<circle cx="${x}" cy="${y0 + ph + 4}" r="8" fill="#fff" stroke="#b0127f" stroke-width="3"/>` +
      `<rect x="${lx}" y="8" width="${tw}" height="24" rx="4" fill="#b0127f"/>` +
      `<text x="${lx + tw / 2}" y="25" text-anchor="middle" style="fill:#fff;font-weight:700;font-size:13px">${clock(this.t)}</text>`;
  },
  _drag(e) {
    if (!S.hr) return;
    const r = this.graph.getBoundingClientRect(), [x0, , pw] = this.plot();
    const f = Math.min(1, Math.max(0, (e.clientX - r.left - x0) / pw));
    this.t = Math.round(S.hr.start + f * S.hr.duration);
    this._cursor(); this._labels();
  },
  move(dt) {
    if (!S.hr) return;
    this.t = Math.min(S.hr.end, Math.max(S.hr.start, this.t + dt));
    this._cursor(); this._labels();
    this.graph.focus();
  },
  _labels() {
    if (!this.data) return;
    this.time.textContent = clock(this.t);
    const v = this.at(this.t);
    if (this.data.kind === "speed") {
      // min/km som i videon; står man nästan still (långsammare än 30 min/km): –
      const sec = v && v >= 1000 / 1800 ? Math.round(1000 / v) : null;
      this.bpm.textContent = "⛰️ " + (sec ? `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")} min/km` : "–");
    } else this.bpm.innerHTML = "♥ " + (v ? `${Math.round(v)} slag/min` : "–");
    if (S.fitStart === null) {
      this.markBtn.className = "big"; this.markBtn.innerHTML = TRI + "<span>Starten är här</span>";
      this.status.textContent = "Inte markerad än";
    } else {
      this.markBtn.className = "big marked"; this.markBtn.textContent = `✓ Starten markerad kl. ${clock(S.fitStart)}`;
      this.status.textContent = "Ändra genom att trycka igen";
    }
    setDone(this.n1, S.fitStart !== null); setDone(this.n2, S.fitStart !== null);
  },
};

// --- 3. Välj slutet ---
const EndPage = {
  number: 3, title: "Var ska videon sluta?", optional: true, nextStep: 2,
  lead: "Dra reglaget till målgången och tryck på <b>Målgång är här</b>. Vill du ha med allt kan du hoppa över steget.",
  tip: "Steget är frivilligt. Du kan trycka på Nästa direkt.",
  ready: () => null,
  build(root) {
    this.v = new Viewer({src: "hc", step: 1, title: "🎥 Hitta målgången", icon: RING, markText: "Målgång är här",
      markedText: "Målgång markerad vid {}", unmarked: "Inte markerad än. Videon tar med hela filmen.",
      onMark: (t) => api("mark", {what: "end", t})});
    this.facts = h("p");
    this.skipT = h("h3"); this.skipP = h("p");
    this.all = h("button", {class: "ghost", style: "margin-top:10px", onclick: () => api("mark", {what: "end", t: null})}, "Ta med hela filmen");
    root.append(h("div", {class: "row grow fit"}, this.v.el, h("div", {class: "panel"},
      h("div", {class: "box"}, h("h3", {}, "Så blir videon"), this.facts),
      h("div", {class: "box"}, this.skipT, this.skipP, this.all))));
    this.shown = null;
  },
  update() {
    const key = `${S.hc?.names}|${S.flip}`;
    if (this.shown !== key) {
      this.shown = key;
      this.v.setInfo(S.hc, S.endTime ?? Math.max(0, S.hc.duration - 30));
    }
    this.v.setMarked(S.endTime);
    this.facts.innerHTML = `Börjar <b>${S.leadIn} s före starten</b><br>` +
      `Slutar <b>${S.endTime === null ? "vid filmens slut" : S.afterFinish + " s efter målgången"}</b><br>` +
      `Längd ungefär <b>${fmtLong(S.videoLength)}</b>`;
    const none = S.endTime === null;
    this.skipT.textContent = none ? "Vill du inte välja slut?" : "Vill du ha med allt?";
    this.skipP.textContent = none ? "Tryck bara på Nästa. Då kommer hela filmen med." : "Då tar videon med hela filmen till slutet.";
    this.all.hidden = none;
  },
};

const CHEERS = [
  "🏃 Medan videon skapas passar det perfekt att träna ett pass till!",
  "🧭 Medan videon skapas hinner du ta en löprunda och hitta alla kontroller igen.",
  "🍫 Medan videon skapas: dags för en kanelbulle, du har förtjänat den!",
  "🗺️ Medan videon skapas kan du rita in ditt vägval på kartan och se var tiden försvann.",
];

// Förloppet när en video skapas (provvideo i steg 4, riktig video i steg 5).
// kinds: vilka sorters skapande panelen visar ("preview", eller "make" och "short" i steg 5).
function renderPanel(kinds) {
  if (!Array.isArray(kinds)) kinds = [kinds];
  const bar = h("i"), prog = h("div", {class: "progress"}, bar);
  const text = h("span"), cancel = h("button", {class: "ghost", onclick: () => api("cancel_render")}, "Avbryt");
  const row = h("div", {class: "rstatus"}, text, cancel);
  const open = h("button", {class: "ghost lg", style: "margin-top:8px", onclick: () => api("open_output")}, "▶ Öppna provvideon");
  // Viloläge (bara i steg 5): datorn hålls vaken, eller så har den ändå sovit en stund.
  const sleep = h("div", {class: "sleepline"}), fun = h("div", {class: "sleepline"});
  const el = h("div", {}, prog, row, sleep, fun, open);
  el.hidden = true;
  return {el, update() {
    const r = S.render, mine = kinds.includes(r.kind), kind = r.kind;
    el.hidden = !mine;
    if (!mine) return;
    prog.hidden = !S.running && !r.ok;
    bar.style.width = `${Math.round(r.progress * 100)}%`;
    text.textContent = S.running && r.text !== "Avbryter…" && r.progress > 0
      ? `${r.text.replace(/….*/, "…")} ${Math.round(r.progress * 100)} %` : r.text;
    // Videon: när den blir klar, räknat på hur fort det går just nu.
    if (kind === "make" && S.running && r.text !== "Avbryter…" && r.left !== null && r.left !== undefined) {
      if (text.textContent.indexOf("…") < 0) text.textContent = r.text.replace(/….*/, "…");
      text.append(" · ", h("b", {class: "eta"}, `Klar ungefär kl. ${clockIn(r.left)}`), ` (${leftText(r.left)})`);
    }
    row.className = "rstatus" + (r.ok === true ? " ok" : (r.ok === false ? " bad" : ""));
    cancel.hidden = !S.running;
    // Provvideo: bara "Klart!" och en knapp (ett långt filnamn bryts annars mitt i ordet).
    if (kind === "preview" && r.ok === true) text.textContent = "✓ Klart! Provvideon öppnas.";
    open.hidden = !(kind === "preview" && r.ok === true && !S.running);
    const mins = Math.round((r.slept || 0) / 60);
    if (kind !== "make") sleep.textContent = "";
    else if (mins >= 1) {
      const m = mins === 1 ? "1 minut" : `${mins} minuter`;
      sleep.textContent = S.running ? `⚠ Datorn sov i ${m}. Videon fortsätter där den var, men blir klar lite senare.`
        : `⚠ Datorn sov i ${m} medan videon skapades.`;
    } else sleep.textContent = S.running && r.awake
      ? "☾ Datorn hålls vaken tills videon är klar. Fäll inte ner locket på en bärbar dator." : "";
    sleep.hidden = !sleep.textContent;
    // En glad uppmaning medan videon skapas (samma under hela videon, en annan nästa gång).
    fun.textContent = kind === "make" && S.running ? CHEERS[r.seq % CHEERS.length] : "";
    fun.hidden = !fun.textContent;
  }};
}

// --- 4. Titta på provbit ---
const PreviewPage = {
  number: 4, title: "Följer kartan med?", nextStep: 3,
  lead: "Dra reglaget och kolla några ställen. Pricken på kartan ska vara där du är i filmen.",
  tip: "Ser det bra ut? Tryck på Nästa. Är kartan helt fel, gå tillbaka till steg 2.",
  ready: () => null,
  build(root) {
    this.hcImg = h("img", {alt: ""}); this.llImg = h("img", {alt: ""});
    // Bakom kartan: en suddig, mörkare kopia som fyller rutan (som i videon).
    this.llBg = h("img", {alt: "", class: "pbg"});
    this.llImg.addEventListener("load", () => { this.llBg.src = this.llImg.src; });
    this.credit = h("div", {class: "credit"}, "Karta: Livelox");
    this.llMsg = h("div", {class: "llmsg"});
    // Puls, placering m.m. ritas i en egen svg per sak, och varje sak har en ruta (#29, #67):
    // klicka för att välja, dra för att flytta, dra i kanter och hörn för att ändra bredd och
    // höjd. Stödlinjerna syns när rutan fastnar mot en kant. Skapas i _vis().
    this.vis = {};
    this.svgLayer = h("div", {class: "vislayer"});
    this.boxLayer = h("div", {class: "vislayer"});
    this.guideX = h("div", {class: "vguide x"}); this.guideY = h("div", {class: "vguide y"});
    this.guideX.hidden = this.guideY.hidden = true;
    this.frame = h("div", {class: "frame"}, this.hcImg, this.llImg, this.svgLayer, this.llMsg, this.credit,
      this.boxLayer, this.guideX, this.guideY);
    this.stage = h("div", {class: "stage"}, this.frame);
    this.range = h("input", {type: "range", min: 0, max: 1, step: "any", oninput: () => {
      paintRange(this.range); this._schedule(); this.moved = true; this.movedKey = this._key; setDone(this.n1, true); }});
    this.time = h("span", {class: "time"});
    this.sync = h("span", {class: "small", style: "margin:0"});
    const nudge = (label, dt) => h("button", {class: "ghost", onclick: () => api("nudge", {dt}).then(() => this.refresh())}, label);
    const left = h("div", {class: "card"},
      h("h2", {}, this.n1 = num(1), "Dra reglaget och kolla några ställen"),
      this.stage, this.range,
      h("div", {class: "timerow"}, this.time,
        h("div", {class: "adj"}, "Kartan ligger efter", nudge("0,2 s", 0.2), nudge("1 s", 1),
          h("span", {style: "margin-left:8px"}, "före"), nudge("0,2 s", -0.2), nudge("1 s", -1))),
      h("div", {class: "timerow"}, h("span"), this.sync));
    this.where = "start";
    this.seg = h("div", {class: "seg"}, [["start", "Starten"], ["end", "Slutet"], ["here", "Här"]].map(([k, t]) =>
      h("button", {"data-k": k, onclick: () => { this.where = k; this._seg(); }}, t)));
    this.prevBtn = h("button", {class: "big", onclick: () => api("preview", {kind: this.where, t: +this.range.value})},
      h("span", {}, "▶ Gör provvideo"));
    this.panel = renderPanel("preview");
    this.lw = h("input", {type: "range", step: 20, oninput: () => { paintRange(this.lw); this._width(); }});
    this.lwTxt = h("div", {class: "small"});
    const panel = h("div", {class: "panel"},
      h("div", {class: "box"}, h("h3", {}, this.n2 = num(2), "Titta på en provbit"),
        h("p", {}, `${S.previewSeconds} sekunder med ljud och rörelse.`), this.seg, this.prevBtn,
        h("div", {class: "small"}, "Öppnas i din vanliga videospelare."), this.panel.el),
      h("div", {class: "box"}, h("h3", {class: "muted"}, "Kartans bredd"), this.lw,
        h("div", {class: "ends"}, h("span", {}, "Större headcam"), h("span", {}, "Större karta")),
        this.lwTxt, h("a", {class: "textlink", onclick: () => { setRange(this.lw, 640); this._width(); }}, "Återställ")),
      this._visPanel());
    root.append(h("div", {class: "row grow fit"}, left, panel));
    this.hcL = new FrameLoader(this.hcImg, "hc", (m) => this._err(m));
    this.llL = new FrameLoader(this.llImg, "ll");
    this.lwMoving = 0;
    new ResizeObserver(() => { this.layout(); this._schedule(200); }).observe(this.stage);
    this._seg();
  },
  // --- Flyttbart fält (#29, skiss C): reglage för bredd och höjd, snabbval och Återställ ---
  _visPanel() {
    const slider = (label, on) => {
      const r = h("input", {type: "range", step: 10, oninput: () => { paintRange(r); on(+r.value); }});
      return [r, h("div", {class: "visrow"}, h("span", {}, label), r)];
    };
    let row1, row2;
    [this.bwR, row1] = slider("Bredd", (w) => { const b = this.curBox(); this.setBox({...b, w, x: Math.min(b.x, 1920 - w)}); });
    [this.bhR, row2] = slider("Höjd", (hh) => { const b = this.curBox(); this.setBox({...b, h: hh, y: Math.min(b.y, 1080 - hh)}); });
    const m = 24;   // marginal mot videons kant
    this.chips = h("div", {class: "vischips"},
      ...[["bottom", "Nertill"], ["tl", "Uppe vänster"], ["tr", "Uppe höger"]].map(([k, t]) =>
        h("button", {"data-k": k, onclick: () => {
          if (k === "bottom") return this.setBox(null);
          const b = this.curBox();
          this.setBox({...b, x: k === "tl" ? m : 1920 - this.width() - b.w - m, y: m});
        }}, t)));
    this.visTitle = h("h3", {class: "muted"});
    // Flera saker (#67): knappar för att välja vilken som reglagen gäller.
    this.things = h("div", {class: "visthings"});
    this.visHint = h("p", {class: "vishint"});
    this.resetAll = h("a", {class: "textlink", onclick: () => { this.localBox = null; api("reset_boxes"); }}, "Återställ alla");
    this.visBox = h("div", {class: "box visbox-panel"}, this.visTitle, this.visHint, this.things,
      row1, row2, this.chips, this.resetAll);
    return this.visBox;
  },
  // Svg och ruta för en sak (skapas första gången den behövs).
  _vis(kind) {
    let v = this.vis[kind];
    if (v) return v;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const el = h("div", {class: "visbox", title: "Klicka för att välja. Dra för att flytta. Dra i en kant eller ett hörn för att ändra storlek."},
      ...["nw", "ne", "sw", "se", "n", "s", "e", "w"].map((d) => h("i", {"data-d": d})),
      h("span", {class: "vistag"}, VIS_NAMES[kind]));
    el.addEventListener("pointerdown", (e) => { this.sel = kind; this._drag(e, kind); });
    this.svgLayer.append(svg); this.boxLayer.append(el);
    v = this.vis[kind] = {svg, el};
    return v;
  },
  curBox(kind = this.kind()) { return this.box(kind) || this.defaultBox(); },
  // Samma regler som layers.Box.clamped: inom bilden och med en bredd som går att rita.
  clampBox(b) {
    const L = S.boxLimits;
    let hh = Math.max(L.minH, Math.min(L.maxH, Math.round(b.h)));
    let w = Math.max(Math.floor(L.minSrcW * hh / L.bandH), Math.min(Math.floor(L.maxSrcW * hh / L.bandH), Math.round(b.w), 1920));
    hh = Math.min(hh, Math.floor(w * L.bandH / L.minSrcW));
    return {x: Math.max(0, Math.min(1920 - w, Math.round(b.x))), y: Math.max(0, Math.min(1080 - hh, Math.round(b.y))), w, h: hh};
  },
  setBox(b, kind = this.kind()) {
    if (!kind) return;
    const box = b ? this.clampBox(b) : null;
    this.localBox = {kind, box};
    this.boxMoving = Date.now();
    this.layout(); this._schedule(150);
    clearTimeout(this._bt);
    this._bt = setTimeout(() => api("set_box", {kind, box}), 150);
  },
  _drag(e, kind) {
    const g = this.geom;
    if (!g || !kind) return;
    e.preventDefault();
    const d = e.target.dataset.d || "move", k = g.W / 1920, b0 = {...this.curBox(kind)};
    const x0 = e.clientX, y0 = e.clientY, el = this._vis(kind).el;
    this.layout();
    el.setPointerCapture(e.pointerId);
    el.classList.add("dragging");
    // Kanter som rutan fastnar mot (Full HD-pixlar): videons kanter, kartans kant och
    // headcam-filmens över- och underkant.
    const hcTop = Math.round(parseFloat(this.hcImg.style.top) / k), hcH = Math.round(parseFloat(this.hcImg.style.height) / k);
    const xs = [0, 1920, Math.round(g.hw / k)], ys = [0, 1080, hcTop, hcTop + hcH];
    const snap = (v, list) => { for (const t of list) if (Math.abs(v - t) < 14) return t; return null; };
    const move = (ev) => {
      const dx = (ev.clientX - x0) / k, dy = (ev.clientY - y0) / k;
      let b = {...b0};
      let gx = null, gy = null;
      if (d === "move") {
        b.x = b0.x + dx; b.y = b0.y + dy;
        const sl = snap(b.x, xs), sr = snap(b.x + b.w, xs), st = snap(b.y, ys), sb = snap(b.y + b.h, ys);
        if (sl !== null) { b.x = sl; gx = sl; } else if (sr !== null) { b.x = sr - b.w; gx = sr; }
        if (st !== null) { b.y = st; gy = st; } else if (sb !== null) { b.y = sb - b.h; gy = sb; }
      } else {
        if (d.includes("e")) b.w = b0.w + dx;
        if (d.includes("w")) { b.w = b0.w - dx; b.x = b0.x + dx; }
        if (d.includes("s")) b.h = b0.h + dy;
        if (d.includes("n")) { b.h = b0.h - dy; b.y = b0.y + dy; }
        // Bredd och höjd ändras var för sig, även i hörnen (#67): då går det att
        // passa in flera saker bredvid varandra.
      }
      this.setBox(b, kind);
      this._guides(gx, gy);
    };
    const up = () => {
      el.classList.remove("dragging");
      el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      this._guides(null, null);
    };
    el.addEventListener("pointermove", move); el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  },
  _guides(gx, gy) {
    const k = this.geom ? this.geom.W / 1920 : 0;
    this.guideX.hidden = gx === null; this.guideY.hidden = gy === null;
    if (gx !== null) this.guideX.style.left = Math.min(gx * k, this.geom.W - 2) + "px";
    if (gy !== null) this.guideY.style.top = Math.min(gy * k, this.geom.H - 2) + "px";
  },
  _visUpdate() {
    const kind = this.kind(), kinds = this.kinds();
    this.visBox.hidden = !kind;
    if (!kind) return;
    const many = kinds.length > 1;
    this.visTitle.textContent = many ? "I videon" : {pulse: "Pulsen", placing: "Placeringen", terrain: "Höjd och fart", clock: "Klockan"}[kind] + " i videon";
    this.visHint.innerHTML = many ? "<b>Klicka</b> på en sak och <b>dra</b> den dit du vill." : "<b>Dra rutan</b> i bilden dit du vill ha den.";
    this.things.hidden = !many;
    const tk = kinds.join("|");
    if (this.things._k !== tk) {
      this.things._k = tk;
      this.things.replaceChildren(...kinds.map((kd) => h("button", {"data-k": kd, onclick: () => { this.sel = kd; this.layout(); }}, VIS_NAMES[kd])));
    }
    for (const c of this.things.children) {
      c.classList.toggle("on", c.dataset.k === kind);
      c.setAttribute("aria-pressed", c.dataset.k === kind ? "true" : "false");
    }
    this.resetAll.hidden = !many && !this.box(kinds[0]);
    const b = this.curBox(), L = S.boxLimits;
    this.bwR.min = Math.floor(L.minSrcW * b.h / L.bandH); this.bwR.max = Math.min(1920, Math.floor(L.maxSrcW * b.h / L.bandH));
    this.bhR.min = L.minH; this.bhR.max = Math.min(L.maxH, Math.floor(b.w * L.bandH / L.minSrcW));
    if (document.activeElement !== this.bwR) setRange(this.bwR, b.w);
    if (document.activeElement !== this.bhR) setRange(this.bhR, b.h);
    const right = 1920 - this.width();
    const on = !this.box() ? "bottom" : b.y <= 30 && b.x <= 30 ? "tl" : b.y <= 30 && b.x + b.w >= right - 30 ? "tr" : "";
    for (const c of this.chips.children) c.classList.toggle("on", c.dataset.k === on);
  },
  _seg() { for (const b of this.seg.children) b.className = b.dataset.k === this.where ? "on" : ""; },
  _err(m) { if (!this._errShown) { this._errShown = true; showModal("Något saknas", `<p>${esc(m)}</p>`, [{text: "OK", primary: true}]); } },
  _width() {
    this.lwMoving = Date.now();
    this.localWidth = +this.lw.value;
    this.layout(); this._schedule(150);
    clearTimeout(this._wt);
    this._wt = setTimeout(() => api("set_width", {width: this.localWidth}), 150);
  },
  width() { return Date.now() - this.lwMoving < 1500 ? this.localWidth : S.liveloxWidth; },
  span() { const start = Math.max(0, S.hcSync - S.leadIn); return [start, S.endTime ?? S.hc.duration]; },
  update() {
    this.lw.min = S.lwMin; this.lw.max = S.lwMax;
    if (Date.now() - this.lwMoving > 1500) setRange(this.lw, S.liveloxWidth);
    const [start, end] = this.span();
    this.range.min = start; this.range.max = Math.max(start + 0.1, end - 0.5);
    const key = `${S.hcSync}|${S.endTime}`;
    if (this._key !== key) {
      this._key = key;
      setRange(this.range, Math.min(end - 0.5, S.hcSync + 30));
      this.refresh();
    }
    const busy = S.running;
    this.prevBtn.disabled = busy;
    this.panel.update();
    setDone(this.n2, S.render.kind === "preview" && S.render.ok === true);
    // Bocken vid reglaget står kvar när sidan byggs om (#39), tills starten eller målet ändras.
    setDone(this.n1, this.moved && this._key === this.movedKey);
    this.layout();
    const pk = `${S.flip}|${S.pulse}|${S.placingOn}|${S.terrainOn}|${S.clockOn}|${S.llSync}|${(S.vis || []).join()}`;
    if (this._pk !== pk) { this._pk = pk; this.refresh(); }
  },
  layout() {
    if (!S || !S.hc) return;
    const r = this.stage.getBoundingClientRect();
    let W = r.width, H = r.height;
    if (W * 9 > H * 16) W = H * 16 / 9; else H = W * 9 / 16;
    const x0 = (r.width - W) / 2, y0 = 0;
    const lw = W * this.width() / S.outW, hw = W - lw;
    // Fältet under headcam, som i videon. Ligger ingen sak där (#29, #67) får headcam hela höjden.
    const hb = this.bandKind() ? H - H * 180 / 1080 : H;
    Object.assign(this.frame.style, {left: x0 + "px", top: y0 + "px", width: W + "px", height: H + "px"});
    // Headcam mitt i höjd men ovanför pulsbandet; kartan i sin kolumn till höger.
    let ih = Math.min(hb, hw * 9 / 16);
    Object.assign(this.hcImg.style, {left: 0, top: Math.min((H - ih) / 2, hb - ih) + "px", width: hw + "px", height: ih + "px", objectFit: "contain"});
    Object.assign(this.llImg.style, {left: hw + "px", top: 0, width: lw + "px", height: H + "px", objectFit: "contain"});
    Object.assign(this.llMsg.style, {left: hw + "px", top: 0, width: lw + "px", height: H + "px"});
    // Källtexten ska rymmas i kartkolumnen (som i videon, där den görs mindre vid behov).
    const ctext = S.placingOn ? "Karta och sträcktider: Livelox" : "Karta: Livelox";
    const cfs = Math.max(6, Math.min(11, lw * 0.9 / (0.55 * ctext.length)));
    Object.assign(this.credit.style, {left: hw + lw / 2 + "px", top: H - 6 - cfs * 1.4 + "px", fontSize: cfs + "px"});
    this.geom = {W, H, hw, lw, hb};
    const kinds = this.kinds(), sel = this.kind(), k = W / 1920;
    for (const kd of kinds) {
      const b = this.curBox(kd), el = this._vis(kd).el;
      el.hidden = false;
      el.classList.toggle("sel", kd === sel);
      el.classList.toggle("tagbelow", b.y < 30);
      Object.assign(el.style, {left: b.x * k + "px", top: b.y * k + "px", width: b.w * k + "px", height: b.h * k + "px"});
    }
    this.frame.classList.toggle("many", kinds.length > 1);
    for (const [kd, v] of Object.entries(this.vis)) if (!kinds.includes(kd)) {
      v.el.hidden = true; v.svg.innerHTML = "";
      if (kd === "placing") this._plKey = null;   // ritas om när den kryssas i igen
    }
    this._visUpdate();
    const fw = S.outW - this.width();
    this.lwTxt.textContent = `Karta ${this.width()} px bred. Headcam-bilden blir ${fw} × ${Math.min(1080, Math.floor(fw * 9 / 16))} i Full HD.`;
    this.drawBand();
  },
  // Det som visas i videon just nu ("pulse", "placing", "terrain", "clock"), i ordningen från
  // steg 1 (#67). Den första ligger i fältet under filmen om den inte är flyttad.
  kinds() {
    const on = {pulse: S.pulse, placing: S.placingOn, terrain: S.terrainOn, clock: S.clockOn};
    return (S.vis || []).filter((k) => on[k]);
  },
  // Den valda saken (som reglagen gäller), eller null.
  kind() {
    const kinds = this.kinds();
    return kinds.includes(this.sel) ? this.sel : kinds[0] || null;
  },
  // Saken som ligger i fältet under filmen, eller null.
  bandKind() { return this.kinds().find((kd) => !this.box(kd)) || null; },
  // Rutan där saken ligger (Full HD-pixlar), eller null = under filmen som förut. Medan man
  // drar gäller den lokala rutan, tills servern har fått den.
  box(k = this.kind()) {
    if (!k) return null;
    if (this.localBox && this.localBox.kind === k && Date.now() - this.boxMoving < 1500) return this.localBox.box;
    return (S.boxes || {})[k] || null;
  },
  defaultBox() { return {x: 0, y: 1080 - 180, w: S.outW - this.width(), h: 180}; },
  // Dukens bredd vid höjden 180, som layers.Box.src_w.
  srcW(b) {
    const L = S.boxLimits;
    return Math.round(Math.min(L.maxSrcW, Math.max(L.minSrcW, b.w * L.bandH / b.h)) / 2) * 2;
  },
  drawBand() {
    // Varje sak ritas i sin svg (#67). Flyttat fält (#29): ritas som vanligt längst ner, lika
    // brett som duken, och skalas och flyttas sedan till rutan (som i videon, se layers.py).
    // Ritfunktionerna läser this.band och this.geom innan de väntar på något, så de byts
    // tillfälligt för varje sak.
    this.credit.textContent = S.placingOn ? "Karta och sträcktider: Livelox" : "Karta: Livelox";
    const g0 = this.geom, all = [];
    for (const kind of this.kinds()) {
      const b = this.box(kind), svg = this._vis(kind).svg;
      this.band = svg;
      if (g0 && b) {
        const k = g0.W / 1920, s = b.h / 180;
        this.geom = {...g0, hw: this.srcW(b) * k};
        Object.assign(svg.style, {transformOrigin: "0 0",
          transform: `translate(${b.x * k}px, ${(b.y - 900 * s) * k}px) scale(${s})`});
      } else svg.style.transform = "";
      try { all.push(this._drawBand(kind)); } finally { this.geom = g0; }
    }
    return Promise.all(all);
  },
  async _drawBand(kind) {
    const g = this.geom, svg = this.band;
    if (!g) return;
    if (kind === "placing") return this.drawPlacing();
    if (kind === "terrain") return this.drawTerrain();
    if (kind === "clock") return this.drawClock();
    if (kind !== "pulse" || !S.pulse) { svg.innerHTML = ""; return; }
    svg.removeAttribute("viewBox");
    if (!this.pdata || this.pdata.id !== S.hr.id) this.pdata = await (await fetch(url("/api/pulse", {}))).json();
    const d = this.pdata, k = g.W / 1920, off = S.fitStart - S.hcSync;
    const at = (t) => PulsePage.at.call({data: d}, t);
    const [g0, g1] = this.span(), tNow = +this.range.value;
    // Pulszoner (#30). Kurvan har samma ruta som höjd och fart (pulse_video.GX …), så att de
    // linjerar när båda visas; ytan under kurvan har zonens färg och en vit linje överst.
    const zb = S.hr.zones, zoneOf = (v) => { for (let z = 0; z < 5; z++) if (v <= zb[z]) return z; return 5; };
    const gx = 200 * k, gw = g.hw - 270 * k, gy0 = (1080 - 180 + 40) * k, gh0 = 124 * k;
    svg.setAttribute("width", g.W); svg.setAttribute("height", g.H);
    if (gw < 20 || g1 <= g0) { svg.innerHTML = ""; return; }
    let lo = Infinity, hi = -Infinity;
    for (let t = g0; t <= g1; t += Math.max(1, (g1 - g0) / 400)) { const v = at(t + off); if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
    if (!isFinite(lo)) { svg.innerHTML = ""; return; }
    lo -= 4; hi += 4;
    if (hi - lo < 40) { const m = (lo + hi) / 2; lo = m - 20; hi = m + 20; }
    const pad = 10 * k, gy = gy0 + pad, gh = gh0 - 2 * pad, n = Math.max(2, Math.floor(gw / 3)), bot = gy0 + gh0;
    let out = "", red = [], grey = [];
    for (let i = 0; i < n; i++) {
      const t = g0 + (g1 - g0) * i / n, t2 = g0 + (g1 - g0) * (i + 1) / n, v = at(t + off), v2 = at(t2 + off);
      if (v === null || v2 === null) continue;
      const x = gx + gw * i / n, x2 = gx + gw * (i + 1) / n + 0.5;
      const y = gy + (hi - v) / (hi - lo) * gh, y2 = gy + (hi - v2) / (hi - lo) * gh, past = t < tNow;
      const fill = past ? (zb ? ZONE_COLORS[zoneOf(v)] : "#ff5a6a") : "#2a2a2a";
      out += `<path d="M${x.toFixed(1)} ${bot}L${x.toFixed(1)} ${y.toFixed(1)}L${x2.toFixed(1)} ${y2.toFixed(1)}L${x2.toFixed(1)} ${bot}Z" fill="${fill}"/>`;
      (past ? red : grey).push([x, y]);
    }
    const line = (pts) => pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join("");
    if (grey.length > 1) out += `<path d="${line(grey)}" fill="none" stroke="#666" stroke-width="${Math.max(1, 2 * k)}"/>`;
    if (red.length > 1) out += `<path d="${line(red)}" fill="none" stroke="#fff" stroke-width="${Math.max(1, 2.2 * k)}"/>`;
    const v = at(tNow + off);
    if (v !== null && tNow >= g0 && tNow <= g1) {
      const hx = gx + gw * (tNow - g0) / (g1 - g0), hy = gy + (hi - v) / (hi - lo) * gh, s = Math.max(10, 40 * k);
      out += `<g transform="translate(${hx - s / 2} ${hy - s / 2}) scale(${s / 24})"><path fill="#e8344e" stroke="#fff" stroke-width="1.5" d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 2.9 4.5 6.6 4.5c2.2 0 3.6 1.2 5.4 3.2 1.8-2 3.2-3.2 5.4-3.2 3.7 0 5.7 3.9 4.2 7.3C19.5 16.4 12 21 12 21z"/></g>`;
    }
    const zNow = zb && v !== null ? zoneOf(v) : null, numCol = zNow === null ? (zb ? ZONE_COLORS[0] : "#ff5a6a") : ZONE_COLORS[zNow];
    const y0 = (1080 - 180) * k;
    out += `<text x="${30 * k}" y="${y0 + 82 * k}" style="fill:${numCol};font-weight:700;font-size:${Math.max(10, 60 * k)}px">${v === null ? "–" : Math.round(v)}</text>`;
    out += `<text x="${32 * k}" y="${y0 + 124 * k}" style="fill:#fff;font-size:${Math.max(8, 22 * k)}px">slag/min</text>`;
    if (zNow !== null) {
      // Skylten och zonens namn under "slag/min", som i videon (pulse_video.CHIP_*, NAME_*).
      out += `<rect x="${32 * k}" y="${y0 + 134 * k}" width="${62 * k}" height="${26 * k}" rx="${7 * k}" fill="${numCol}"/>`;
      out += `<text x="${63 * k}" y="${y0 + 147 * k}" text-anchor="middle" dominant-baseline="central" style="fill:#141414;font-weight:700;font-size:${Math.max(6, 16 * k)}px">${ZONE_CHIPS[zNow]}</text>`;
      out += `<text x="${102 * k}" y="${y0 + 147 * k}" dominant-baseline="central" style="fill:${numCol};stroke:#333;stroke-width:${Math.max(1, 2 * k)}px;paint-order:stroke;font-size:${Math.max(6, 17 * k)}px">${ZONE_NAMES[zNow]}</text>`;
    }
    svg.innerHTML = out;
  },
  drawClock() {
    // Samma mått som i videon (clock_video.py): stoppur och tid till vänster i fältet under
    // filmen. Grå 0:00 före starten, grön och stilla efter målgången.
    const g = this.geom, svg = this.band, k = g.W / 1920, y0 = (1080 - 180) * k;
    svg.removeAttribute("viewBox");
    svg.setAttribute("width", g.W); svg.setAttribute("height", g.H);
    const tNow = +this.range.value, done = S.endTime !== null && tNow >= S.endTime;
    const e = Math.max(0, (done ? S.endTime : tNow) - S.hcSync);
    const before = tNow < S.hcSync, col = before ? "#8a8a8a" : done ? "#38d26b" : "#fff";
    // 41:27 eller 1:02:13, som fmt_clock i clock_video.py
    const n = Math.floor(e), hh = Math.floor(n / 3600), mm = Math.floor(n % 3600 / 60), ss = n % 60;
    const txt = hh ? `${hh}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}` : `${mm}:${String(ss).padStart(2, "0")}`;
    svg.innerHTML =
      `<g transform="translate(${40 * k} ${y0 + 54 * k}) scale(${k})" fill="none" stroke="#a8a8a8" stroke-width="6" stroke-linecap="round">` +
      `<circle cx="38" cy="44" r="28"/><path d="M38 44 L38 26"/><path d="M28 6 L48 6"/><path d="M38 6 L38 15"/></g>` +
      `<g font-family="Segoe UI, DejaVu Sans, sans-serif"><text x="${128 * k}" y="${y0 + 130 * k}" font-size="${96 * k}" font-weight="700" fill="${col}" style="font-variant-numeric:tabular-nums">${txt}</text>` +
      `<text x="${(128 + 54 * txt.length + 22) * k}" y="${y0 + 130 * k}" font-size="${26 * k}" fill="#a8a8a8">${done ? "i mål" : "sedan start"}</text></g>`;
  },
  async drawTerrain() {
    // Samma mått som i videon (terrain_video.py), skalade till förhandsbilden.
    const g = this.geom, svg = this.band;
    svg.removeAttribute("viewBox");
    if (!this.tdata || this.tdata.id !== S.hr.id) this.tdata = await (await fetch(url("/api/terrain", {}))).json();
    const d = this.tdata, k = g.W / 1920, off = S.fitStart - S.hcSync;
    svg.setAttribute("width", g.W); svg.setAttribute("height", g.H);
    const at = (t) => {
      const f = (t - d.start) / d.step, i = Math.floor(f);
      if (!d.alt || i < 0 || i >= d.alt.length - 1 || d.alt[i] === null || d.alt[i + 1] === null) return null;
      const u = f - i;
      return [d.alt[i] + u * (d.alt[i + 1] - d.alt[i]), d.speed[i] + u * (d.speed[i + 1] - d.speed[i])];
    };
    const [g0, g1] = this.span(), tNow = +this.range.value;
    const gx = 200 * k, gw = g.hw - 270 * k, gy = (1080 - 180 + 40) * k, gh = 124 * k, pad = 10 * k;
    if (gw < 20 || g1 <= g0) { svg.innerHTML = ""; return; }
    let aLo = Infinity, aHi = -Infinity; const sp = [];
    for (let t = g0; t <= g1; t += Math.max(1, (g1 - g0) / 600)) {
      const v = at(t + off); if (v === null) continue;
      aLo = Math.min(aLo, v[0]); aHi = Math.max(aHi, v[0]); sp.push(v[1]);
    }
    if (!sp.length) { svg.innerHTML = ""; return; }
    sp.sort((a, b) => a - b);
    let sLo = sp[Math.floor(0.05 * (sp.length - 1))], sHi = sp[Math.floor(0.95 * (sp.length - 1))];
    if (aHi - aLo < 20) { const m = (aHi + aLo) / 2; aLo = m - 10; aHi = m + 10; }
    if (sHi - sLo < 0.3) { sLo -= 0.15; sHi += 0.15; }
    const col = (s) => `hsl(${230 * (1 - Math.max(0, Math.min(1, (s - sLo) / (sHi - sLo))))},95%,55%)`;
    const yOf = (a) => gy + pad + (aHi - a) / (aHi - aLo) * (gh - 2 * pad);
    const n = Math.max(2, Math.floor(gw / 3)), bot = gy + gh;
    let out = "", line = [], grey = [];
    for (let i = 0; i < n; i++) {
      const t = g0 + (g1 - g0) * i / n, t2 = g0 + (g1 - g0) * (i + 1) / n, v = at(t + off), v2 = at(t2 + off);
      if (v === null || v2 === null) continue;
      const x = gx + gw * i / n, x2 = gx + gw * (i + 1) / n + 0.5, y = yOf(v[0]), y2 = yOf(v2[0]);
      const past = t < tNow;
      out += `<path d="M${x.toFixed(1)} ${bot}L${x.toFixed(1)} ${y.toFixed(1)}L${x2.toFixed(1)} ${y2.toFixed(1)}L${x2.toFixed(1)} ${bot}Z" fill="${past ? col(v[1]) : "#2a2a2a"}"/>`;
      (past ? line : grey).push([x, y]);
    }
    const pl = (pts) => pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join("");
    if (grey.length > 1) out += `<path d="${pl(grey)}" fill="none" stroke="#666" stroke-width="${Math.max(1, 2 * k)}"/>`;
    if (line.length > 1) out += `<path d="${pl(line)}" fill="none" stroke="#fff" stroke-width="${Math.max(1, 2.2 * k)}"/>`;
    const v = at(tNow + off);
    const lx = 32 * k, ly = (1080 - 180 + 136) * k, lw = 150 * k;
    let stops = "";
    for (let i = 0; i <= 10; i++) stops += `<stop offset="${i / 10}" stop-color="${col(sLo + (sHi - sLo) * i / 10)}"/>`;
    out += `<defs><linearGradient id="tsk">${stops}</linearGradient></defs>`;
    out += `<rect x="${lx}" y="${ly}" width="${lw}" height="${8 * k}" rx="${4 * k}" fill="url(#tsk)"/>`;
    const fs = (px, min) => Math.max(min, px * k);
    out += `<text x="${lx}" y="${ly + 24 * k}" style="fill:#9aa;font-size:${fs(15, 6)}px">långsamt</text>`;
    out += `<text x="${lx + lw}" y="${ly + 24 * k}" text-anchor="end" style="fill:#9aa;font-size:${fs(15, 6)}px">snabbt</text>`;
    out += `<text x="${32 * k}" y="${(1080 - 180 + 118) * k}" style="fill:#ddd;font-size:${fs(21, 7)}px">min/km</text>`;
    let txt = "–", tc = "#fff";
    if (v !== null && tNow >= g0 && tNow <= g1) {
      const sec = v[1] > 1000 / 1800 ? Math.round(1000 / v[1]) : null;
      if (sec !== null) txt = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
      tc = col(v[1]);
      const f = Math.max(0, Math.min(1, (v[1] - sLo) / (sHi - sLo))), px = lx + f * lw;
      out += `<path d="M${px - 6.5 * k} ${ly - 10 * k}L${px + 6.5 * k} ${ly - 10 * k}L${px} ${ly - 1 * k}Z" fill="#fff"/>`;
      // Löparen (stillbild), fötterna på kurvan.
      const fx = gx + gw * (tNow - g0) / (g1 - g0), fy = yOf(v[0]) + 2 * k, s = 1.125 * k;
      const fig = "M0,-22L5,-12L1,-1M0,-22L-5,-12L-11,-11M0,-22L3,-38M3,-38L-3,-32L3,-30M3,-38L9,-33L14,-36";
      out += `<g transform="translate(${fx.toFixed(1)} ${fy.toFixed(1)}) scale(${s})" fill="none" stroke-linecap="round" stroke-linejoin="round">` +
        `<path d="${fig}" stroke="#000" stroke-width="6.5"/><circle cx="5.5" cy="-45" r="5.6" fill="#000" stroke="none"/>` +
        `<path d="${fig}" stroke="#fff" stroke-width="3.4"/><circle cx="5.5" cy="-45" r="4.2" fill="#fff" stroke="none"/></g>`;
    }
    out += `<text x="${30 * k}" y="${(1080 - 180 + 88) * k}" style="fill:${tc};font-weight:700;font-size:${fs(66, 10)}px">${txt}</text>`;
    svg.innerHTML = out;
  },
  async drawPlacing() {
    const g = this.geom, svg = this.band, t = +this.range.value;
    svg.setAttribute("width", g.W); svg.setAttribute("height", g.H);
    svg.setAttribute("viewBox", "0 0 1920 1080");
    const b = this.box("placing"), bw = b ? this.srcW(b) : 0;
    const key = `${t.toFixed(1)}|${this.width()}|${bw}|${S.placing && S.placing.id}|${S.hcSync}`;
    if (this._plKey === key) return;
    this._plKey = key;
    const r = await (await fetch(url("/api/placing_svg", {t: t.toFixed(2), lw: this.width(), bw}))).json();
    if (this._plKey === key) svg.innerHTML = `<g font-family="Segoe UI, DejaVu Sans, sans-serif">${r.svg || ""}</g>`;
  },
  _schedule(ms = 60) { clearTimeout(this._job); this._job = setTimeout(() => this.refresh(), ms); },
  refresh() {
    if (!S.hc || !S.ll || S.hcSync === null || S.llSync === null || !this.geom) return;
    const t = +this.range.value, [start] = this.span(), g = this.geom, d = window.devicePixelRatio || 1;
    this.time.textContent = `${fmt(t - start)} i videon`;
    this.sync.textContent = `Starten i Livelox: ${fmt(S.llSync)} · Hastighet ${S.llSpeed}x`;
    this.drawBand();
    this.hcL.request(t, g.hw * d, g.hb * d);
    const lt = llTime(t);
    if (lt < 0) {
      this.llImg.hidden = true;
      this.llMsg.textContent = "(Livelox-inspelningen har inte börjat)";
      return;
    }
    this.llMsg.textContent = "";
    this.llL.request(lt, g.lw * d, g.H * d);
  },
};

// --- 5. Skapa videon (Full HD, 4K eller Reels för mobilen, skiss A från UX-designern) ---

// En liten mobil som visar hur den korta videon ser ut vid tiden t: headcam i helbild och
// kartan som ett genomskinligt lager uppe till höger (skiss D2, #56).
function makePhone() {
  const hcImg = h("img", {alt: ""}), llImg = h("img", {alt: ""});
  const lbl = h("span", {class: "plbl"}), bar = h("i");
  // Kartan: "multiply" gör det vita genomskinligt (som colorkey i videon), slöjan bakom är svagt vit.
  const llBox = h("div", {class: "pll"}, h("i", {class: "pveil"}), llImg);
  // Rutan får kartans egna proportioner, högst 700 x 874 av 1080 x 1920 (som map_size i videon).
  llImg.addEventListener("load", () => {
    const iw = llImg.naturalWidth || 16, ih = llImg.naturalHeight || 9, k = Math.min(700 / iw, 874 / ih);
    llBox.style.width = `${100 * iw * k / 1080}%`;
    llBox.style.height = `${100 * ih * k / 1920}%`;
  });
  const el = h("div", {class: "phone"},
    h("div", {class: "phc"}, hcImg), llBox, lbl,
    h("div", {class: "pbot"}, h("span", {class: "pcred"}, "Karta: Livelox"), h("div", {class: "pbar"}, bar)));
  const hcL = new FrameLoader(hcImg, "hc"), llL = new FrameLoader(llImg, "ll");
  return {el, draw(t) {
    if (!S || !S.hc || !el.isConnected) return;
    const d = window.devicePixelRatio || 1;
    const r1 = el.getBoundingClientRect(), r2 = llBox.getBoundingClientRect();
    // Större bilder än rutan: webbläsaren skalar ner mjukt (en liten bild direkt från ffmpeg
    // blir pixlig, särskilt kartan). Headcam hämtas liggande och beskärs till stående av CSS.
    const big = (w, hh) => [Math.min(1920, Math.max(320, w * d * 3)), Math.min(1080, Math.max(320, hh * d * 3))];
    hcL.request(t, ...big(r1.height * 16 / 9, r1.height));
    const lt = S.ll ? llTime(t) : -1;
    llBox.style.visibility = lt < 0 ? "hidden" : "";
    if (lt >= 0 && S.ll) llL.request(Math.min(lt, S.ll.duration - 0.1), ...big(r2.width, r2.height));
    const cl = S.short.clips, i = clipAt(t);
    // Videon har ingen skylt; i förhandsbilden syns bara "Inte med" när tiden är utanför bitarna.
    lbl.textContent = i >= 0 ? "" : "Inte med";
    lbl.className = "plbl" + (i >= 0 ? " hid" : " off");
    let before = 0;
    for (let j = 0; j < cl.length && (i < 0 || j < i); j++) if (cl[j].start + cl[j].length <= t) before += cl[j].length;
    if (i >= 0) before += t - cl[i].start;
    bar.style.width = `${S.short.total ? Math.min(100, 100 * before / S.short.total) : 0}%`;
  }};
}

// Vilken bit i den korta videon tiden t ligger i (bitens nummer), annars -1.
function clipAt(t) { return (S.short.clips || []).findIndex((c) => t >= c.start && t < c.start + c.length); }

// Bitarna som streck på en mörk tidslinje från början till slutet av filmen.
function clipStrip(el, t, onClick) {
  const dur = S.hc.duration;
  el.innerHTML = "";
  S.short.clips.forEach((c, i) => el.append(h("span", {class: "clip" + (t !== null && clipAt(t) === i ? " on" : ""),
    style: `left:${100 * c.start / dur}%;width:max(6px,${100 * c.length / dur}%)`, title: c.label,
    onclick: onClick ? () => onClick(c) : null})));
  if (t !== null) el.append(h("span", {class: "cur", style: `left:${100 * t / dur}%`}));
}
function stripMarks(el) {
  const dur = S.hc.duration, end = S.endTime === null ? dur : S.endTime;
  el.innerHTML = "";
  el.append(h("span", {style: `left:${100 * (S.hcSync || 0) / dur}%`}, "▲ Start"),
    h("span", {class: "end", style: `left:${100 * end / dur}%`}, "Mål ▲"));
}

const CHOICES = [
  {q: 1, name: "Full HD", text: "YouTube · hela loppet", icon: "land"},
  {q: 2, name: "4K", text: "Skarpast · hela loppet", icon: "land"},
  {q: 3, name: "Reels för mobilen", text: "Stående · ca 1 minut", icon: "port"},
];

const CreatePage = {
  number: 5, title: "Skapa videon", nextStep: 0, tip: "Allt är klart. Tryck på <b>Skapa videon</b>.",
  lead: "Välj vilken sorts video du vill ha och tryck på den stora knappen. Ett långt lopp tar en stund.",
  ready: () => null,
  build(root) {
    this.sum = h("div", {class: "card summary"});
    this.choices = CHOICES.map((c) => {
      const sub = h("span");
      const el = h("button", {class: "choice fmt", onclick: () => api("set_quality", {q: c.q})},
        h("span", {class: `fico ${c.icon}`}), h("div", {}, h("b", {}, c.name), sub), h("span", {class: "radio"}));
      return {...c, el, sub};
    });
    // 4K: två val under kortet (skiss A, #64): kamerans bildfrekvens eller halva (snabbare).
    const fpsOpt = (fast) => {
      const t = h("span");
      const el = h("button", {class: "fopt", role: "radio", onclick: () => api("set_fast", {on: fast})},
        h("span", {class: "radio"}), h("div", {}, h("b", {}, fast ? "Snabbare" : "Mjukast"), t));
      return {el, t};
    };
    this.fpsSmooth = fpsOpt(false); this.fpsFast = fpsOpt(true);
    this.fastNote = h("div", {class: "fpsnote"}, "Snabbare: rörelserna blir lite mindre mjuka och filen mindre.");
    this.more = h("div", {class: "fps4k", role: "radiogroup", "aria-label": "Bilder per sekund i 4K"}, this.fpsSmooth.el, this.fpsFast.el, this.fastNote);
    // Reels: bitarna som är med (förslaget), och en knapp för att ändra dem.
    this.phone = makePhone();
    this.strip = h("div", {class: "cliptl"}); this.marks = h("div", {class: "tlmarks"});
    this.bitInfo = h("div", {class: "bitinfo"});
    this.editBtn = h("button", {class: "ghost lg", onclick: () => ShortPicker.open()}, "✎ Ändra bitar…");
    this.bits = h("div", {},
      h("div", {class: "label"}, this.nBits = num(2), "Bitar i den korta videon"),
      h("div", {class: "bitbox"}, this.phone.el, h("div", {class: "bitstrip"}, this.strip, this.marks),
        this.bitInfo, this.editBtn));
    // Avancerade val (#83): välj delar av loppet i Full HD och 4K. Hopfällt som standard.
    this.advOpen = false;
    this.advToggle = h("button", {class: "advtog", "aria-expanded": "false", onclick: () => { this.advOpen = !this.advOpen; this.update(); }});
    this.advText = h("div", {class: "tx"});
    this.advMini = h("div", {class: "cliptl mini"});
    this.advBtn = h("button", {class: "ghost lg", onclick: () => PartsPicker.open()});
    this.advAll = h("a", {href: "#", class: "textlink", onclick: (e) => { e.preventDefault(); api("parts_reset"); }}, "Ta med hela loppet igen");
    this.advCard = h("div", {class: "advcard"}, h("div", {class: "tx2"}, this.advText, this.advMini, this.advAll), this.advBtn);
    this.adv = h("div", {class: "adv"}, this.advToggle, this.advCard);
    this.path = h("input", {type: "text", spellcheck: "false",
      onchange: () => api("set_output", {path: this.path.value, short: S.quality === 3})});
    this.makeBtn = h("button", {class: "big", onclick: () => api("make", {path: this.path.value})}, "🎬 Skapa videon");
    this.panel = renderPanel(["make", "short"]);
    this.done = h("div", {class: "donebtns"},
      h("button", {class: "big", onclick: () => api("open_output")}, "▶ Titta på videon"),
      h("button", {class: "big second", onclick: () => api("open_output", {folder: true})}, "Öppna mappen"));
    // YouTube-kapitel (skiss A): syns när videon är klar.
    this.kapText = h("textarea", {class: "kaptext", readonly: true, spellcheck: "false", "aria-label": "Kapitlen"});
    this.kapCount = h("span", {class: "kapcount"});
    this.copyBtn = h("button", {class: "big", onclick: () => this.copyChapters()}, "📋 Kopiera kapitlen");
    this.kapFile = h("div", {class: "small"});
    this.kapReady = h("div", {class: "kapbox"}, this.kapText, h("div", {class: "kapright"},
      h("div", {}, "Varje kapitel börjar 5 sekunder innan du når kontrollen. Tiderna kommer från dina sträcktider."),
      h("div", {class: "steprow"}, this.nCopy = num(5), this.copyBtn),
      h("div", {class: "steprow"}, this.nPaste = num(6), h("span", {}, "Klistra in texten i ", h("b", {}, "Beskrivning"), " när du laddar upp videon på YouTube.")),
      this.kapFile));
    this.kapWhy = h("div");
    this.kapPasteBtn = h("button", {class: "ghost lg", onclick: () => ChapterSplits.open()}, "Klistra in sträcktider…");
    this.kapMissing = h("div", {class: "kapbox"}, h("div", {class: "kapright"}, this.kapWhy,
      this.kapPasteRow = h("div", {class: "steprow"}, this.nKapPaste = num(5), this.kapPasteBtn),
      h("div", {class: "small"}, "Det ändrar inte videon du redan har gjort.")));
    this.kap = h("div", {class: "kapitel"},
      h("div", {class: "label"}, this.nKap = num(4), "Kapitel till YouTube", this.kapCount),
      this.kapReady, this.kapMissing);
    this.copied = false;
    root.append(this.sum,
      h("div", {class: "label"}, this.n1 = num(1), "Välj sorts video"),
      h("div", {class: "choices"}, this.choices.map((c) => c.el)),
      this.more, this.adv, this.bits,
      h("div", {class: "label"}, this.nSave = num(2), "Kontrollera var videon sparas"),
      h("div", {class: "saverow"}, this.path,
        h("button", {class: "ghost lg", onclick: () => api("pick_output", {short: S.quality === 3})}, "Ändra…")),
      h("div", {class: "makerow"}, this.nMake = num(3), this.makeBtn),
      this.panel.el, this.done, this.kap);
    this.phoneKey = null;
  },
  async copyChapters() {
    const text = this.kapText.value;
    try {
      await navigator.clipboard.writeText(text);
    } catch (e) {
      // Reserv om urklippet inte går att nå direkt: markera texten och kopiera.
      this.kapText.focus(); this.kapText.select();
      document.execCommand("copy");
    }
    api("save_chapters");
    this.copied = true;
    this.copyBtn.textContent = "✓ Kopierat!";
    clearTimeout(this._ct);
    this._ct = setTimeout(() => { this.copyBtn.textContent = "📋 Kopiera kapitlen"; }, 3000);
    this.update();
  },
  show() { api("bench"); api("short_show"); },
  update() {
    const reels = S.quality === 3, sh = S.short;
    const vals = [["Start i headcam", fmt(S.hcSync)], ["Start i Livelox", fmt(S.llSync)],
      ["Hastighet i Livelox", `${S.llSpeed}x`],
      ["Målgång", S.endTime === null ? "Hela filmen" : fmt(S.endTime)],
      ["Längd", reels ? `${Math.round(sh.total)} s` : "ca " + fmtLong(S.videoLength)]];
    if (S.flip) vals.push(["Headcam", "Vänd 180°"]);
    if (!reels && S.parts.on) vals.push(["Delar", `${S.parts.items.length} st`]);
    // Det som är valt i videon (#67), i ordningen från steg 1.
    const on = {pulse: S.pulse, placing: S.placingOn, terrain: S.terrainOn, clock: S.clockOn};
    const shownVis = (S.vis || []).filter((k) => on[k]).map((k) => VIS_NAMES[k]);
    if (shownVis.length) vals.push(["I videon", shownVis.join(", ")]);
    // I den korta videon ligger det som är valt ovanpå filmen nertill (#57, #67).
    this.sum.innerHTML = (reels ? vals.filter((v, i) => i < 4 || v[0] === "I videon") : vals).map(([l, v]) => `<div>${l}<b>${esc(v)}</b></div>`).join("");
    const fast = S.fast4k && S.canFast;
    for (const c of this.choices) {
      c.el.className = "choice fmt" + (S.quality === c.q ? " on" : "");
      c.el.disabled = S.running;
      const est = c.q === 3 ? sh.estimate : S.estimates[c.q === 1 ? "1" : (fast ? "2f" : "2")];
      // Raden bryts bara vid "·", aldrig mitt i "hela loppet" eller "ca 2 min" (#31).
      const nb = (t) => `<span class="nw">${esc(t)}</span>`;
      const text = c.q !== 3 && S.parts.on ? c.text.replace("hela loppet", "valda delar") : c.text;
      c.sub.innerHTML = text.split(" · ").map(nb).join(" · ") + "<br>" +
        (est ? nb(`tar ${fmtEstimate(est)}`) : (S.benchRunning ? "beräknar tid…" : "&nbsp;"));
    }
    this.more.hidden = !(S.quality === 2 && S.canFast);
    const e2 = S.estimates["2"], e2f = S.estimates["2f"];
    // Tiden bryts aldrig mitt i ("tar ca / 25 min"), bara vid "·" (som i korten, #31).
    const nb = (t) => `<span class="nw">${esc(t)}</span>`;
    const tid = (e) => e ? " · " + nb(`tar ${fmtEstimate(e)}`) : "";
    this.fpsSmooth.t.innerHTML = nb(`${S.fpsCam || 60} bilder per sekund`) + tid(e2);
    this.fpsFast.t.innerHTML = nb(`${S.fpsFast || 30} bilder per sekund`) + tid(e2f);
    for (const [o, on] of [[this.fpsSmooth, !S.fast4k], [this.fpsFast, !!S.fast4k]]) {
      o.el.className = "fopt" + (on ? " on" : "");
      o.el.setAttribute("aria-checked", on ? "true" : "false");
      o.el.disabled = S.running;
    }
    // Avancerade val: delar av loppet (bara Full HD och 4K).
    const P = S.parts;
    this.adv.hidden = reels;
    const open = this.advOpen || P.on;
    this.advToggle.innerHTML = `<span class="tri2">${open ? "▾" : "▸"}</span> <b>Avancerade val</b>` + (open ? "" : " · välj delar av loppet");
    this.advToggle.setAttribute("aria-expanded", open ? "true" : "false");
    this.advCard.hidden = !open;
    this.advBtn.textContent = P.on ? "✎ Ändra delar…" : "✎ Välj delar…";
    this.advBtn.disabled = S.running;
    this.advAll.hidden = !P.on || S.running;
    this.advText.innerHTML = P.on
      ? `<b>${P.items.length === 1 ? "1 del" : P.items.length + " delar"} · ${fmtLong(P.total)}</b> av ${fmtLong(P.whole)}<br><span class="bitwhy">Du har valt delarna själv. Resten av loppet tas inte med.</span>`
      : `<b>Delar av loppet</b> <span class="opt">Valfritt</span><br>Nu tas <b>hela loppet</b> med. Vill du bara ha vissa delar kan du välja dem själv.`;
    this.advMini.hidden = !P.on || !S.hc;
    if (P.on && S.hc) {
      this.advMini.innerHTML = "";
      P.items.forEach((c) => this.advMini.append(h("span", {class: "clip", style: `left:${100 * c.start / S.hc.duration}%;width:max(4px,${100 * c.length / S.hc.duration}%)`})));
    }
    // Reels: steget "Bitar" kommer in som nummer 2, och de andra flyttar ett steg.
    this.bits.hidden = !reels;
    this.nSave.textContent = reels ? 3 : 2;
    this.nMake.textContent = reels ? 4 : 3;
    if (reels && S.hc) {
      const cl = sh.clips;
      clipStrip(this.strip, null);
      stripMarks(this.marks);
      this.bitInfo.innerHTML = cl.length
        ? `<b>${cl.length === 1 ? "1 bit" : cl.length + " bitar"} · ${Math.round(sh.total)} s</b> av högst ${sh.max} s<br>` +
          `<span class="bitwhy">${sh.suggested ? "Vi har valt start, några kontroller och målgång." : "Du har valt bitarna själv."}</span>`
        : "<b>Inga bitar än.</b><br>Tryck på Ändra bitar och välj några.";
      this.editBtn.disabled = S.running;
      // Mobilen visar en stund in i första biten (den ändras bara när bitarna ändras).
      const t = cl.length ? cl[0].start + Math.min(2, cl[0].length / 2) : (S.hcSync || 0);
      const key = `${t}|${S.flip}|${JSON.stringify(cl)}`;
      if (this.phoneKey !== key) { this.phoneKey = key; requestAnimationFrame(() => this.phone.draw(t)); }
    }
    const out = reels ? sh.output : S.output;
    if (document.activeElement !== this.path) this.path.value = out;
    // Utan sökväg vet man inte var videon hamnar: knappen är grå tills den är vald.
    this.makeBtn.disabled = S.running || (reels && !sh.clips.length) || !(out || "").trim();
    // Klar gäller bara den sorts video som är vald nu (byter man sort börjar man om).
    // Klar gäller bara den sorts video som är vald nu (Full HD, 4K eller Reels, #31).
    const sameKind = S.render.kind === (reels ? "short" : "make") && S.render.quality === S.quality;
    const finished = sameKind && S.render.ok === true && !S.running;
    // När videon är klar är "Titta på videon" huvudknappen och Skapa videon tonas ner.
    this.makeBtn.className = finished ? "big second" : "big";
    this.done.hidden = !finished;
    for (const n of [this.n1, this.nBits, this.nSave, this.nMake]) setDone(n, finished);
    // Kapitel till YouTube: bara för hela loppet (Full HD eller 4K), när videon är klar.
    const kap = S.chapters;
    const wasHidden = this.kap.hidden;
    this.kap.hidden = !(finished && !reels && kap);
    // Precis när videon blev klar: rulla så att kapitlen syns (de hamnar längst ned).
    if (wasHidden && !this.kap.hidden && this._kapSeq !== S.render.seq) {
      this._kapSeq = S.render.seq;
      requestAnimationFrame(() => this.kap.scrollIntoView({block: "nearest", behavior: "smooth"}));
    }
    if (!this.kap.hidden) {
      const ready = !kap.missing;
      this.kapReady.hidden = !ready;
      this.kapMissing.hidden = ready;
      this.kapCount.textContent = ready ? ` · ${kap.count} kapitel, ett per kontroll` : "";
      if (ready) {
        if (this.kapText.value !== kap.text) this.kapText.value = kap.text;
        this.kapFile.textContent = `Texten finns också i filen ${kap.file} bredvid videon.`;
      } else if (kap.missing === "parts") {
        this.kapWhy.textContent = "Kapitel görs bara för hela loppet. Den här videon består av delar, så tiderna skulle inte stämma.";
      } else if (kap.missing === "few") {
        this.kapWhy.textContent = "Loppet blir för kort för kapitel. YouTube vill ha minst tre kapitel som är minst 10 sekunder långa.";
      } else {
        this.kapWhy.textContent = kap.missing === "me"
          ? "Vill du ha ett kapitel för varje kontroll på YouTube? Välj vem du är i sträcktiderna."
          : "Vill du ha ett kapitel för varje kontroll på YouTube? Då behöver programmet dina sträcktider från Livelox.";
        this.kapPasteBtn.textContent = kap.missing === "me" ? "Välj vem du är…" : "Klistra in sträcktider…";
      }
      this.kapPasteRow.hidden = kap.missing === "few" || kap.missing === "parts";
      setDone(this.nKap, ready);
      setDone(this.nCopy, ready && this.copied);
      setDone(this.nPaste, false);
    }
    this.panel.update();
    // Förloppet och "✓ Klart" från en annan sorts video döljs när man byter sort.
    if (!S.running && !sameKind) this.panel.el.hidden = true;
  },
  hint() {
    if (S.running) return S.render.kind === "short" ? "Den korta videon skapas. Vänta tills den är klar."
      : "Videon skapas. Vänta tills den är klar.";
    if (!((S.quality === 3 ? S.short.output : S.output) || "").trim())
      return "Välj var videon ska sparas. Tryck på <b>Ändra…</b>";
    if (S.render.ok !== true || S.render.quality !== S.quality) return null;
    if (S.render.kind === "make") return "Videon är klar! Vill du också ha en kort video för mobilen? Välj <b>Reels för mobilen</b> och tryck på <b>Skapa videon</b> igen.";
    if (S.render.kind === "short") return "Den korta videon är klar! Skicka den till mobilen och ladda upp den.";
    return null;
  },
};

// Sträcktider till kapitlen, när man inte har valt Placering under videon. Samma inklistring
// och "Vem är du?" som på placeringssidan, i en ruta ovanpå steg 5.
const ChapterSplits = {
  open() {
    showModal("Sträcktider för kapitlen", "", [{text: "Klar", primary: true}]);
    const body = $("m-body");
    const send = () => { clearTimeout(this._tt); this._tt = setTimeout(() => api("set_splits", {text: this.ta.value}), 250); };
    this.ta = h("textarea", {class: "paste", spellcheck: "false", placeholder: "Klistra in här\n(Ctrl + V)", oninput: send});
    this.ok = h("div", {class: "okline"});
    this.sel = h("select", {class: "mesel", onchange: () => api("set_me", {name: this.sel.value})});
    this.n1 = num(1); this.n2 = num(2);
    body.append(
      h("p", {}, "Programmet tar tiderna vid varje kontroll från sträcktiderna. De sparas bara här på din dator."),
      h("div", {class: "label"}, this.n1, "Klistra in sträcktiderna från Livelox"),
      this.ta, this.ok,
      h("a", {class: "link", onclick: () => { hideModal(); splitsHelp(); }}, "Hur kopierar jag sträcktiderna från Livelox?"),
      h("div", {class: "label"}, this.n2, "Vem är du?"), this.sel);
    body.classList.add("kapsplits");
    this._key = null;
    this.update();
  },
  update() {
    if (!this.ta || !this.ta.isConnected) return;
    const pl = S.placing || {runners: [], text: ""};
    if (document.activeElement !== this.ta && this.ta.value !== pl.text) this.ta.value = pl.text;
    this.ta.classList.toggle("empty", !this.ta.value);
    const has = pl.runners.length > 0;
    this.ok.className = "okline" + (has || !this.ta.value.trim() ? "" : " err");
    this.ok.textContent = has ? `✓ ${pl.summary.runners} löpare och ${pl.summary.controls} kontroller hittade`
      : (this.ta.value.trim() ? "⚠ Hittade inga sträcktider. Klicka på Table och sedan på kopieringsknappen i Livelox." : "");
    this.ok.hidden = !this.ok.textContent;
    this.sel.disabled = !has;
    const key = `${pl.id}|${pl.me}`;
    if (this._key !== key) {
      this._key = key;
      this.sel.innerHTML = "";
      this.sel.append(h("option", {value: "", disabled: true, selected: !pl.me}, "Välj ditt namn"));
      pl.runners.forEach((r) => {
        if (!r.selectable) return;
        this.sel.append(h("option", {value: r.name, selected: r.name === pl.me},
          `${r.place ? r.place + "  " : ""}${r.name}${r.club ? " · " + r.club : ""}`));
      });
    }
    setDone(this.n1, has); setDone(this.n2, has && !!pl.me);
  },
};

// Ändra bitarna i den korta videon (en stor ruta över steg 5, förslag B från PR 21).
// Användaren bläddrar i loppet och väljer bitar. Ett förval (start, kontroller, målgång)
// görs första gången. Bitarna blir en stående video (9:16) på högst 1 minut.
const ShortPicker = {
  isOpen: false,
  open() {
    if (S.running || !S.hc) return;
    const root = h("div", {class: "pickbody"});
    this.el = h("div", {class: "picker", role: "dialog", "aria-modal": "true"},
      h("div", {class: "pickwin"},
        h("div", {class: "pickhead"}, h("div", {},
          h("h2", {}, "Bitar i den korta videon"),
          h("p", {class: "lead"}, "Spela eller bläddra i loppet och tryck på ", h("b", {}, "Ta med den här biten"), ". Ta bort bitar med ✕."))),
        root));
    document.body.append(this.el);
    this.isOpen = true;
    this.build(root);
    api("short_show");
    refresh();
  },
  close() {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.v._stopPlay && this.v._stopPlay();
    this.el.remove();
    refresh();
  },
  build(root) {
    this.v = new Viewer({src: "hc", step: 1, title: "🎥 Titta igenom loppet och välj bitar", icon: "＋",
      markText: "Ta med den här biten", markedText: "", onMark: (t) => api("short_add", {t}),
      // Under uppspelning följer telefonbilden och tidslinjen med (ungefär en gång per sekund, #83).
      onTime: () => {
        const now = performance.now();
        if (now - (this._lastDraw || 0) < 800) return;
        this._lastDraw = now;
        this.phone.draw(this.v.t); this.drawTimeline();
      }});
    const seek = this.v.seek.bind(this.v);
    this.v.seek = (t, fromRange) => { seek(t, fromRange); this.phone.draw(this.v.t); this.drawTimeline(); };
    // Tidslinje med bitarna (klicka på en bit för att hoppa dit).
    this.tl = h("div", {class: "cliptl", title: "Dina bitar. Klicka för att titta på en bit."});
    this.tlMarks = h("div", {class: "tlmarks"});
    this.v.range.after(this.tl, this.tlMarks);
    this.v.status.remove();
    // Höger: dina bitar och hur den korta videon blir.
    this.meter = h("small");
    this.list = h("div", {class: "cliplist", onscroll: () => this.moreHint()});
    this.more = h("div", {class: "listmore"}, "▾ Fler bitar, rulla i listan");
    this.reset = h("a", {href: "#", class: "textlink", onclick: (e) => { e.preventDefault(); api("short_reset"); }}, "Börja om med förslaget");
    this.phone = makePhone();
    this.ok = h("button", {class: "big", onclick: () => this.close()}, "✓ Klar");
    root.append(h("div", {class: "row grow fit"}, this.v.el, h("div", {class: "panel shortpanel"},
      h("div", {class: "box clipbox"}, h("h3", {}, this.n2 = num(2), "Dina bitar", this.meter), this.list, this.more, this.reset),
      h("div", {class: "box"}, h("h3", {}, this.n3 = num(3), "Så blir den"),
        h("div", {class: "makebox"}, this.phone.el, h("div", {class: "makeright"}, this.ok,
          h("div", {class: "small"}, "Sedan trycker du på ", h("b", {}, "Skapa videon"), ".")))))));
    this.shown = null; this.listKey = null;
  },
  // Visa att listan går att rulla när alla bitar inte syns.
  moreHint() {
    const l = this.list;
    this.more.hidden = !(l.scrollHeight > l.clientHeight + 2 && l.scrollTop + l.clientHeight < l.scrollHeight - 4);
  },
  drawTimeline() {
    if (!S || !S.hc) return;
    clipStrip(this.tl, this.v.t, (c) => this.v.seek(c.start + 0.1));
    stripMarks(this.tlMarks);
  },
  update() {
    if (!this.isOpen) return;
    const sh = S.short, cl = sh.clips;
    const key = `${S.hc?.names}|${S.flip}`;
    if (this.shown !== key) {
      this.shown = key;
      this.v.setInfo(S.hc, cl.length ? cl[0].start + 0.1 : (S.hcSync || 0));
    }
    this.v.setMarked(null);
    const full = sh.total > sh.max - 2 || cl.length >= sh.maxClips;
    this.v.markBtn.disabled = S.running;
    this.v.markBtn.title = full ? "Den korta videon är full. Ta bort en bit först." : "";
    const secs = Math.round(sh.total);
    this.meter.innerHTML = `<b>${secs} s</b> av högst ${sh.max} s`;
    this.meter.className = "meter" + (secs > sh.max ? " over" : "");
    const lkey = JSON.stringify(cl) + S.running;
    if (this.listKey !== lkey) {
      this.listKey = lkey;
      this.list.innerHTML = "";
      if (!cl.length) this.list.append(h("p", {class: "small"}, "Inga bitar än. Bläddra i filmen och tryck på Ta med den här biten."));
      cl.forEach((c, i) => this.list.append(h("div", {class: "cl"},
        h("span", {class: "t"}, c.name === "Start" ? "0:00" : fmtRace(Math.max(0, Math.round(c.raceMid)))),
        h("span", {class: "n"}, c.name || "Bit ur loppet"),
        h("button", {class: "x", title: "Titta på biten", onclick: () => this.v.seek(c.start + 0.1)}, "▶ Titta"),
        h("button", {class: "x", title: "Ta bort biten", disabled: S.running, onclick: () => api("short_remove", {i})}, "✕"))));
      this.drawTimeline();
      this.phone.draw(this.v.t);
      requestAnimationFrame(() => this.moreHint());
    }
    this.reset.hidden = S.running;
    setDone(this.n2, cl.length > 0);
  },
};

// Välj delar av loppet till Full HD och 4K (#83, skiss A): Börja här / Sluta här medan man
// spelar eller bläddrar. Ligger under "Avancerade val" i steg 5. Utan delar tas hela loppet med.
const PartsPicker = {
  isOpen: false, pending: null,
  open() {
    if (S.running || !S.hc) return;
    this.pending = null;
    const root = h("div", {class: "pickbody"});
    this.el = h("div", {class: "picker", role: "dialog", "aria-modal": "true"},
      h("div", {class: "pickwin"},
        h("div", {class: "pickhead"}, h("div", {},
          h("h2", {}, "Delar av loppet"),
          h("p", {class: "lead"}, "Spela eller bläddra i loppet. Tryck på ", h("b", {}, "Börja här"),
            " där en del ska börja och på ", h("b", {}, "Sluta här"), " där den ska sluta."))),
        root));
    document.body.append(this.el);
    this.isOpen = true;
    this.build(root);
    refresh();
  },
  close() {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.v._stopPlay && this.v._stopPlay();
    this.el.remove();
    refresh();
  },
  build(root) {
    this.v = new Viewer({src: "hc", step: 1, title: "🎥 Titta igenom loppet och välj delar", icon: "",
      markText: "", markedText: "", onMark: () => {},
      onTime: () => { const now = performance.now(); if (now - (this._last || 0) > 400) { this._last = now; this.drawTimeline(); this.showHint(); } }});
    const seek = this.v.seek.bind(this.v);
    this.v.seek = (t, fromRange) => { seek(t, fromRange); this.drawTimeline(); this.showHint(); };
    this.v.markBtn.remove(); this.v.status.remove();
    this.tl = h("div", {class: "cliptl", title: "Dina delar. Klicka på en del för att titta på den."});
    this.tlMarks = h("div", {class: "tlmarks"});
    this.v.range.after(this.tl, this.tlMarks);
    this.startBtn = h("button", {class: "big", onclick: () => this.setStart()}, "⇥ Börja här");
    this.endBtn = h("button", {class: "big second", onclick: () => this.setEnd()}, "⇤ Sluta här");
    this.hintEl = h("div", {class: "partshint"});
    this.v.el.append(h("div", {class: "twobtns"}, this.startBtn, this.endBtn), this.hintEl);
    this.meter = h("small");
    this.list = h("div", {class: "cliplist"});
    this.reset = h("a", {href: "#", class: "textlink", onclick: (e) => { e.preventDefault(); this.pending = null; api("parts_reset"); }}, "Ta med hela loppet igen");
    this.sum = h("div", {class: "small partsum"});
    this.ok = h("button", {class: "big", onclick: () => this.close()}, "✓ Klar");
    root.append(h("div", {class: "row grow fit"}, this.v.el, h("div", {class: "panel shortpanel"},
      h("div", {class: "box clipbox"}, h("h3", {}, this.n2 = num(2), "Dina delar", this.meter), this.list, this.reset),
      h("div", {class: "box"}, h("h3", {}, this.n3 = num(3), "Så blir videon"), this.sum,
        h("div", {class: "makeright"}, this.ok, h("div", {class: "small"}, "Sedan trycker du på ", h("b", {}, "Skapa videon"), "."))))));
    this.shown = null; this.listKey = null;
  },
  setStart() {
    if (!this.v.info) return;
    this.v.pause();
    this.pending = this.v.t;
    this.drawTimeline(); this.showHint();
  },
  setEnd() {
    if (!this.v.info || this.pending === null) return;
    this.v.pause();
    const a = this.pending, b = this.v.t;
    if (b - a < S.parts.min) {
      this.hintEl.textContent = b <= a ? "Sluta här måste ligga efter Börja här. Flytta framåt i filmen."
        : `En del måste vara minst ${Math.round(S.parts.min)} sekunder. Flytta längre fram.`;
      this.hintEl.className = "partshint warn";
      return;
    }
    this.pending = null;
    api("parts_add", {start: a, end: b});
  },
  showHint() {
    if (!this.isOpen || !S || !S.hc) return;
    this.hintEl.className = "partshint";
    const t = this.v.t;
    this.hintEl.innerHTML = this.pending === null
      ? `Du står vid <b>${fmtClock(t)}</b>. Gå dit en del ska börja och tryck på <b>Börja här</b>.`
      : `Delen börjar <b>${fmtClock(this.pending)}</b>. Gå dit den ska sluta (nu <b>${fmtClock(t)}</b>) och tryck på <b>Sluta här</b>.`;
    this.startBtn.className = "big" + (this.pending === null ? "" : " second");
    this.endBtn.className = "big" + (this.pending === null ? " second" : "");
    this.endBtn.disabled = this.pending === null || S.running;
    this.startBtn.disabled = S.running;
    this.startBtn.textContent = this.pending === null ? "⇥ Börja här" : "⇥ Börja om härifrån";
  },
  drawTimeline() {
    if (!S || !S.hc || !this.isOpen) return;
    const dur = S.hc.duration, t = this.v.t;
    this.tl.innerHTML = "";
    S.parts.items.forEach((c, i) => this.tl.append(h("span", {
      class: "clip" + (t >= c.start && t < c.end ? " on" : ""),
      style: `left:${100 * c.start / dur}%;width:max(6px,${100 * c.length / dur}%)`,
      title: `Del ${i + 1}: ${fmtClock(c.start)} – ${fmtClock(c.end)}`, onclick: () => this.v.seek(c.start + 0.1)})));
    if (this.pending !== null) this.tl.append(h("span", {class: "pend", style: `left:${100 * this.pending / dur}%`}));
    this.tl.append(h("span", {class: "cur", style: `left:${100 * t / dur}%`}));
    stripMarks(this.tlMarks);
  },
  update() {
    if (!this.isOpen) return;
    const P = S.parts, key = `${S.hc?.names}|${S.flip}`;
    if (this.shown !== key) {
      this.shown = key;
      this.v.setInfo(S.hc, P.items.length ? P.items[0].start : (S.hcSync || 0));
    }
    this.meter.innerHTML = P.on ? `<b>${fmtLong(P.total)}</b> av ${fmtLong(P.whole)}` : "";
    const lkey = JSON.stringify(P.items) + S.running;
    if (this.listKey !== lkey) {
      this.listKey = lkey;
      this.list.innerHTML = "";
      if (!P.items.length) this.list.append(h("p", {class: "small"}, "Inga delar än. Hela loppet tas med tills du väljer en del."));
      P.items.forEach((c, i) => this.list.append(h("div", {class: "cl"},
        h("span", {class: "t wide"}, `${fmtClock(c.start)}–${fmtClock(c.end)}`),
        h("span", {class: "n"}, `Del ${i + 1} · ${fmtClock(c.length)}`),
        h("button", {class: "x", title: "Titta på delen", onclick: () => this.v.seek(c.start + 0.1)}, "▶ Titta"),
        h("button", {class: "x", title: "Ta bort delen", disabled: S.running, onclick: () => api("parts_remove", {i})}, "✕"))));
      this.drawTimeline();
    }
    const est = S.estimates[S.quality === 1 ? "1" : (S.fast4k && S.canFast ? "2f" : "2")];
    this.sum.innerHTML = P.on
      ? `<b>${P.items.length === 1 ? "1 del" : P.items.length + " delar"} · ${fmtLong(P.total)}</b>` +
        `<br>${est ? `Att skapa tar ${fmtEstimate(est)} i ${S.quality === 2 ? "4K" : "Full HD"}. ` : ""}Ljud och Livelox följer med.`
      : "<b>Hela loppet</b><br>Välj en eller flera delar om du inte vill ha med allt.";
    this.reset.hidden = S.running || !P.on;
    setDone(this.n2, P.on);
    this.showHint();
  },
};

const PAGES = [FilesPage, PlacingPage, SyncPage, PulsePage, EndPage, PreviewPage, CreatePage];
const NAMES = ["Välj filmer", "🏃 Placering", "Synka starten", "♥ Synka pulsen", "Välj målgång", "Titta på provbit", "Skapa videon"];
const isActive = (i) => !PAGES[i].active || PAGES[i].active();

// ---------------------------------------------------------------------------
// Navigering
// ---------------------------------------------------------------------------

function stepFrom(i, dir) {
  while (i >= 0 && i < PAGES.length && !isActive(i)) i += dir;
  return i;
}

function show(i) {
  if (S.running) return;
  const dir = i < current ? -1 : 1;
  i = stepFrom(Math.max(0, Math.min(i, PAGES.length - 1)), dir);
  if (i < 0 || i >= PAGES.length) return;
  current = i;
  page = PAGES[i];
  for (const v of VIEWERS) v.pause();  // den gamla sidans filmer slutar spela
  VIEWERS.clear();
  const root = $("page");
  root.innerHTML = "";
  $("kicker").textContent = page.kicker || `Steg ${page.number} av 5`;
  $("optional").hidden = !page.optional;
  $("title").textContent = page.title;
  $("lead").innerHTML = page.lead;
  page.build(root);
  if (page.show) page.show();
  refresh();
}

function canJump(i) {
  if (!isActive(i) || S.running) return false;
  for (let j = 0; j < i; j++) if (isActive(j) && PAGES[j].ready()) return false;
  return true;
}

function refresh() {
  if (!page) return;
  $("warn").hidden = !S.toolsError;
  $("warn").textContent = S.toolsError ? "⚠ " + S.toolsError : "";
  page.update();
  ShortPicker.update();
  PartsPicker.update();
  ChapterSplits.update();
  const reason = page.ready();
  const last = current === PAGES.length - 1;
  $("back").disabled = current === 0 || S.running;
  $("next").hidden = last; $("nextnum").hidden = last || !page.nextStep;
  $("nextnum").textContent = page.nextStep;
  $("next").disabled = !!reason || S.running;
  $("hint").innerHTML = reason || (page.hint && page.hint()) || page.tip;
  // Sidomenyn: stegen ser ut som kontrollringar.
  const ul = $("steps");
  ul.innerHTML = "";
  PAGES.forEach((p, j) => {
    if (!isActive(j)) return;
    if (p === PulsePage && current < PAGES.indexOf(SyncPage)) return;  // "Synka pulsen/farten" syns först från steg 2
    const state = j === current ? "active" : (j < current ? "done" : "todo");
    const ring = p.sub ? null : h("span", {class: "ctrl"}, state === "done" ? "✓" : p.number);
    const label = p.navName || NAMES[j];
    const name = p.sub && state === "done" ? "✓ " + label.replace(/^\S+ /, "") : label;
    ul.append(h("li", {class: `${state}${p.sub ? " sub" : ""}${canJump(j) ? "" : " locked"}`,
      onclick: () => canJump(j) && show(j)}, ring, name));
  });
}

$("back").onclick = () => show(stepFrom(current - 1, -1));
$("next").onclick = () => { if (!page.ready()) show(stepFrom(current + 1, 1)); };
$("help").onclick = (e) => { e.preventDefault(); api("open_help"); };
$("terms-link").onclick = (e) => { e.preventDefault(); api("open_help", {page: "villkor"}); };
$("modal").addEventListener("click", (e) => { if (e.target.id === "modal") hideModal(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("modal").hidden) hideModal();
  else if (e.key === "Escape" && ShortPicker.isOpen) ShortPicker.close();
  else if (e.key === "Escape" && PartsPicker.isOpen) PartsPicker.close();
  if (!$("modal").hidden && $("modal").querySelector(".llguide")) {
    // Piltangenterna rullar i Livelox-instruktionen, även när en knapp har fokus.
    const list = $("modal").querySelector(".llscroll"), d = {ArrowDown: 60, ArrowUp: -60}[e.key];
    if (d && document.activeElement !== list) { list.scrollBy({top: d}); e.preventDefault(); }
  }
  if (e.key === "Enter" && !termsShown && $("modal").hidden && !["INPUT", "BUTTON", "A", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
    if (current < PAGES.length - 1) $("next").click();
  }
});
// Varna om fönstret stängs medan en video skapas.
window.addEventListener("beforeunload", (e) => { if (S && S.running) { e.preventDefault(); e.returnValue = ""; } });
// Fönstret stängs: säg till programmet direkt (annars väntar det på att sidan slutar höras av).
window.addEventListener("pagehide", () => navigator.sendBeacon(url("/api/bye", {}), ""));
document.addEventListener("contextmenu", (e) => { if (!["INPUT", "TEXTAREA"].includes(e.target.tagName)) e.preventDefault(); });

poll().then(schedulePoll);
