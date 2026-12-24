// Padkos: the world behind everything. One canvas, few pixels, a road that is drawn line by line as in the old arcade
// racers, and photographs of the real places along the N1 (places/*.png, made with tools/pixelate.py).
//
//   const scene = createScene(el, {route, reducedMotion})
//   scene.setMode("attract" | "pick" | "guess" | "drive" | "end", {horizon, floor})   where the interface wants the horizon, and
//                          where its buttons begin (the car stays above that), both in CSS px from the top
//   scene.setKm(km, {animate})   scene.drive(from, to) -> Promise   scene.flat() -> Promise   scene.wait() -> Promise   scene.destroy()
//
// It puts --px (one game pixel) and --horizon (from the top) on :root, both in CSS px. Every call may interrupt the
// one before, and every promise resolves. Nothing runs while the picture stands still.
//
// Lengths along the road are in half road widths: 1 unit is about 5 m. A STAGE is the road between two stopping places;
// every stage starts straight and level, so wherever the car stops the picture is composed the same way.

import { STOPS } from "./route.js";
import { REGIONS, THINGS, GLYPHS } from "../places/world.js";

const STAGE = 48, BAND = 1.5, SLOT = 3, FAR = 260, STEP = 15, ROLL = 1.6, TAU = Math.PI * 2;
const INK = 0xff30171b, WHITE = 0xffe0eff4, YELLOW = 0xff24cfff, GREEN = 0xff4a6b0f;
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
const hash = (n) => { let h = Math.imul(n | 0, 0x9e3779b1); h = Math.imul(h ^ (h >>> 15), 0x85ebca6b); return ((h ^ (h >>> 13)) >>> 0) / 4294967296; };
const regionAt = (km) => REGIONS.findLast((r) => km >= r.km) || REGIONS[0];
const mix = (a, b, t) => { // two colours, 0xAABBGGRR
  let o = 0xff;
  for (const s of [16, 8, 0]) o = (o << 8) | Math.round(lerp((a >> s) & 255, (b >> s) & 255, t));
  return o >>> 0;
};
const shade = (c) => (((c >>> 1) & 0x7f7f7f) + ((c >>> 3) & 0x1f1f1f) | 0xff000000) >>> 0;

// ---------------------------------------------------------------- pictures
/** Reads a palette PNG without a canvas, so privacy settings that blur canvas read-outs can't spoil it. */
async function readPng(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  const b = new Uint8Array(await res.arrayBuffer()), v = new DataView(b.buffer), w = v.getUint32(16), h = v.getUint32(20);
  const pal = new Uint32Array(256), data = [];
  for (let i = 8, n; i < b.length; i += n + 12) {
    n = v.getUint32(i);
    const type = String.fromCharCode(...b.subarray(i + 4, i + 8)), part = b.subarray(i + 8, i + 8 + n);
    if (type === "PLTE") for (let j = 0; j < n / 3; j++) pal[j] = (0xff000000 | (part[j * 3 + 2] << 16) | (part[j * 3 + 1] << 8) | part[j * 3]) >>> 0;
    if (type === "IDAT") data.push(part);
  }
  pal[0] = 0;
  const raw = new Uint8Array(await new Response(new Blob(data).stream().pipeThrough(new DecompressionStream("deflate"))).arrayBuffer());
  const index = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) index.set(raw.subarray(y * (w + 1) + 1, (y + 1) * (w + 1)), y * w);
  return { w, h, index, px: Uint32Array.from(index, (i) => pal[i]) };
}

/** A roadside picture holds the same thing in many sizes, side by side, each followed by a column in the palette's last colour. */
function cutSizes(p) {
  const end = p.index.reduce((a, b) => Math.max(a, b), 0), sizes = [];
  for (let x = 0, from = 0; x < p.w; x++) {
    if (p.index[x] !== end) continue;
    const w = x - from;
    let h = p.h;
    while (h > 1 && !p.index.subarray((h - 1) * p.w + from, (h - 1) * p.w + x).some(Boolean)) h--;
    const px = new Uint32Array(w * h);
    for (let y = 0; y < h; y++) px.set(p.px.subarray(y * p.w + from, y * p.w + x), y * w);
    sizes.push({ w, h, px });
    from = x + 1;
  }
  return { h: sizes[0].h, sizes };
}
/** Nothing is ever scaled: the scene takes the ready-made size that comes closest, like the old hardware did. */
const sized = (s, h) => s.sizes.find((o) => o.h <= h * 1.1) || s.sizes.at(-1);

/** Ground as four tones in a tile, plus smaller versions for further away. */
function tileFrom(sheet, row) {
  let n = 128, a = sheet.index.slice(row * n * n, (row + 1) * n * n);
  const levels = [a];
  while ((n >>= 1) >= 16) {
    const b = new Uint8Array(n * n);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const i = y * 4 * n + x * 2, sum = a[i] + a[i + 1] + a[i + 2 * n] + a[i + 2 * n + 1];
      b[y * n + x] = sum < 3 ? 0 : sum < 6 ? 1 : sum < 9 ? 2 : 3;
    }
    levels.push((a = b));
  }
  return levels;
}

/** A road sign in SA green: the town, and how far. From a distance the words are only white lines. */
function signSprite(name, km) {
  const lines = [...name.toUpperCase().split(" "), String(km)], wide = (t) => [...t].reduce((n, c) => n + GLYPHS[c][0].length + 1, -1);
  const fullW = Math.max(...lines.map(wide)) + 8, fullB = lines.length * 7 + 5;
  const sizes = [1, 0.8, 0.62, 0.48, 0.37, 0.28, 0.2, 0.14, 0.09].map((k) => {
    const w = Math.max(3, Math.round(fullW * k)), board = Math.max(2, Math.round(fullB * k)), h = board + Math.round(16 * k), px = new Uint32Array(w * h);
    const rim = k > 0.3 ? 1 : 0, leg = k > 0.6 ? 2 : 1, dot = (x, y, c) => { px[y * w + x] = c; };
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const near = Math.min(x, y, w - 1 - x, board - 1 - y), side = Math.min(x, w - 1 - x) - (w >> 2);
      if (y < board) dot(x, y, near < rim ? INK : near < rim + 1 && k > 0.2 ? WHITE : GREEN);
      else if (side >= 0 && side < leg) dot(x, y, side ? 0xff6a6a72 : 0xffa9adb0);
    }
    lines.forEach((t, l) => {
      if (k === 1) {
        let x = (w - wide(t)) >> 1;
        for (const c of t) { GLYPHS[c].forEach((row, j) => [...row].forEach((p, i) => { if (p === "#") dot(x + i, 4 + l * 7 + j, WHITE); })); x += GLYPHS[c][0].length + 1; }
      } else if (k > 0.3) {
        const len = Math.round(wide(t) * k), y = Math.round((6 + l * 7) * k), x0 = (w - len) >> 1;
        for (let y1 = y; y1 < y + (k > 0.6 ? 2 : 1); y1++) for (let x = 0; x < len; x++) if ((x * 7 + l * 3) % 5) dot(x0 + x, y1, WHITE);
      }
    });
    return { w, h, px };
  });
  return { h: sizes[0].h, sizes };
}

// ---------------------------------------------------------------- the scene
export function createScene(el, { route, reducedMotion = false } = {}) {
  const stops = route?.stops || STOPS;
  const canvas = document.createElement("canvas"), ctx = canvas.getContext("2d", { alpha: false });
  canvas.className = "world";
  el.append(canvas);

  // the picture
  let px = 2, W = 0, H = 0, image, fb;
  // the camera: F focal length, C its height, zc how far ahead the car is, hor the horizon on screen
  let F = 200, C = 1.6, zc = 2, yc = 0, hor = 0, horGoal = 0, wanted = null, floor = 0;
  // the trip
  let mode = "attract", km = 0, pos = 0, speed = 0, land = regionAt(0), sky = land, skyMix = 1, rise = 0;
  let borders = [{ at: -1e9, r: land }]; // which land the road runs through, from where
  const hills = new Map(); // stage -> height, only for the hills that hide a change of land
  // the car
  let lean = 0, tilt = 0, jump = 0, brake = true, blink = false, sway = 0, puff = 0, wheel = null, carDrop = 0, herd = [];
  // running
  let raf = 0, last = 0, act = null, alive = true, nextLand = 0;

  // ------------------------------------------------------------ loading
  const art = new Map();
  function want(name) {
    if (art.has(name)) return art.get(name).job;
    const a = { pic: null };
    art.set(name, a);
    a.job = readPng(new URL(`../places/${name}.png`, import.meta.url)).then((p) => { a.pic = THINGS[name] ? cutSizes(p) : p; if (!raf) draw(); }, (e) => console.warn("scene", e));
    return a.job;
  }
  const pic = (name) => art.get(name)?.pic;
  const landArt = (r) => [r.id, r.cloud, r.poles && "pole", ...new Set([...r.rows, ...r.pose.map((p) => p[0]), ...r.tufts])].filter((n) => n && n !== "sign");
  const wantLand = (r) => Promise.all(landArt(r).map(want));
  const landReady = (r) => landArt(r).every(pic);
  async function loadAll() {
    await Promise.all([want("golf"), want("golf-s"), want("ground"), wantLand(land)]);
    for (const r of REGIONS) if (alive && (r.km < 2200 || km > 1300)) await wantLand(r);
    if (alive) want("taxi"), want("truckf"), want("donkey"), want("donkey2");
  }
  const tiles = [];
  const tileOf = (i) => (tiles[i] ||= pic("ground") && tileFrom(pic("ground"), i));

  // ------------------------------------------------------------ the shape of the road, as plain functions of distance
  const bend = (n) => (hash(n * 7 + 3) < 0.5 ? -1 : 1) * (2.5 + 3 * hash(n * 7 + 5));
  const hump = (t) => { t = (t - 0.5) / (t < 0.5 ? 0.34 : 0.44); return Math.abs(t) < 1 ? (1 + Math.cos(t * Math.PI)) / 2 : 0; }; // steep up, easy down
  const sideAt = (z) => { const n = Math.floor(z / STAGE); return bend(n) * Math.sin((z / STAGE - n) * Math.PI) ** 3; };
  const headAt = (z) => { const n = Math.floor(z / STAGE), a = (z / STAGE - n) * Math.PI; return ((bend(n) * 3 * Math.PI) / STAGE) * Math.sin(a) ** 2 * Math.cos(a); };
  const curveAt = (z) => (headAt(z + 0.5) - headAt(z - 0.5)) * 60;
  const upAt = (z) => { const n = Math.floor(z / STAGE); return (hills.get(n) ?? 0.5 + 0.9 * hash(n * 3 + 1)) * hump(z / STAGE - n); };
  const big = () => (H > W * 1.1 ? 5.6 : H < 210 ? 2.4 : 3.3); // a hill that hides the horizon
  const landAt = (z) => { let i = borders.length - 1; while (i > 0 && borders[i].at > z) i--; return borders[i].r; };

  // ------------------------------------------------------------ drawing
  const row = (y, x0, x1, c) => { x0 = Math.max(0, Math.round(x0)); x1 = Math.min(W, Math.round(x1)); if (x1 > x0) fb.fill(c, y * W + x0, y * W + x1); };

  function blit(s, x0, y0, { clip = H, flip = false, skew = 0, sink = 0, top = 0, walk = 0 } = {}) {
    x0 = Math.round(x0); y0 = Math.round(y0);
    for (let y = Math.max(0, top - y0, -y0 - 4); y < s.h && y0 + y < clip; y++) {
      const dx = skew ? Math.round(((s.h - y) / s.h) * skew) : 0;
      const legs = walk && y > s.h * 0.62 ? Math.round(walk * (y / s.h - 0.62) * s.w * 0.24) : 0; // front and hind legs swing against each other
      for (let x = 0; x < s.w; x++) {
        const c = s.px[y * s.w + (flip ? s.w - 1 - x : x)];
        if (!c) continue;
        const X = x0 + x + dx + (x * 2 < s.w ? legs : -legs), Y = y0 + y + (sink ? Math.round((1 - x / s.w) * sink) : 0);
        if (X >= 0 && X < W && Y >= 0 && Y < clip) fb[Y * W + X] = c;
      }
    }
  }
  function shadow(x, y, w, h, clip = H) {
    for (let j = -h; j <= h; j++) {
      const Y = Math.round(y) + j, half = (w / 2) * Math.sqrt(1 - (j / (h + 0.5)) ** 2);
      if (Y >= 0 && Y < clip) for (let X = Math.max(0, Math.round(x - half)); X < Math.min(W, x + half); X++) fb[Y * W + X] = shade(fb[Y * W + X]);
    }
  }
  /** A wide strip behind everything. Past its edges it is mirrored. `from` and `to` leave out part of its pixels. */
  function strip(s, y0, shift, flip, from = 0, to = 16) {
    const mid = (s.w >> 1) - (W >> 1) + Math.round(shift), two = s.w * 2;
    for (let y = Math.max(0, -y0); y < s.h && y0 + y < H; y++) for (let x = 0; x < W; x++) {
      let u = (((x + mid) % two) + two) % two;
      if (u >= s.w) u = two - 1 - u;
      const c = s.px[y * s.w + (flip ? s.w - 1 - u : u)], grain = BAYER[(((y0 + y) & 3) << 2) | (x & 3)];
      if (c && grain >= from && grain < to) fb[(y0 + y) * W + x] = c;
    }
  }
  function drawSky(h) {
    const steps = 7;
    for (let i = 0, y = 0; i < steps; i++) {
      const c = (r) => mix(r.sky[0], r.sky[1], i / (steps - 1)), col = mix(c(sky), c(land), skyMix);
      const end = i === steps - 1 ? H : Math.round(h * (1 - (1 - (i + 1) / steps) ** 1.5));
      if (y < end) fb.fill(col, y * W, end * W);
      if (i && y > 1) for (let x = 0; x < W; x++) if (x & 1) fb[(y - 1) * W + x] = col; // one toothed row between two steps
      y = end;
    }
  }

  const marks = []; // things to draw, near to far
  function draw() {
    if (!W || !alive) return;
    const head = headAt(pos), slope = upAt(pos + 3.5) - upAt(pos + 2.5), tip = Math.min(0, slope) * F * 0.5, h = Math.round(hor + (mode === "attract" ? Math.max(tip, -5) : tip)), pan = head * F * 0.55;
    zc = (F * C) / (yc - h); // downhill the camera looks down, and the horizon goes up; hardly on the start screen, where the title is above it
    drawSky(h);
    const far = pic(land.id), up = clamp(slope, 0, 1) * 90, sunk = Math.round(up + rise);
    for (const r of skyMix < 1 ? [sky, land] : [land]) { // one sky dissolves into the other, pixel by pixel
      const cloud = pic(r.cloud), part = skyMix < 1 ? Math.round(skyMix * 16) : 16;
      if (cloud) strip(cloud, h - cloud.h - (r.cloudUp ?? 8) + Math.round(up / 2), pan * 0.4 + (r.cloudX || 0), r.cloudFlip, r === land ? 0 : part, r === land ? part : 16);
    }
    if (far) {
      strip(far, h - far.h + 1 + sunk, pan);
      hazy(land, 0);
      fb.fill(land.far, (h + 1) * W, Math.min(H, h + 40) * W); // from a hilltop the plain below shows too
    }

    collect();
    const cy = upAt(pos + zc) + C, x0 = sideAt(pos), cx = W / 2;
    let top = H, yp = 0, kp = 0, xp = 0, next = 0;
    for (let z = Math.min(0.9, (F * C) / (H - h) * 0.8), first = true; z < FAR; z *= 1.03) {
      while (next < marks.length && marks[next].z < z) marks[next++].clip = top;
      const k = 1 / z, y = h + F * (cy - upAt(pos + z)) * k, xc = cx + F * k * (sideAt(pos + z) - x0 - head * z);
      if (!first && y < top) {
        const from = Math.max(0, Math.ceil(y));
        for (let line = Math.min(top, H) - 1; line >= from; line--) {
          const t = y === yp ? 1 : clamp((line - yp) / (y - yp), 0, 1), kk = lerp(kp, k, t);
          groundLine(line, pos + 1 / kk, F * kk, lerp(xp, xc, t));
        }
        top = Math.min(top, from);
      }
      yp = y; kp = k; xp = xc; first = false;
    }
    while (next < marks.length) marks[next++].clip = top;
    let car = mode !== "pick" || carDrop > 0;
    for (let i = marks.length - 1; i >= 0; i--) {
      const m = marks[i];
      if (car && m.z < zc) { drawCar(); car = false; }
      const k = F / m.z, size = m.tall * k;
      if (size < 2) continue;
      const s = sized(m.s, size);
      const x = cx + (sideAt(pos + m.z) - x0 - head * m.z + m.x) * k, y = h + (cy - upAt(pos + m.z)) * k;
      if (x + s.w < 0 || x - s.w > W || y - s.h > H) continue;
      if (size > 5 && !m.bare) shadow(x, y, s.w * (m.wide || 0.8), Math.min(3, Math.round(size / 22)), m.clip);
      blit(s, x - s.w / 2, y - s.h + 1 - (m.up || 0) * k, { clip: m.clip, flip: m.flip, walk: m.walk });
    }
    if (car) drawCar();
    ctx.putImageData(image, 0, 0);
  }

  /** The ground further off takes on the colour of the land at the horizon. */
  function hazy(r, away) {
    if (!r.haze && pic(r.id)) {
      const p = pic(r.id), line = p.px.subarray((p.h - 3) * p.w).filter(Boolean), sum = [0, 8, 16].map((s) => line.reduce((n, c) => n + ((c >> s) & 255), 0) / line.length);
      const far = r.far = (0xff000000 | (sum[2] << 16) | (sum[1] << 8) | sum[0]) >>> 0;
      r.haze = [0, 0.16, 0.32, 0.5].map((t) => [...r.ground, ...r.patch].map((band) => band.map((c) => mix(c, far, t))));
    }
    return r.haze ? r.haze[away] : [...r.ground, ...r.patch];
  }

  /** One line of ground, verge, tar and paint. d: distance along the road; w: half the road's width here. */
  function groundLine(y, d, w, xc) {
    const r = landAt(d), band = Math.floor(d / BAND) & 1, away = w > F / 9 ? 0 : w > F / 16 ? 1 : w > F / 30 ? 2 : 3, tones = hazy(r, away), g = tones[band], tile = tileOf(r.tile), at = y * W;
    const l = Math.floor(xc - w), e = Math.ceil(xc + w);
    if (tile && w > 3) {
      const step = Math.max(1, 150 / w), lod = clamp(Math.round(Math.log2(step)), 0, 3), t = tile[lod], n = 128 >> lod, s = step / (1 << lod);
      const v = ((Math.floor((d * 150) / (1 << lod)) - y) & (n - 1)) * n, u0 = 4096 * n - xc * s + hash(Math.floor((d * 150) / 128)) * n;
      // Two kinds of growth in patches, about a car wide. The edge between them is as ragged as the grass itself.
      const g2 = tones[band + 2], pv = d / 1.7, pn = Math.floor(pv), pt = smooth(pv - pn), spot = (i) => lerp(hash(i * 311 + pn * 7), hash(i * 311 + pn * 7 + 7), pt);
      for (let x = 0, cell = NaN, a = 0, b = 0; x < W; x++) {
        if (x >= l && x < e) { x = e - 1; continue; }
        const u = (x - xc) / w / 1.15, i = Math.floor(u);
        if (i !== cell) { cell = i; a = spot(i); b = spot(i + 1); }
        const c = t[v + ((u0 + x * s) & (n - 1))];
        fb[at + x] = (a + (b - a) * smooth(u - i) + c * 0.05 > 0.6 ? g2 : g)[c];
      }
    } else fb.fill(g[(y + band) & 1 ? 1 : 2], at, at + W);
    const rough = hash(Math.floor(d * 9)) * 0.07;
    row(y, xc - w * (1.09 + rough), xc - w, r.verge[band]);
    row(y, xc + w, xc + w * (1.09 + rough), r.verge[band]);
    row(y, l, e, r.tar[band]);
    if (w < 3) return;
    if (tile && w > 40) { // the grain of the tar
      const c = r.grain[band], t = tile[0], v = ((Math.floor(d * 150) - y) & 127) * 128, s = Math.max(1, 150 / w), u0 = 4096 - xc * s;
      for (let x = Math.max(0, l); x < Math.min(W, e); x++) if (!t[v + ((u0 + x * s) & 127)]) fb[at + x] = c;
    }
    if (w > 26) { // where the wheels go the tar is worn smooth
      const c = r.tar[2 + band];
      for (const m of [-0.68, -0.25, 0.21, 0.64]) row(y, xc + w * m, xc + w * (m + 0.075), c);
    }
    const line = Math.max(1, w * 0.034);
    row(y, xc - w * 0.89 - line / 2, xc - w * 0.89 + line / 2, YELLOW);
    row(y, xc + w * 0.89 - line / 2, xc + w * 0.89 + line / 2, YELLOW);
    if ((((d / (BAND * 2)) % 1) + 1) % 1 < 0.42) row(y, xc - line / 2, xc + line / 2, WHITE);
  }

  // ------------------------------------------------------------ what stands along the road
  function put(name, z, x, more) {
    const s = name === "sign" ? sign(more.ahead) : pic(name), t = THINGS[name];
    if (s && t && z > 0.7) marks.push({ s, z, x, tall: name === "sign" ? s.h / 28 : t.tall, wide: t.wide, bare: t.bare, flip: false, ...more });
  }
  const signs = new Map();
  /** The sign so many stages ahead. It says how far it will be once we stop there. */
  function sign(ahead) {
    const at = act && ahead ? act.to : km + (mode === "attract" ? ahead * STEP : 0), next = stops.find((s) => s.km > at), key = at | 0;
    if (!next) return null;
    if (!signs.has(key)) { if (signs.size > 40) signs.clear(); signs.set(key, signSprite(next.name, next.km - key)); }
    return signs.get(key);
  }
  // On a wide screen trees leave the landmark free: they stand further out, and a tree that would pass in front of it is not planted.
  const open = (name) => W > H && THINGS[name].tree;
  const planted = new Map();
  function hides(r, name, d, x) {
    if (!open(name)) return false;
    const key = `${landAt(d - 40).id} ${r.id} ${name} ${d} ${x} ${F}`;
    if (!planted.has(key)) {
      if (planted.size > 600) planted.clear();
      let hit = false;
      for (let z = 68; z > 9 && !hit; z -= 2) {
        const p = d - z, mark = landAt(p).mark, at = F * ((sideAt(d) - sideAt(p) + x) / z - 0.45 * headAt(p)), half = (THINGS[name].tall * F) / z / 2;
        hit = !!mark && at > mark[0] - half && at < mark[1] + half;
      }
      planted.set(key, hit);
    }
    return planted.get(key);
  }
  function collect() {
    marks.length = 0;
    const near = Math.floor(pos / SLOT), end = near + 22;
    for (let m = near; m <= end; m++) for (const side of [-1, 1]) {
      const d = m * SLOT + SLOT * hash(m * 2 + (side + 1) / 2), into = ((d % STAGE) + STAGE) % STAGE, r = landAt(d), seed = m * 4 + side;
      if (r.poles === side && m % 3 === 0 && (side > 0 || Math.abs((((m * SLOT) % STAGE) + STAGE) % STAGE - 6) > 4)) put("pole", m * SLOT - pos, side * 1.55);
      if (into < 17 || into > 45) continue; // the stopping place has its own things
      const pick = r.rows[Math.floor(hash(seed + 91) * r.rows.length * (r.thin || 1.6))];
      if (!pick) continue;
      const wide = open(pick), x = side * ((wide ? (r.mark ? 11 : 7) : THINGS[pick].out || 1.75) + (wide ? 9 : 3.2) * hash(seed + 17) ** 2);
      if (!hides(r, pick, d, x)) put(pick, d - pos, x, { flip: hash(seed + 5) < 0.5 });
    }
    for (let n = Math.floor(pos / STAGE), i = 0; i < 3; i++, n++) {
      const r = landAt(n * STAGE);
      for (const [name, x, z, flip] of r.pose) if (!(r.mark && open(name) && (mode === "attract" || (mode === "pick" && i)))) put(name, n * STAGE + z - pos, open(name) ? x * 1.5 : x, { flip: !!flip });
      if (mode !== "pick") put("sign", n * STAGE + 6.5 - pos, W < 180 ? -1.5 : W > H ? -2 : -1.65, { ahead: i });
      // Traffic: a truck or a minibus taxi, sometimes a second one. It comes closer as fast as we do.
      if (mode !== "pick") for (const k of hash(n * 5 + 4) < 0.5 ? [0] : [0, 1]) {
        const z = ((n + k * 0.45 + 0.15 + 0.2 * hash(n * 5 + 2 + k)) * STAGE - pos) * 1.9;
        if (z < 60) put(hash(n * 11 + 3 + k) < 0.4 ? "truckf" : "taxi", z, 0.45);
      }
    }
    // small stuff close by: scrub, grass, stones
    for (let m = Math.floor(pos), e = m + 26; m < e; m++) for (let i = 0; i < 4; i++) {
      const seed = m * 9 + i * 131, d = m + hash(seed), r = landAt(d), name = r.tufts[Math.floor(hash(seed + 1) * r.tufts.length)];
      if (name) put(name, d - pos, (i & 1 ? 1 : -1) * (1.2 + 5 * hash(seed + 2) ** 1.6), { flip: hash(seed + 3) < 0.5, tall: THINGS[name].tall * (0.6 + 0.7 * hash(seed + 4)) });
    }
    for (const d of herd) put(d.name, d.at - pos, d.x, { tall: d.tall, walk: d.walk, up: d.walk ? 0.02 : 0 });
    if (wheel) put("wheel", zc + wheel.z, wheel.x, { up: wheel.up });
    marks.sort((a, b) => a.z - b.z);
  }

  const small = () => W < 250 || H < 210;
  function drawCar() {
    const s = pic(small() ? "golf-s" : "golf");
    if (!s) return;
    const x = W / 2 + (F / zc) * (sideAt(pos + zc) - sideAt(pos) - headAt(pos) * zc - 0.445 + sway), y = yc + carDrop;
    if (y - s.h > H) return;
    shadow(x, y - 1, s.w * 0.96, 3);
    const top = Math.round(y - s.h - jump), left = Math.round(x - s.w / 2);
    const lit = brake || blink ? lamps(s, brake, blink) : s;
    blit(lit, left, top, { skew: lean, sink: tilt });
    if (puff > 0) for (let i = 0; i < 26; i++) { // dust from the burst tyre
      const a = hash(i * 5) * TAU, d = (0.3 + hash(i * 5 + 1)) * puff * 16, X = Math.round(left + 6 + Math.cos(a) * d), Y = Math.round(y - 3 - Math.abs(Math.sin(a)) * d * 0.8), n = puff < 0.7 ? 3 : 2;
      if (hash(i + 40) > puff * 0.9) for (let j = 0; j < n; j++) if (Y + j > 0 && Y + j < H) row(Y + j, X, X + n, i & 1 ? land.verge[0] : WHITE);
    }
  }
  /** The car with its brake lights or its hazard lights on. */
  function lamps(s, red, amber) {
    const key = red ? (amber ? "both" : "red") : "amber";
    s.lit ||= {};
    if (s.lit[key]) return s.lit[key];
    const out = s.px.slice();
    for (let y = Math.round(s.h * 0.5); y < s.h * 0.66; y++) for (let x = 0; x < s.w; x++) {
      const i = y * s.w + x, c = s.px[i], r = c & 255, g = (c >> 8) & 255, b = (c >> 16) & 255, side = Math.abs(x / s.w - 0.5);
      if (!c || side < 0.2 || r < b + 12 || r < g * 1.25) continue;
      if (amber && side > 0.34) out[i] = 0xff30a8ff; else if (red) out[i] = mix(0xff1414e0, 0xff4a5cff, clamp(r / 200, 0, 1));
    }
    return (s.lit[key] = { w: s.w, h: s.h, px: out });
  }

  // ------------------------------------------------------------ size and place on the screen
  function resize() {
    const cw = el.clientWidth || innerWidth, ch = el.clientHeight || innerHeight;
    px = Math.max(2, Math.round(Math.min(cw / 430, ch / 268)));
    const w = Math.ceil(cw / px), h = Math.ceil(ch / px);
    if (w !== W || h !== H) {
      W = w; H = h;
      canvas.width = W; canvas.height = H;
      canvas.style.width = `${W * px}px`; canvas.style.height = `${H * px}px`;
      image = ctx.createImageData(W, H);
      fb = new Uint32Array(image.data.buffer);
    }
    document.documentElement.style.setProperty("--px", `${px}px`);
    aim(true);
  }
  /** Where the horizon goes in each mode, and a camera that suits the shape of the screen. */
  function aim(now) {
    const tall = H > W * 1.1, low = H < 210 ? 0.07 : 0; // on a phone on its side Ponte needs the height
    const share = { pick: tall ? 0.335 : 0.42, end: tall ? 0.36 : 0.46 }[mode] ?? (tall ? 0.38 : 0.45);
    horGoal = Math.round(wanted == null ? H * (share + low) : clamp(wanted / px, 20, H - 30));
    F = clamp(W * 0.95, 190, 430);
    if (now || reducedMotion) hor = horGoal;
    place();
    document.documentElement.style.setProperty("--horizon", `${horGoal * px}px`);
    if (hor !== horGoal) run();
  }
  function place() {
    const room = H - hor, tall = H > W * 1.1, wide = small() ? 60 : 86;
    yc = Math.round(hor + Math.min(room * 0.66, room - 14, W * 0.75));
    if (mode === "attract") yc = Math.min(yc, floor ? Math.round(floor / px) - 5 : Math.round(H * (tall ? 0.645 : H < 210 ? 0.66 : 0.74))); // above the buttons
    C = Math.max(0.5, Math.min(tall ? 1.6 : 1.6 - 0.65 * clamp((W / H - 0.9) / 0.6, 0, 1), (yc - hor) / (wide * 0.98))); // so low that the car fits its lane
  }

  // ------------------------------------------------------------ moving
  const still = () => !act && hor === horGoal && !(mode === "attract" && !reducedMotion) && carDrop === 0;
  function run() { if (!raf && alive && !document.hidden) { last = 0; raf = requestAnimationFrame(tick); } }
  function tick(now) {
    raf = 0;
    if (!alive || document.hidden) return;
    if (mode === "attract" && !act && last && now - last < 31) { raf = requestAnimationFrame(tick); return; }
    const dt = last ? Math.min(0.05, (now - last) / 1000) : 0.016;
    last = now;
    if (hor !== horGoal) { // the camera tips in whole pixels
      const d = horGoal - hor;
      hor += Math.sign(d) * Math.min(Math.abs(d), Math.max(1, Math.ceil(Math.abs(d) * dt * 11)));
      place();
    }
    if (carDrop > 0) { carDrop += dt * 700; if (carDrop > H) carDrop = 0; }
    if (skyMix < 1) skyMix = Math.min(1, skyMix + dt * 2.5);
    if (act) act.step(now); else if (mode === "attract") cruise(dt);
    draw();
    if (still()) brakeNow(); else raf ||= requestAnimationFrame(tick);
  }
  function brakeNow() { if (!brake) { brake = true; draw(); } }

  /** On the hill between two lands the old mountains go down behind the crest, and the new ones come up from behind it. */
  function crossing(n) {
    const t = pos / STAGE - n, next = landAt((n + 0.75) * STAGE), high = () => (pic(land.id)?.h || 0) + 2;
    if (next !== land) {
      if (t < 0.4) { rise = smooth((t - 0.17) / 0.21) * high(); return; }
      sky = land; land = next; skyMix = 0;
      if (mode === "attract") km = land.km + 5 - STEP;
    }
    rise = hills.has(n) ? (1 - smooth((t - 0.42) / 0.16)) * high() : 0;
  }
  function pose() { // how the car sits on the road at this speed
    const n = Math.floor(pos / STAGE), curve = curveAt(pos), up = hills.get(n) || 0;
    lean = Math.round(clamp((-curve * speed) / 26, -3, 3));
    const air = smooth((up - 2) / 2) * clamp(speed / 26, 0, 1), t = pos / STAGE - n;
    jump = Math.round((air ? 7 * air * clamp(1 - ((t - 0.56) / 0.07) ** 2, 0, 1) : 0) + (speed > 6 && hash(Math.floor(pos * 1.3)) < 0.34 ? 1 : 0));
  }

  // on the start screen: an easy drive up the whole road, then again from the Cape
  function cruise(dt) {
    speed = Math.min(9, speed + dt * 5);
    brake = false;
    const was = Math.floor(pos / STAGE), n = Math.floor((pos += speed * dt) / STAGE);
    if (n > was) km += STEP;
    if (!nextLand) nextLand = n + 1;
    if (n >= nextLand) {
      const i = REGIONS.indexOf(landAt(pos)), r = REGIONS[(i + 1) % REGIONS.findIndex((q) => q.km >= 2200)];
      nextLand = n + 2;
      if (r !== landAt(pos) && landReady(r)) { hills.set(n + 1, big()); borders = [borders.at(-1), { at: (n + 1.52) * STAGE, r }]; }
    }
    crossing(n);
    pose();
  }

  function finish() { const a = act; act = null; a?.end(); }
  function settle() { speed = 0; lean = jump = sway = puff = 0; tilt = 0; blink = false; brake = true; wheel = null; herd = []; }

  function jumpTo(to) {
    finish();
    settle();
    km = to;
    land = sky = regionAt(km); skyMix = 1; rise = 0;
    pos = Math.round(km) * STAGE;
    borders = [{ at: -1e9, r: land }];
    hills.clear();
    nextLand = 0;
    wantLand(land);
    if (km > 1300) loadAll();
    if (still()) draw(); else run();
  }

  function drive(from, to) {
    const goal = regionAt(to), ready = wantLand(goal);
    if (reducedMotion || document.hidden || !W) { jumpTo(to); return Promise.resolve(); }
    finish();
    settle();
    brake = false;
    // Start at the next clear stage. If we were already moving, the hill goes one stage further on.
    const here = pos / STAGE, n = here - Math.floor(here) < 0.04 ? Math.floor(here) : Math.floor(here) + 1, a = pos, b = (n + 1) * STAGE;
    const change = goal !== landAt(pos);
    if (change) borders = [{ at: -1e9, r: landAt(pos) }, { at: (n + 0.52) * STAGE, r: goal }];
    const T = b - a > STAGE * 1.3 ? 1750 : 1700;
    return new Promise((resolve) => {
      let t0 = 0;
      act = {
        to,
        step(now) {
          t0 ||= now - 16;
          const t = (now - t0) / T, was = pos;
          pos = lerp(a, b, travel(clamp(t, 0, 1)));
          speed = ((pos - was) / 16) * 1000;
          if (change) { hills.set(n, big() * smooth((pos - a) / (b - a) / 0.16 + 0.1)); crossing(n); }
          brake = t > 0.8;
          pose();
          if (t >= 1) { km = to; finish(); }
        },
        end() { pos = b; km = to; hills.delete(n); if (land !== goal) { land = sky = goal; } skyMix = 1; rise = 0; borders = [{ at: -1e9, r: goal }]; settle(); resolve(); },
      };
      ready.then(run, run);
      run();
    });
  }
  // pull away, full speed, brake: distance as a share of the whole, for time as a share of the whole
  const A = 0.2, B = 0.7, V = 1 / (A / 2 + (B - A) + (1 - B) / 2);
  const travel = (t) => V * (t < A ? (t * t) / (2 * A) : t < B ? A / 2 + (t - A) : A / 2 + (B - A) + ((1 - B) ** 2 - (1 - t) ** 2) / (2 * (1 - B)));

  /** Donkeys on the road: brake, and let them cross. They have all day; we have 1.8 seconds. */
  function wait() {
    finish();
    settle();
    const a = pos, there = a + ROLL + (F * C) / (yc - hor) + 1.25; // where they cross, a little in front of where we stop
    // One leads, one crosses with its nose on the ground and stops halfway to sniff, and the foal has to run.
    const crossing = (t) => [
      { name: "donkey2", x: 0.95 - 1.75 * t, step: t * 5, tall: 0.92 },
      { name: "donkey", x: t < 0.65 ? 1.95 - 2.1 * t : t < 1 ? 0.585 : 0.585 - 2.4 * (t - 1), step: t < 0.65 || t > 1 ? t * 5 : 0, tall: 0.74 },
      { name: "donkey2", x: 2.75 - 2.45 * t, step: t * 9, tall: 0.55 },
    ].map((d) => ({ ...d, at: there - (d.tall < 0.6 ? 0.2 : 0), walk: [0, 1, 0, -1][Math.floor(d.step * 2) & 3] }));
    if (document.hidden || !W) return Promise.resolve();
    want("donkey"), want("donkey2");
    if (reducedMotion) { herd = crossing(0.7); pos = a + ROLL; draw(); return Promise.resolve(); }
    return new Promise((resolve) => {
      let t0 = 0;
      act = {
        to: km,
        step(now) {
          t0 ||= now - 16;
          const t = (now - t0) / 1000;
          pos = a + ROLL * (1 - (1 - clamp(t / 0.42, 0, 1)) ** 2);
          brake = true;
          jump = t < 0.3 ? 2 : t < 0.36 ? 1 : (t > 0.95 && t < 1.02) || (t > 1.1 && t < 1.17) ? 1 : 0; // down on its nose; later two impatient hoots
          sway = t < 0.4 ? 0.02 * Math.sin(t * 40) : 0;
          herd = crossing(t);
          if (t >= 1.75) finish();
        },
        end() { const still = crossing(1.75); settle(); pos = a + ROLL; herd = still.map((d) => ({ ...d, walk: 0 })); resolve(); },
      };
      run();
    });
  }

  /** A puncture: bang, a wobble, and the wheel goes on to Musina without us. */
  function flat() {
    if (reducedMotion || document.hidden || !W) return Promise.resolve();
    finish();
    settle();
    want("wheel");
    const a = pos;
    return new Promise((resolve) => {
      let t0 = 0;
      act = {
        to: km,
        step(now) {
          t0 ||= now;
          const t = (now - t0) / 1000, beat = Math.floor(t * 14);
          pos = a + 5 * smooth(t / 0.9);
          brake = t > 0.3;
          jump = t < 0.12 ? 5 : t < 0.2 ? 2 : 0;
          puff = clamp(t / 0.55, 0, 1.2);
          tilt = t < 0.16 ? 0 : t < 0.9 ? [4, 2, 5, 3][beat & 3] : 4;
          lean = t < 0.9 ? [-3, 0, 3, 0][beat & 3] : -1;
          sway = t < 0.9 ? 0.05 * Math.sin(t * 16) : 0;
          blink = t > 1 && (Math.floor((t - 1) * 5) & 1) === 0;
          const r = clamp((t - 0.1) / 1.4, 0, 1), hop = Math.abs(Math.sin(r * 11)) * (1 - r);
          wheel = t < 0.1 ? null : { z: r * 13, x: -0.85 - 0.75 * r * r, up: hop * 0.55 };
          if (t >= 1.7) finish();
        },
        end() { puff = 0; lean = -1; sway = jump = 0; blink = false; tilt = 4; brake = true; speed = 0; wheel = null; resolve(); },
      };
      run();
    });
  }

  function setMode(next, { horizon, floor: low } = {}) {
    if (next === "attract" && mode !== "attract") { finish(); settle(); nextLand = 0; }
    if (next !== "drive" && next !== "guess" && act) finish();
    if (next === "pick" && mode !== "pick" && !reducedMotion) carDrop = 1; else if (next !== "pick") carDrop = 0;
    if (mode === "attract" && next !== "attract") jumpToStage();
    if (next === "pick" || next === "end") settle();
    if (next === "pick" && (pos / STAGE) % 1 < 0.15) pos = Math.floor(pos / STAGE) * STAGE; // back to where the stage starts, after the donkeys
    mode = next;
    wanted = horizon ?? null;
    floor = low || 0;
    aim(false);
    if (still()) draw(); else run();
  }
  function jumpToStage() { settle(); land = sky = regionAt(km); skyMix = 1; rise = 0; pos = Math.round(km) * STAGE; borders = [{ at: -1e9, r: land }]; hills.clear(); }

  function setKm(to, { animate = false } = {}) {
    if (animate && to > km && mode !== "attract") return drive(km, to);
    jumpTo(to);
    return Promise.resolve();
  }

  const seen = () => { if (document.hidden) { cancelAnimationFrame(raf); raf = 0; if (act) { finish(); draw(); } } else if (still()) draw(); else run(); };
  document.addEventListener("visibilitychange", seen);
  const watcher = new ResizeObserver(() => { resize(); draw(); });
  watcher.observe(el);
  resize();
  loadAll();
  run();

  return {
    setMode, setKm, drive, flat, wait,
    destroy() {
      finish();
      alive = false;
      cancelAnimationFrame(raf);
      watcher.disconnect();
      document.removeEventListener("visibilitychange", seen);
      canvas.remove();
    },
  };
}
