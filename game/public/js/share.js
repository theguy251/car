// Share text and local statistics. Nothing here may throw: a blocked localStorage or clipboard is normal.

const KEY = "padkos.stats.v1";
const DAY_MS = 86400000;
const DAY_ZERO = Date.UTC(2026, 11, 23); // day 1 = 2026-12-24, South African time
const SAST_MS = 2 * 3600000;

const RIGHT = "🚗";
const FLAT = "🔧";

const whole = (n) => (Number.isFinite(n) && n > 0 ? Math.round(n) : 0);
const thousands = (n) => String(n).replace(/\B(?=(\d{3})+$)/g, ",");
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** Endless trips can be long, so runs of the same mark are shortened: 🚗×12 🔧 🚗×5 */
function runs(marks) {
  const out = [];
  for (const mark of marks) {
    const last = out[out.length - 1];
    if (last && last.mark === mark) last.n++;
    else out.push({ mark, n: 1 });
  }
  return out.map(({ mark, n }) => (n > 1 ? `${mark}×${n}` : mark)).join(" ");
}

/** The result to post. Has no car or buyer names, so it can't spoil the daily. */
export function shareText(state, url) {
  const s = state || {};
  const history = Array.isArray(s.history) ? s.history : [];
  const result = s.result || {};
  const km = whole(result.km ?? s.km);
  const right = history.filter((r) => r && r.correct).length;
  const flats = history.length - right;
  const marks = history.map((r) => (r && r.correct ? RIGHT : FLAT));
  const place = typeof result.place === "string" ? result.place : "";
  const endless = s.mode === "endless";
  const perfect = !endless && history.length === 7 && flats === 0;

  let distance = `${thousands(km)} km`;
  if (km === 0) distance += ", never left Cape Town";
  else if (perfect) distance += `, all the way to ${place || "Musina"}!`;
  else if (place) distance += `, got to ${place}`;

  const title = endless ? "Padkos endless" : Number.isInteger(s.day) ? `Padkos day ${s.day}` : "Padkos";
  const road = endless ? runs(marks) : marks.join("");
  // This line also explains the marks to people who have never played.
  const score = endless
    ? `${right} right ${RIGHT}, ${count(flats, "flat tyre", "flat tyres")} ${FLAT}`
    : `${right}/${s.totalRounds || history.length} right ${RIGHT}` + (flats ? `, ${flats} wrong ${FLAT}` : "");

  const lines = [title, distance];
  if (marks.length) lines.push(`🏠${endless ? " " : ""}${road}${endless ? " " : ""}${perfect ? "🏁" : "📍"}`, score);
  if (url) lines.push(String(url));
  return lines.join("\n");
}

function isTouch() {
  try {
    return globalThis.matchMedia("(pointer: coarse)").matches;
  } catch {
    return false;
  }
}

/** For browsers without the clipboard API, and for plain http. */
function copyOldWay(text) {
  let box = null;
  const doc = globalThis.document;
  const before = doc?.activeElement;
  try {
    box = doc.createElement("textarea");
    box.value = text;
    box.readOnly = true;
    box.setAttribute("aria-hidden", "true");
    box.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px";
    // Everything outside an open modal dialog is inert and can't be selected.
    const dialogs = doc.querySelectorAll("dialog[open]");
    (dialogs[dialogs.length - 1] || doc.body).appendChild(box);
    box.focus({ preventScroll: true });
    box.select();
    box.setSelectionRange(0, text.length);
    return doc.execCommand("copy") === true;
  } catch {
    return false;
  } finally {
    try {
      box?.remove();
      before?.focus?.({ preventScroll: true });
    } catch { /* nothing to restore */ }
  }
}

/** Call from a click. "failed" also means the player closed the share sheet; nothing is copied then. */
export async function share(state, url) {
  try {
    const text = shareText(state, url);
    const nav = globalThis.navigator;
    if (isTouch() && typeof nav?.share === "function") {
      try {
        // The URL is already in the text; passing it separately makes WhatsApp show it twice.
        await nav.share({ text });
        return "shared";
      } catch (err) {
        if (err?.name === "AbortError") return "failed";
      }
    }
    try {
      await nav.clipboard.writeText(text);
      return "copied";
    } catch {
      return copyOldWay(text) ? "copied" : "failed";
    }
  } catch {
    return "failed";
  }
}

// ---- local statistics: { days: { "<day number>": km }, bestEndlessKm } ----

let memory = null; // used while localStorage can't be written, so the numbers are right until the tab closes

function read() {
  if (memory) return memory;
  const clean = { days: {}, bestEndlessKm: 0 };
  try {
    const raw = JSON.parse(globalThis.localStorage.getItem(KEY));
    for (const [day, km] of Object.entries(raw?.days || {})) {
      if (/^[1-9]\d{0,5}$/.test(day) && Number.isFinite(km)) clean.days[day] = whole(km);
    }
    clean.bestEndlessKm = whole(raw?.bestEndlessKm);
  } catch { /* blocked or corrupted: start clean */ }
  return clean;
}

function write(data) {
  try {
    globalThis.localStorage.setItem(KEY, JSON.stringify(data));
    memory = null;
  } catch {
    memory = data;
  }
}

/** Save a finished daily (the first result of a day counts), or the best distance of an endless trip. */
export function saveDaily(state) {
  if (!state) return;
  const km = whole(state.result?.km ?? state.km);
  const data = read();
  if (state.mode === "endless") {
    if (km <= data.bestEndlessKm) return;
    data.bestEndlessKm = km;
  } else {
    if (state.phase !== "finished" || !Number.isInteger(state.day) || state.day < 1) return;
    if (Object.hasOwn(data.days, state.day)) return;
    data.days[state.day] = km;
  }
  write(data);
}

/** streakDays stays alive until a whole day was missed, so yesterday's streak still shows today. */
export function localStats(now = Date.now()) {
  const { days, bestEndlessKm } = read();
  const played = Object.keys(days).map(Number).sort((a, b) => b - a);
  const today = Math.floor((now + SAST_MS - DAY_ZERO) / DAY_MS);
  let streakDays = 0;
  if (played.length && played[0] >= today - 1) {
    while (played[streakDays] === played[0] - streakDays) streakDays++;
  }
  return { played: played.length, streakDays, bestKm: Math.max(0, ...Object.values(days)), bestEndlessKm };
}
