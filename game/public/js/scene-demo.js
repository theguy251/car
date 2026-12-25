// Only for scene-demo.html: every place, mode, move and mood of the scene. Players never download this.
// ?still turns reduced motion on. window.demo is for tests.
import { STOPS } from "./route.js";
import { createScene } from "./scene.js";
import { REGIONS } from "../places/world.js";

const still = new URLSearchParams(location.search).has("still") || matchMedia("(prefers-reduced-motion: reduce)").matches;
const scene = createScene(document.getElementById("scene"), { route: { stops: STOPS }, reducedMotion: still });
let at = 0, streak = 0;
const button = (box, text, fn) => { const b = document.createElement("button"); b.textContent = text; b.onclick = fn; document.getElementById(box).append(b); };
for (const m of ["attract", "pick", "guess", "drive", "end"]) button("moves", m, () => scene.setMode(m));
button("moves", "Right guess", () => { const d = [160, 200, 240, 280, 320, 350, 380][Math.min(streak++, 6)]; scene.setMode("drive"); scene.drive(at, at + d); at += d; });
button("moves", "Flat tyre", () => { streak = 0; scene.setMode("guess"); scene.flat(); });
button("moves", "Donkeys", () => { scene.setMode("guess"); scene.wait(); });
for (const r of REGIONS) button("towns", r.id, () => { at = r.km + 5; scene.setKm(at); });
for (const m of ["daylight", "gold", "goldsoft", "dust", "dusk"]) button("moods", m, () => scene.setMood(m)); // "daylight" is no mood, so none
window.demo = { scene, REGIONS };
