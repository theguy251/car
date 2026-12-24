// Small synthesised sounds. Off by default. The AudioContext is only made after the player has touched the page.

const KEY = "padkos.sound";
const VOLUME = 0.5;

let on = false;
try {
  on = globalThis.localStorage.getItem(KEY) === "on";
} catch { /* blocked: stays off */ }

let touched = false;
try {
  const mark = () => { touched = true; };
  for (const type of ["pointerup", "click", "keydown"]) {
    document.addEventListener(type, mark, { capture: true, passive: true, once: true });
  }
} catch { /* not in a browser */ }

/** A gain that rises to `peak` and fades to silence. */
function envelope(ctx, out, t, attack, peak, length) {
  const g = ctx.createGain();
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(peak, t + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, t + length);
  g.connect(out);
  return g;
}

function tone(ctx, out, { at, freq, to, length, peak, type = "sine", attack = 0.012 }) {
  const osc = ctx.createOscillator();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, at);
  if (to) osc.frequency.exponentialRampToValueAtTime(to, at + length);
  osc.connect(envelope(ctx, out, at, attack, peak, length));
  osc.start(at);
  osc.stop(at + length + 0.02);
}

/** A soft bell-like note: the root plus a quiet octave. */
function note(ctx, out, at, freq, length, peak) {
  tone(ctx, out, { at, freq, length, peak, type: "triangle" });
  tone(ctx, out, { at, freq: freq * 2, length: length * 0.6, peak: peak * 0.25 });
}

function noise(ctx, out, { at, length, peak, type, freq, to, q = 0.7, attack = 0.01 }) {
  const buffer = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * length), ctx.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
  const src = ctx.createBufferSource();
  src.buffer = buffer;
  const filter = ctx.createBiquadFilter();
  filter.type = type;
  filter.Q.value = q;
  filter.frequency.setValueAtTime(freq, at);
  if (to) filter.frequency.exponentialRampToValueAtTime(to, at + length);
  src.connect(filter).connect(envelope(ctx, out, at, attack, peak, length));
  src.start(at);
}

const SOUNDS = {
  // An indicator relay: tick, tock.
  pick(ctx, out, t) {
    noise(ctx, out, { at: t, length: 0.03, peak: 0.5, type: "bandpass", freq: 2100, q: 2, attack: 0.002 });
    tone(ctx, out, { at: t, freq: 900, length: 0.04, peak: 0.12, attack: 0.002 });
    noise(ctx, out, { at: t + 0.1, length: 0.03, peak: 0.35, type: "bandpass", freq: 1500, q: 2, attack: 0.002 });
    tone(ctx, out, { at: t + 0.1, freq: 650, length: 0.04, peak: 0.1, attack: 0.002 });
  },
  right(ctx, out, t) {
    note(ctx, out, t, 392, 0.35, 0.3);
    note(ctx, out, t + 0.13, 587.33, 0.55, 0.3);
  },
  // A thud, then the tyre lets go of its air.
  wrong(ctx, out, t) {
    tone(ctx, out, { at: t, freq: 130, to: 48, length: 0.28, peak: 0.55, attack: 0.006 });
    noise(ctx, out, { at: t + 0.07, length: 0.65, peak: 0.13, type: "bandpass", freq: 3200, to: 900, attack: 0.05 });
  },
  // Pull away, change up once, ease off.
  drive(ctx, out, t) {
    const length = 1.5;
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.setValueAtTime(220, t);
    filter.frequency.linearRampToValueAtTime(620, t + 0.65);
    filter.frequency.linearRampToValueAtTime(260, t + length);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t);
    g.gain.linearRampToValueAtTime(0.26, t + 0.3);
    g.gain.setValueAtTime(0.26, t + 0.8);
    g.gain.linearRampToValueAtTime(0.0001, t + length);
    filter.connect(g).connect(out);
    for (const [type, ratio] of [["sawtooth", 1], ["triangle", 1.506]]) {
      const osc = ctx.createOscillator();
      osc.type = type;
      osc.frequency.setValueAtTime(58 * ratio, t);
      osc.frequency.linearRampToValueAtTime(118 * ratio, t + 0.62);
      osc.frequency.linearRampToValueAtTime(84 * ratio, t + 0.74);
      osc.frequency.linearRampToValueAtTime(112 * ratio, t + length);
      osc.connect(filter);
      osc.start(t);
      osc.stop(t + length + 0.02);
    }
    noise(ctx, out, { at: t, length, peak: 0.05, type: "lowpass", freq: 700, attack: 0.5 });
  },
  arrive(ctx, out, t) {
    [392, 493.88, 587.33].forEach((f, i) => note(ctx, out, t + i * 0.12, f, 0.3, 0.24));
    for (const f of [392, 587.33, 783.99]) note(ctx, out, t + 0.38, f, 1, 0.16);
  },
};

/** Schedules one sound into any (also offline) audio context. */
export function schedule(ctx, out, name, at) {
  SOUNDS[name](ctx, out, at);
}

let ctx = null;
let master = null;
const playing = { engine: null, front: null };

function context() {
  if (!ctx) {
    const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
    ctx = new Ctx();
    const limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -12;
    master = ctx.createGain();
    master.gain.value = VOLUME;
    master.connect(limiter).connect(ctx.destination);
  }
  return ctx;
}

/** Fade out what still sounds, so two sounds never pile up. */
function hush(channel) {
  const old = playing[channel];
  playing[channel] = null;
  if (old) old.gain.setTargetAtTime(0, ctx.currentTime, 0.03);
}

async function start(name) {
  const c = context();
  if (c.state !== "running") {
    const asked = Date.now();
    await c.resume();
    if (Date.now() - asked > 300 || !on) return; // too late to belong to what is on screen
  }
  // The engine may run under "right"; everything else replaces what was playing.
  const channel = name === "drive" ? "engine" : "front";
  hush(channel);
  if (name === "wrong" || name === "arrive") hush("engine");
  const out = c.createGain();
  out.connect(master);
  playing[channel] = out;
  schedule(c, out, name, c.currentTime + 0.01);
}

export const sound = {
  get enabled() {
    return on;
  },
  /** Call from a click. Returns the new setting. */
  toggle() {
    on = !on;
    touched = true;
    try {
      globalThis.localStorage.setItem(KEY, on ? "on" : "off");
    } catch { /* only for this visit then */ }
    if (on) this.play("pick");
    else {
      try {
        hush("engine");
        hush("front");
      } catch { /* silent anyway */ }
    }
    return on;
  },
  play(name) {
    if (!on || !touched || !Object.hasOwn(SOUNDS, name) || globalThis.document?.hidden) return;
    start(name).catch(() => {});
  },
};
