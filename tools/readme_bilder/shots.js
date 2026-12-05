// Tar README-bilderna i det riktiga programmet med påhittade demofiler.
const {chromium} = require('playwright');
const {spawn, execFileSync} = require('child_process');
const fs = require('fs');
const path = require('path');

// Användning: DEMO=<demomapp> node shots.js  (bilderna hamnar i <demomapp>/shots)
const SP = process.env.DEMO;
const MEDIA = SP;
const OUT = SP + '/shots';
const REPO = path.join(__dirname, '..', '..');
const ONLY = (process.env.ONLY || '').split(',').filter(Boolean);
fs.mkdirSync(OUT, {recursive: true});
const meta = JSON.parse(fs.readFileSync(MEDIA + '/fit_meta.json'));
const splits = fs.readFileSync(path.join(__dirname, 'strecktider_paahittade.tsv'), 'utf8');
const HC_START = meta.hcStart, LL_START = meta.llStart, RACE = meta.race;
const FAKE_DIR = 'C:\\Users\\Orienterare\\Videos';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  fs.mkdirSync(SP + '/data', {recursive: true});
  const srv = spawn('python3', ['-m', 'ol_video_maker'], {
    cwd: REPO,
    env: {...process.env, OLVM_NO_WINDOW: '1', OLVM_DATA_DIR: SP + '/data', LOCALAPPDATA: SP + '/data', OLVM_NO_HW: '1'},
  });
  const URL = await new Promise((res) => srv.stdout.on('data', (d) => { const m = String(d).match(/http\S+/); if (m) res(m[0]); }));
  srv.stderr.on('data', (d) => process.stderr.write('[srv] ' + d));
  const base = URL.split('/?')[0];
  const token = new URL_(URL).searchParams.get('k');
  const api = async (name, body = {}) => {
    const r = await fetch(`${base}/api/${name}?k=${token}`, {method: 'POST', body: JSON.stringify(body), headers: {'Content-Type': 'application/json'}});
    return r.json();
  };
  const state = async () => (await fetch(`${base}/api/state?k=${token}`)).json();
  const waitFor = async (fn, ms = 600000) => {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) { const s = await state(); if (fn(s)) return s; await sleep(500); }
    throw new Error('timeout');
  };

  const b = await chromium.launch();
  const ctx = await b.newContext({viewport: {width: 1280, height: 820}, deviceScaleFactor: 2});
  const p = await ctx.newPage();
  // Dölj riktiga sökvägar i containern.
  await p.route('**/api/state*', async (r) => {
    const resp = await r.fetch();
    let txt = await resp.text();
    const j = JSON.parse(txt);
    const fix = (s) => s && s.startsWith('/') ? FAKE_DIR + '\\' + path.basename(s) : s;
    j.output = fix(j.output);
    if (j.short) j.short.output = fix(j.short.output);
    if (j.render) j.render.path = fix(j.render.path);
    if (global.PATCH) global.PATCH(j);
    r.fulfill({json: j});
  });
  await p.goto(URL);
  await sleep(1500);
  const shot = async (name, full = false) => {
    await sleep(1200);
    await p.mouse.move(1270, 10);
    await p.screenshot({path: `${OUT}/${name}.png`, fullPage: full});
    console.log('bild', name);
  };
  const show = async (i) => { await p.evaluate((i) => show(i), i); await sleep(800); };

  // Villkoren
  const s0 = await state();
  if (!s0.termsAccepted) await api('accept_terms', {version: s0.terms.version});
  await sleep(1500);

  // Steg 1: filmer, klockfil, placering
  await api('load', {which: 'headcam', files: [MEDIA + '/GS010042.MP4', MEDIA + '/GS020042.MP4']});
  await api('load', {which: 'livelox', files: [MEDIA + '/Inspelning 2026-11-15.mp4']});
  await api('load_fit', {file: MEDIA + '/Morning_Run.fit'});
  await waitFor((s) => s.hc && s.ll && s.hr);
  await api('set_under', {what: 'placing'});
  await api('set_splits', {text: splits});
  await api('set_me', {name: 'Klara Vik'});
  await api('preset_shown', {kind: 'top'});
  await api('set_consent', {on: true});
  await api('mark', {what: 'hc', t: HC_START});
  await api('mark', {what: 'll', t: LL_START});
  await api('mark', {what: 'fit', t: meta.T0 + meta.pre});
  await api('mark', {what: 'end', t: HC_START + RACE + 1});
  await sleep(1500);
  await show(0);
  await shot('steg1_valj_filmer', true);
  await show(1);
  await shot('steg1_placering');
  await show(2);
  await shot('steg2_synka_starten');
  await show(4);
  await shot('steg3_malgang');
  await show(5);
  await p.evaluate(() => { const r = page.range; r.value = String(+r.max * 0.62); r.dispatchEvent(new Event('input')); });
  await sleep(2500);
  await shot('steg4_provbit');

  // Bilder ur videon: provbitar mitt i loppet med olika saker under videon.
  const grab = async (under, t, name, frameAt) => {
    await api('set_under', {what: under});
    await sleep(500);
    await api('preview', {kind: 'here', t});
    const s = await waitFor((s) => !s.running && s.render && s.render.kind === 'preview' && s.render.ok !== null, 900000);
    const real = (await (async () => { const st = await (await fetch(`${base}/api/state?k=${token}`)).json(); return st.render.path; })());
    console.log('provbit', under, real, s.render.ok, s.render.error);
    execFileSync('ffmpeg', ['-v', 'error', '-y', '-ss', String(frameAt), '-i', real, '-frames:v', '1', `${OUT}/${name}.png`]);
    fs.copyFileSync(real, `${OUT}/${name}.mp4`);
  };
  if (!ONLY.length || ONLY.includes('video')) {
    await grab('placing', HC_START + Math.round(RACE * 0.6), 'video_placering', 12);
    await grab('terrain', HC_START + Math.round(RACE * 0.6), 'video_hojd_fart', 12);
    await grab('pulse', HC_START + Math.round(RACE * 0.6), 'video_puls', 12);
    await grab('clock', HC_START + Math.round(RACE * 0.6), 'video_klocka', 12);
  }
  await api('set_under', {what: 'placing'});
  await sleep(800);

  // Steg 5
  await show(6);
  await waitFor((s) => !s.benchRunning && s.estimates['2'], 1800000);
  await show(6);
  await shot('steg5_skapa');
  global.PATCH = (j) => { j.render = {...j.render, kind: 'make', ok: true, path: FAKE_DIR + '\\OL-video.mp4', text: '', progress: 1, error: null}; };
  await sleep(2000);
  await show(6);
  await shot('steg5_skapa_videon');
  global.PATCH = null;
  await sleep(1500);
  // Steg 5 med Reels för mobilen (förslaget på bitar visas under valen)
  await api('set_quality', {q: 3});
  await api('short_show', {});
  await sleep(2500);
  await show(6);
  await sleep(2000);
  await shot('steg5_reels');
  await api('set_quality', {q: 1});

  await b.close();
  srv.kill();
})().catch((e) => { console.error(e); process.exit(1); });
const URL_ = URL;
