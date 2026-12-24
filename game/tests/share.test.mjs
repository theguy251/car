import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

const URL_ = "https://padkos.example";
const KEY = "padkos.stats.v1";
const KM = [160, 200, 240, 280, 320, 350, 380];
const noonOn = (day) => Date.UTC(2026, 11, 23 + day, 10);

function storage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, String(v)) };
}
const blocked = { getItem() { throw new Error("SecurityError"); }, setItem() { throw new Error("SecurityError"); } };

const define = (name, value) => Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });

let copy = 0;
const load = () => import(`../public/js/share.js?${copy++}`); // a fresh module is a fresh page

function trip(pattern, extra = {}) {
  let km = 0, streak = 0;
  const history = [...pattern].map((c, i) => {
    const correct = c === "1";
    streak = correct ? streak + 1 : 0;
    const kmGained = correct ? KM[Math.min(streak, 7) - 1] : 0;
    km += kmGained;
    return { round: i + 1, correct, kmGained, km, askName: "Suzuki Swift" };
  });
  return {
    mode: "daily", day: 12, totalRounds: 7, phase: "finished", km, history,
    pair: { buyer: { description: "Thandi" } },
    result: { km, correct: history.filter((h) => h.correct).length, rounds: history.length, place: "Colesberg" },
    ...extra,
  };
}

beforeEach(() => {
  define("localStorage", storage());
  define("navigator", {});
  define("matchMedia", undefined);
  define("document", undefined);
});

test("daily text has day, distance, town, marks and url, and no spoilers", async () => {
  const { shareText } = await load();
  const text = shareText(trip("1101110"), URL_);
  assert.equal(text, "Padkos day 12\n960 km, got to Colesberg\n🏠🚗🚗🔧🚗🚗🚗🔧📍\n5/7 right 🚗, 2 wrong 🔧\n" + URL_);
  assert.doesNotMatch(text, /Suzuki|Thandi/);
});

test("perfect daily", async () => {
  const { shareText } = await load();
  const state = trip("1111111");
  state.result.place = "Musina";
  assert.equal(shareText(state, URL_),
    "Padkos day 12\n1,930 km, all the way to Musina!\n🏠🚗🚗🚗🚗🚗🚗🚗🏁\n7/7 right 🚗\n" + URL_);
});

test("zero daily", async () => {
  const { shareText } = await load();
  const text = shareText(trip("0000000"), URL_);
  assert.match(text, /\n0 km, never left Cape Town\n🏠🔧🔧🔧🔧🔧🔧🔧📍\n0\/7 right 🚗, 7 wrong 🔧\n/);
});

test("endless shortens long runs", async () => {
  const { shareText } = await load();
  const state = trip("1".repeat(12) + "0101" + "0", { mode: "endless", day: null, totalRounds: null });
  state.result.place = "Dodoma";
  assert.equal(shareText(state, URL_),
    "Padkos endless\n4,150 km, got to Dodoma\n🏠 🚗×12 🔧 🚗 🔧 🚗 🔧 📍\n14 right 🚗, 3 flat tyres 🔧\n" + URL_);
});

test("odd states don't throw", async () => {
  const { shareText, saveDaily } = await load();
  for (const s of [undefined, null, {}, { history: null, result: null }]) {
    assert.match(shareText(s), /^Padkos/);
    saveDaily(s);
  }
});

test("streaks: in a row, still alive the next day, broken by a gap", async () => {
  const { saveDaily, localStats } = await load();
  for (const day of [1, 2, 3]) saveDaily(trip("1100000", { day }));
  assert.deepEqual(localStats(noonOn(3)), { played: 3, streakDays: 3, bestKm: 360, bestEndlessKm: 0 });
  assert.equal(localStats(noonOn(4)).streakDays, 3);
  assert.equal(localStats(noonOn(5)).streakDays, 0);
  saveDaily(trip("1000000", { day: 6 }));
  assert.deepEqual(localStats(noonOn(6)), { played: 4, streakDays: 1, bestKm: 360, bestEndlessKm: 0 });
});

test("the day changes at midnight South African time", async () => {
  const { saveDaily, localStats } = await load();
  saveDaily(trip("1", { day: 1 }));
  assert.equal(localStats(Date.UTC(2026, 11, 25, 21, 59)).streakDays, 1); // still day 2
  assert.equal(localStats(Date.UTC(2026, 11, 25, 22, 0)).streakDays, 0); // day 3
});

test("same day again changes nothing; an unfinished daily isn't saved", async () => {
  const { saveDaily, localStats } = await load();
  saveDaily(trip("11", { day: 1, phase: "pick" }));
  assert.equal(localStats(noonOn(1)).played, 0);
  saveDaily(trip("1100000", { day: 1 }));
  saveDaily(trip("1100000", { day: 1 }));
  saveDaily(trip("1111111", { day: 1 }));
  assert.deepEqual(localStats(noonOn(1)), { played: 1, streakDays: 1, bestKm: 360, bestEndlessKm: 0 });
});

test("endless keeps the best and doesn't touch the daily numbers", async () => {
  const { saveDaily, localStats } = await load();
  const endless = { mode: "endless", day: null };
  saveDaily(trip("1111000", endless));
  saveDaily(trip("1000", endless));
  assert.deepEqual(localStats(noonOn(1)), { played: 0, streakDays: 0, bestKm: 0, bestEndlessKm: 880 });
  assert.equal((await load()).localStats(noonOn(1)).bestEndlessKm, 880); // after a reload
});

test("blocked storage: works for this visit", async () => {
  const cases = [() => define("localStorage", blocked), () => define("localStorage", undefined),
    () => Object.defineProperty(globalThis, "localStorage", { get() { throw new Error("SecurityError"); }, configurable: true })];
  for (const block of cases) {
    block();
    const { saveDaily, localStats } = await load();
    assert.equal(localStats(noonOn(1)).played, 0);
    saveDaily(trip("1", { day: 1 }));
    saveDaily(trip("1", { day: 2 }));
    assert.deepEqual(localStats(noonOn(2)), { played: 2, streakDays: 2, bestKm: 160, bestEndlessKm: 0 });
  }
});

test("corrupted storage: keeps what is valid, recovers from the rest", async () => {
  for (const bad of ["{oops", "null", "7", "[]", '"x"', '{"days":5}', '{"days":null,"bestEndlessKm":"far"}',
    '{"days":{"x":1,"-3":2,"2":"far","0":9}}']) {
    define("localStorage", storage({ [KEY]: bad }));
    const { saveDaily, localStats } = await load();
    assert.deepEqual(localStats(noonOn(1)), { played: 0, streakDays: 0, bestKm: 0, bestEndlessKm: 0 }, bad);
    saveDaily(trip("1", { day: 1 }));
    assert.equal(localStats(noonOn(1)).played, 1, bad);
  }
  define("localStorage", storage({ [KEY]: '{"days":{"1":160,"2":"far"},"bestEndlessKm":400}' }));
  const { localStats } = await load();
  assert.deepEqual(localStats(noonOn(1)), { played: 1, streakDays: 1, bestKm: 160, bestEndlessKm: 400 });
});

test("share: sheet on touch, clipboard elsewhere, cancelling copies nothing", async () => {
  const { share } = await load();
  const copied = [];
  const clipboard = { writeText: async (t) => { copied.push(t); } };
  const fail = (name) => async () => { throw Object.assign(new Error(name), { name }); };
  const state = trip("1101110");

  define("navigator", { share: async () => {}, clipboard });
  assert.equal(await share(state, URL_), "copied"); // a mouse, so no share sheet
  assert.equal(copied.length, 1);

  define("matchMedia", () => ({ matches: true }));
  assert.equal(await share(state, URL_), "shared");
  define("navigator", { share: fail("AbortError"), clipboard });
  assert.equal(await share(state, URL_), "failed");
  assert.equal(copied.length, 1);
  define("navigator", { share: fail("NotAllowedError"), clipboard });
  assert.equal(await share(state, URL_), "copied");
  define("navigator", { clipboard: { writeText: fail("NotAllowedError") } });
  assert.equal(await share(state, URL_), "failed");
  define("navigator", undefined);
  assert.equal(await share(state, URL_), "failed");
});

test("sound: off by default, remembered, silent without audio support", async () => {
  const { sound } = await import("../public/js/sound.js?a");
  assert.equal(sound.enabled, false);
  sound.play("pick");
  assert.equal(sound.toggle(), true);
  for (const name of ["pick", "right", "wrong", "drive", "arrive", "nonsense", undefined]) sound.play(name);
  assert.equal((await import("../public/js/sound.js?b")).sound.enabled, true);
  assert.equal(sound.toggle(), false);
  define("localStorage", blocked);
  const { sound: s } = await import("../public/js/sound.js?c");
  assert.equal(s.enabled, false);
  assert.equal(s.toggle(), true);
});
