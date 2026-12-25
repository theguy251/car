// Runs the game: which screen is up, what the keys do, and what happens when something goes wrong.
import * as api from "./api.js";
import * as ui from "./views.js";
import { STOPS } from "./route.js";

const DAY_ONE = Date.UTC(2026, 11, 24);
const DAY = 86400000;
const SAST = 2 * 3600000;
const GUARD = 280; // ms in which a second tap of a double tap can't answer the next question
const BEAT = 900;  // ms the verdict has to itself before the road moves
const LOOK = 800;  // ms in which a key can't pick from a pair that has only just come up

const $ = (id) => document.getElementById(id);
const hud = $("hud"), view = $("view"), live = $("live"), toastEl = $("toast");
const stillQuery = matchMedia("(prefers-reduced-motion: reduce)");

// ---------- parts made by others: the game must work without them
let scene = {};
let sound = null;
let sharing = null;
let mode = "attract";

function loadExtras() {
  return Promise.all([
    import("./scene.js").then((m) => {
      scene = m.createScene($("scene"), { route: { stops: STOPS }, reducedMotion: stillQuery.matches });
      onScene("setKm", shownKm, { animate: false }); // it may arrive in the middle of a trip
      onScene("setMood", mood);
      relayout(); // it has set the size of a game pixel
    }).catch((err) => console.warn("scene", err)),
    import("./sound.js").then((m) => { sound = m.sound; }).catch(() => {}),
    import("./share.js").then((m) => { sharing = m; }).catch(() => {}),
  ]);
}
const safely = (fn) => { try { const p = fn(); p?.catch?.(() => {}); return p; } catch { return undefined; } };
const onScene = (name, ...args) => safely(() => scene[name]?.(...args));
// The screen says where it has room for the horizon, and where its buttons begin: the car stays above them.
let parked = null;
function setMode(m, v = null) {
  mode = m;
  parked = v;
  const horizon = v?.horizon(), floor = view.querySelector(".dock, .bar")?.getBoundingClientRect().top;
  onScene("setMode", m, { horizon, floor });
}
const aim = () => setMode(mode, parked);
// The buyer's light, for the scene and for styles.css. Screens without a buyer have plain daylight.
let mood = null;
function setMood(next) {
  if (next === mood) return;
  mood = next;
  if (mood) document.body.dataset.mood = mood; else delete document.body.dataset.mood;
  onScene("setMood", mood);
}
const relayout = () => { fit(); aim(); };
// Two frames later, because the scene decides in the first one how big a game pixel is on the new screen.
let turning = 0;
addEventListener("resize", () => {
  cancelAnimationFrame(turning);
  turning = requestAnimationFrame(() => { turning = requestAnimationFrame(relayout); });
});
document.fonts?.ready.then(() => relayout());
view.addEventListener("padkos:size", () => { if (parked) relayout(); });
const play = (name) => sound && safely(() => sound.play(name));
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));

// ---------- a small note of unfinished trips, so the start buttons say the right thing
const NOTE = "padkos.trips";
function readNote() { try { return JSON.parse(localStorage.getItem(NOTE)) || {}; } catch { return {}; } }
function writeNote(state) {
  const note = readNote();
  const begun = state.round > 1 || state.phase === "guess"; // the server only keeps yesterday's trip if there is a pick in it
  note[state.mode] = { day: state.day, status: state.phase === "finished" ? "done" : begun ? "open" : "new" };
  try { localStorage.setItem(NOTE, JSON.stringify(note)); } catch { /* blocked storage is fine */ }
}
const today = () => Math.floor((api.now() + SAST - DAY_ONE) / DAY) + 1;

// ---------- shared state
let nav = 0;             // goes up on every screen change, so late answers from an old screen are dropped
let state = null;
let keys = {};
let readyAt = 0;
let clockTimer = 0;
let toastTimer = 0;
let shownKm = 0;

let layout = null;       // how the screen that is up sizes itself, if it does

function mount(el, { cls, keymap = {}, focus = true, sizes = null, light = null }) {
  clearInterval(clockTimer);
  hideToast();
  for (const d of document.querySelectorAll("dialog[open]")) d.close();
  document.body.className = cls;
  setMood(light);
  live.textContent = ""; // or the last answer would still be there to read
  layout = sizes;
  view.replaceChildren(el);
  keys = keymap;
  readyAt = performance.now() + GUARD;
  scrollTo(0, 0);
  fit();
  if (focus) el.querySelector("h1, [tabindex]")?.focus({ preventScroll: true });
}
// Large text or a very small window: then the page scrolls.
function fit() {
  document.body.classList.remove("tall");
  if (!layout) return;
  layout();
  if (!ui.tooTall(view)) return;
  document.body.classList.add("tall");
  layout();
}
const ready = () => performance.now() >= readyAt;
// The buttons that pick are right behind a window's Close button: the second tap of a double tap there may not answer either.
document.addEventListener("click", (e) => { if (e.target.closest?.("dialog")) readyAt = performance.now() + GUARD; }, true);

function hideToast() { clearTimeout(toastTimer); toastEl.classList.remove("show"); toastEl.textContent = ""; }
function toast(text) {
  toastEl.textContent = text;
  toastEl.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, 4500);
}

// The bar on top. Without a trip it only holds the sound button.
function drawHud(trip = state, km = trip?.km) {
  const stop = trip && STOPS.find((s) => s.km > km);
  ui.renderHud(hud, {
    state: trip && { ...trip, km }, next: stop && { name: stop.name, in: stop.km - km },
    hasSound: Boolean(sound), soundOn: Boolean(sound?.enabled),
    onExit: () => { location.hash = ""; },
    onHow: document.body.className === "home" ? ui.howTo : null,
    onSound: () => { safely(() => sound.toggle()); drawHud(trip, km); hud.querySelector(".snd")?.focus(); },
  });
}

// ---------- start
const FEW = 30; // votes a pair needs before the server counts instead of estimates
let statsNote = null;
const askStats = () => api.stats().then((s) => { statsNote = s; }, () => {});
function home({ focus = true } = {}) {
  nav++;
  state = null;
  shownKm = 0;
  onScene("setKm", 0, { animate: false });
  document.title = "Padkos: pick the car, guess the crowd, drive the N1";
  const note = readNote(), day = today();
  const el = ui.startView({
    day,
    dateText: new Intl.DateTimeFormat("en-ZA", { day: "numeric", month: "long", timeZone: "Africa/Johannesburg" }).format(api.now()),
    daily: note.daily?.day === day ? note.daily.status : null,
    late: note.daily?.day === day - 1 && note.daily.status === "open",
    endless: note.endless?.status,
    onDaily: () => { location.hash = "daily"; },
    onEndless: () => { location.hash = "endless"; },
  });
  mount(el, { cls: "home", focus });
  drawHud(null);
  const put = () => { const s = el.querySelector(".so-far"); if (s) s.textContent = ui.statsText(statsNote); };
  put();
  setMode("attract", { horizon: () => ui.startHorizon(el) });
  if (!statsNote) askStats().then(() => { put(); if (el.isConnected) aim(); }); // a longer line lifts the buttons
}

// ---------- starting and resuming
async function enter(kind, fresh = false) {
  const my = ++nav;
  mount(ui.waitView(kind === "daily" ? "Packing the padkos" : "Filling up"), { cls: "waiting" });
  drawHud(null);
  if (!statsNote) askStats(); // the first question needs to know whether many have played
  try {
    const s = await api.startSession(kind, fresh);
    if (my !== nav) return;
    jumpTo(s.km);
    show(s, { again: s.phase === "finished" });
  } catch (err) {
    if (my === nav) trouble(err, () => enter(kind, fresh));
  }
}
function trouble(err, onRetry) {
  mount(ui.troubleView(err, { onRetry, onHome: () => { location.hash = ""; } }), { cls: "stuck" });
  setMode("pick");
}
function jumpTo(km) { shownKm = km; onScene("setKm", km, { animate: false }); }

function show(s, opts = {}) {
  state = s;
  writeNote(s);
  if (s.phase === "finished") return result(opts);
  document.title = s.mode === "daily" ? `Day ${s.day}, round ${s.round} | Padkos` : `Endless, round ${s.round} | Padkos`;
  drawHud();
  if (s.phase === "guess") guessing(); else picking();
}

// The server is the judge. If it says this answer is out of step, ask it where we are and go there.
async function resync(before) {
  const my = nav;
  try {
    const s = await api.startSession(before.mode, false);
    if (my !== nav) return null;
    return s;
  } catch (err) {
    if (my === nav) trouble(err, () => enter(before.mode));
    return null;
  }
}
const outOfStep = (err) => err.status === 409 || err.status === 404 || err.status === 410 || err.status === 401;
const SAY = {
  offline: "You’re offline. Tap again when you have signal.",
  network: "That didn’t reach the server. Tap again.",
  timeout: "The server is slow. Tap again.",
  rate_limited: "Too many requests. Wait a moment, then tap again.",
};
const sayTrouble = (err) => toast(SAY[err.code] || "That didn’t go through. Tap again.");

// ---------- pick
// Time spent looking at the pair, not counting time in another tab.
function stopwatch() {
  let total = 0, since = document.hidden ? null : performance.now();
  const flip = () => {
    if (document.hidden) { if (since != null) total += performance.now() - since; since = null; }
    else since ??= performance.now();
  };
  document.addEventListener("visibilitychange", flip);
  return {
    read: () => Math.round(total + (since == null ? 0 : performance.now() - since)),
    stop: () => document.removeEventListener("visibilitychange", flip),
  };
}
let watch = null;

function picking() {
  const my = ++nav, s = state;
  let sending = false;
  watch?.stop();
  const onPick = async (choice) => {
    if (sending || !ready() || my !== nav) return;
    sending = true;
    const hop = v.busy(choice);
    play("pick");
    try {
      const next = await api.pick(s.sessionId, s.pair.id, choice, watch.read());
      if (my !== nav) return;
      watch.stop();
      if (!stillQuery.matches) await hop;
      if (my === nav) show(next);
    } catch (err) {
      if (my !== nav) return;
      if (outOfStep(err)) {
        const now = await resync(s);
        if (now) { jumpTo(now.km); show(now); }
        return;
      }
      sending = false;
      v.busy(null);
      sayTrouble(err);
    }
  };
  const v = ui.pickView({ state: s, onPick });
  const from = performance.now() + LOOK;
  const keymap = Object.fromEntries(Object.entries(v.keys).map(([k, fn]) => [k, () => { if (performance.now() >= from) fn(); }]));
  mount(v.el, { cls: "picking", keymap: { ...keymap, ...v.looks }, sizes: v.layout, light: ui.moodOf(s.pair.buyer) });
  setMode("pick", v);
  watch = stopwatch();
}

// ---------- guess and reveal
function guessing() {
  const my = ++nav, s = state;
  let sending = false;
  const onGuess = async (g) => {
    if (sending || !ready() || my !== nav) return;
    sending = true;
    v.busy(g);
    try {
      const { reveal, state: after } = await api.guess(s.sessionId, s.pair.id, g);
      if (my === nav) revealing(v, reveal, after);
    } catch (err) {
      if (my !== nav) return;
      if (outOfStep(err)) {
        const now = await resync(s);
        if (!now) return;
        // the guess did arrive, only the answer got lost: show it now
        const rev = now.history.find((r) => r.pairId === s.pair.id && r.round === s.round);
        if (rev && now.sessionId === s.sessionId) return revealing(v, rev, now);
        jumpTo(now.km);
        show(now);
        return;
      }
      sending = false;
      v.busy(null);
      sayTrouble(err);
    }
  };
  const before = ui.whereCars(view); // empty when the trip is resumed here
  const v = ui.guessView({ state: s, onGuess, few: statsNote?.players < FEW });
  mount(v.el, { cls: "guessing", keymap: v.keys, sizes: v.layout, light: ui.moodOf(s.pair.buyer) });
  setMode("pick", v);
  if (!stillQuery.matches) ui.rollCars(v.el, before);
}

async function revealing(v, rev, after) {
  const my = nav, still = stillQuery.matches;
  writeNote(after);
  hideToast();
  ui.preload(after.pair?.cars);
  const run = v.run(rev, still);
  const skip = () => run.skip();
  keys = { Enter: skip, " ": skip, ArrowRight: skip };
  addEventListener("pointerdown", skip);
  await run.done;
  removeEventListener("pointerdown", skip);
  if (my !== nav) return;

  // one beat: the words, the colour and the sound together
  const from = shownKm;
  state = after;
  drawHud(after, from);
  const last = after.phase === "finished";
  let moved = false;
  const go = () => {
    if (!ready() || my !== nav) return;
    if (!moved) jumpTo(rev.km);
    show(after);
  };
  const town = rev.correct && STOPS.findLast((stop) => stop.km > from && stop.km <= rev.km);
  const { next, say } = v.verdict(rev, {
    past: town ? (town.km === rev.km ? `You’re in ${town.name}.` : `Past ${town.name}.`) : "",
    mode: after.mode, maxFlats: after.maxFlats, flats: after.flats, onNext: go, still,
    nextLabel: last ? "See your trip" : "Next buyer",
  });
  live.textContent = say;
  keys = {}; // Enter and space press the button; an arrow would too easily go on to pick the next car
  readyAt = performance.now() + GUARD;
  next.focus({ preventScroll: true });
  play(rev.correct ? "right" : "wrong");

  // then the road
  const flat = !rev.correct && after.mode === "endless", held = !rev.correct && !flat;
  if (held && !scene.wait) return;
  await wait(still ? 0 : BEAT);
  if (my !== nav) return;
  moved = true;
  shownKm = rev.km;
  v.clear();
  setMood(null);
  setMode("drive");
  if (held) { onScene("wait"); return; } // something is on the road
  if (flat) { onScene("flat"); return; }
  play("drive");
  onScene("drive", from, rev.km);
  countKm(from, rev.km, still ? 0 : 1500, () => my === nav);
}

// The distance on top runs along with the road, in whole tens so that it reads like an odometer.
function countKm(from, to, ms, stillHere) {
  const t0 = performance.now();
  const step = (now) => {
    if (!stillHere()) return;
    const t = ms ? Math.min(1, Math.max(0, (now - t0) / ms)) : 1;
    if (t < 1) { ui.hudKm(hud, from + Math.round(((to - from) * t) / 10) * 10); requestAnimationFrame(step); }
    else drawHud();
  };
  requestAnimationFrame(step);
}

// ---------- result
function result({ again = false } = {}) {
  const my = ++nav, s = state;
  const daily = s.mode === "daily", late = daily && s.day < today();
  document.title = `${ui.num(s.result.km)} km | Padkos`;
  safely(() => sharing?.saveDaily(s));
  const local = sharing && safely(() => sharing.localStats());
  const here = STOPS.find((stop) => stop.name === s.result.place);
  const v = ui.resultView({
    state: s, again: again && daily, late, local, behind: here ? s.result.km - here.km : 0,
    onShare: async () => {
      const how = sharing ? await sharing.share(s, location.origin + "/").catch(() => "failed") : "failed";
      if (my !== nav) return;
      if (how === "copied") toast("Copied. Paste it anywhere.");
      if (how === "failed") toast("Not shared this time.");
    },
    onEndless: () => { if (location.hash === "#endless") enter("endless", true); else location.hash = "endless"; },
    onToday: () => { if (location.hash === "#daily") enter("daily"); else location.hash = "daily"; },
    onHome: () => { location.hash = ""; },
  });
  mount(v.el, { cls: "arrived" });
  drawHud(null);
  jumpTo(s.result.km);
  setMode("end");
  if (!again) play("arrive");
  if (v.clock) {
    const end = Date.parse(s.nextDailyAt);
    const tick = () => {
      const left = Math.max(0, Math.ceil((end - api.now()) / 1000));
      if (left > 0 || s.day >= today()) {
        ui.digits(v.clock, [left / 3600, (left / 60) % 60, left % 60].map((n) => String(Math.floor(n)).padStart(2, "0")).join(":"));
        return;
      }
      clearInterval(clockTimer);
      result({ again: true }); // midnight: now it says that today's trip is ready
    };
    clockTimer = setInterval(tick, 1000);
    tick();
  }
}

// ---------- keys and addresses
addEventListener("keydown", (e) => {
  const press = e.key === "Enter" || e.key === " ";
  const onButton = Boolean(e.target.closest?.("button:not([aria-disabled]), a"));
  // A key held down answers once. Without this, holding Enter would click the next button as soon as it gets focus.
  if (e.repeat) { if (press && onButton) e.preventDefault(); return; }
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
  if (press && onButton) return; // the browser clicks it
  if (document.querySelector("dialog[open]")) return; // a window on top has the keys
  const fn = keys[e.key] || keys[e.key.toLowerCase()];
  if (!fn) return;
  e.preventDefault();
  fn();
});

function follow({ focus = true } = {}) {
  const kind = location.hash.slice(1);
  if (kind === "daily" || kind === "endless") enter(kind);
  else home({ focus });
}
addEventListener("hashchange", () => follow());

const extras = loadExtras();
await Promise.race([extras, wait(2500)]);
follow({ focus: false });
// On a slow line the sound comes later: put its button in place without touching the game.
extras.then(() => { if (!hud.contains(document.activeElement)) drawHud(); });
