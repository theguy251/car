// Builds every screen. Only DOM and pixels here: no fetching and no game rules.
// All text goes in as text nodes, so nothing from the server is ever read as HTML.

const SVG = "http://www.w3.org/2000/svg";

export function h(spec, props, ...kids) {
  const [tag, ...classes] = spec.split(".");
  const el = document.createElement(tag || "div");
  if (classes.length) el.className = classes.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(3).filter((k) => k != null && k !== false && k !== ""));
  return el;
}

// ------------------------------------------------------------------ pixels
// Small signs, one character per game pixel. "#" takes the text colour, the other letters come from INKS.
const INKS = { k: "#1b1730", w: "#f6fafc", g: "#8d93a8", r: "#b5442a", y: "#ffcf24" };
const SIGNS = {
  up: ["....#....", "...###...", "..#####..", ".#######.", "#########", "...###...", "...###...", "...###..."],
  down: ["...###...", "...###...", "...###...", "#########", ".#######.", "..#####..", "...###...", "....#...."],
  marker: [".kkkkkkkkkkk.", "kwwwwwwwwwwwk", ".kwwwwwwwwwk.", "..kwwwwwwwk..", "...kwwwwwk...", "....kwwwk....", ".....kwk.....", "......k......"],
  more: ["#######", ".#####.", "..###..", "...#..."],
  cross: ["##...##", "###.###", ".#####.", "..###..", ".#####.", "###.###", "##...##"],
  tick: [".......##", "......###", "##...###.", "###.###..", ".#####...", "..###....", "...#....."],
  soundOn: ["...#...#..", "..##....#.", "####.#...#", "####..#..#", "####..#..#", "####..#..#", "####.#...#", "..##....#.", "...#...#.."],
  soundOff: ["...#......", "..##......", "####.#...#", "####..#.#.", "####...#..", "####..#.#.", "####.#...#", "..##......", "...#......"],
  tyre: ["...kkkkk...", ".kkkkkkkkk.", ".kkkwwwkkk.", "kkkwgwgwkkk", "kkwgwwwgwkk", "kkwwwkwwwkk", "kkwgwwwgwkk", "kkkwgwgwkkk", ".kkkwwwkkk.", ".kkkkkkkkk.", "...kkkkk..."],
  flat: ["...........", "...........", "...........", "...kkkkk...", ".kkkrrrkkk.", "kkkrgrgrkkk", "kkrgrrrgrkk", "kkrrrkrrrkk", "kkkrgrgrkkk", "kkkkkkkkkkk", "kkkkkkkkkkk"],
};

export function sign(name) {
  const rows = SIGNS[name], wide = rows[0].length, paths = {};
  rows.forEach((row, y) => {
    for (const run of row.matchAll(/([^.])\1*/g)) paths[run[1]] = `${paths[run[1]] || ""}M${run.index} ${y}h${run[0].length}v1h-${run[0].length}z`;
  });
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", `0 0 ${wide} ${rows.length}`);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", `sign ${name}`);
  svg.style.width = `calc(var(--px) * ${wide})`;
  svg.style.height = `calc(var(--px) * ${rows.length})`;
  for (const [ink, d] of Object.entries(paths)) {
    const p = document.createElementNS(SVG, "path");
    p.setAttribute("d", d);
    p.setAttribute("fill", INKS[ink] || "currentColor");
    svg.append(p);
  }
  return svg;
}

const nf = new Intl.NumberFormat("en-US");
export const num = (n) => nf.format(Math.round(n)).replace(/,/g, "\u00a0");
export const kmText = (n) => `${num(n)}\u00a0km`;
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const plural = (n, one, many = one + "s") => `${num(n)} ${n === 1 ? one : many}`;

// Jersey has no tabular figures, so numbers that count get one cell per digit. Hide the result from screen readers.
export function digits(el, text) {
  el.replaceChildren(...[...text].map((c) => (c >= "0" && c <= "9" ? h("i.d", {}, c) : c)));
  return el;
}

// ------------------------------------------------------------------ cars
const slug = (car) => car.img || `${car.make} ${car.model}`.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const carSrc = (car) => `/cars/${encodeURIComponent(slug(car))}.png`;
export const preload = (cars) => { for (const c of cars || []) new Image().src = carSrc(c); };
// "Toyota Fortuner" on the road, "Fortuner" on the button
const shortName = (car) => (car.make && car.name.startsWith(`${car.make} `) ? car.name.slice(car.make.length + 1) : car.name);

const canvas = (width, height) => Object.assign(document.createElement("canvas"), { width, height });
const mix = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
const rgb = (c) => `rgb(${c.join(" ")})`;

// What a picture tells us: the colour of the car, and where its wheels touch the road. Privacy settings may
// scramble what a canvas gives back. Then the see-through part is gone too, and every car gets the plain answer.
const looks = new Map();
function readCar(img) {
  if (looks.has(img.src)) return looks.get(img.src);
  const w = img.naturalWidth, high = img.naturalHeight;
  const out = { w, high, colour: [150, 160, 176], ground: [[w * 0.2, high - 10], [w * 0.58, high - 1], [w - 2, high - 9]] };
  try {
    const x = canvas(w, high).getContext("2d", { willReadFrequently: true });
    x.drawImage(img, 0, 0);
    const d = x.getImageData(0, 0, w, high).data;
    const solid = (cx, cy) => d[(cy * w + cx) * 4 + 3] > 127;
    let clear = 0;
    for (let i = 3; i < d.length; i += 4) if (d[i] < 128) clear++;
    if (clear > w * high * 0.08 && clear < w * high * 0.8) {
      const under = [];
      for (let cx = 0; cx < w; cx++) for (let y = high - 1; y >= 0; y--) if (solid(cx, y)) { under.push([cx, y]); break; }
      out.ground = groundLine(under);
      out.colour = mainColour(d) || out.colour;
    }
  } catch { /* keep the plain answer */ }
  looks.set(img.src, out);
  return out;
}

// The line a car stands on, from the lowest dot of every column: a string pulled tight under the car touches its wheels.
// The longest straight piece runs from the back wheel to the front wheel, however steep the photo was taken.
function groundLine(under) {
  const hull = [];
  for (const p of under) {
    while (hull.length > 1) {
      const [a, b] = hull.slice(-2);
      if ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) < 0) break;
      hull.pop();
    }
    hull.push(p);
  }
  const low = hull.reduce((best, p, i) => (p[1] > hull[best][1] ? i : best), 0);
  let rear = Math.max(0, low - 1), most = 0;
  for (let i = 0; i < low; i++) {
    const long = Math.hypot(hull[i + 1][0] - hull[i][0], hull[i + 1][1] - hull[i][1]);
    if (long > most) { most = long; rear = i; }
  }
  const line = hull.slice(rear, low + 1);
  for (let i = low + 1; i < hull.length; i++) { // on under the nose, but not up its side
    const [a, b] = [hull[i - 1], hull[i]];
    if (a[1] - b[1] > (b[0] - a[0]) * 1.1) break;
    line.push(b);
  }
  return line;
}

// The most common strong colour. If there is little of that the car is white, silver, grey or black: then the paint in the light.
function mainColour(d) {
  const strong = Array.from({ length: 12 }, () => []), pale = [];
  let all = 0;
  for (let i = 0; i < d.length; i += 4) {
    if (d[i + 3] < 128) continue;
    all++;
    const c = [d[i], d[i + 1], d[i + 2]], hi = Math.max(...c), lo = Math.min(...c), span = hi - lo;
    if (hi > 70 && span / hi > 0.36) {
      const hue = hi === c[0] ? ((c[1] - c[2]) / span + 6) % 6 : hi === c[1] ? (c[2] - c[0]) / span + 2 : (c[0] - c[1]) / span + 4;
      strong[Math.floor(hue * 2)].push(c);
    } else if (hi > 60) pale.push(c);
  }
  const light = (c) => c[0] * 0.3 + c[1] * 0.59 + c[2] * 0.11;
  const best = strong.reduce((a, b) => (b.length > a.length ? b : a));
  const from = best.length > all * 0.16 ? best : pale;
  if (!from.length) return null;
  const c = from.sort((a, b) => light(a) - light(b))[Math.floor(from.length * 0.68)];
  return light(c) < 78 ? mix(c, [170, 178, 196], 0.32) : c; // black paint would sink into the tar
}

// The shadow: a band on the road along that line.
function underneath({ w, high, ground }) {
  const svg = document.createElementNS(SVG, "svg"), p = document.createElementNS(SVG, "path");
  const from = Math.max(0, Math.round(ground[0][0]) - 5), to = Math.min(w - 1, Math.round(ground.at(-1)[0]) + 2);
  let d = "";
  for (let x = from, i = 0; x <= to; x++) {
    while (i < ground.length - 2 && x > ground[i + 1][0]) i++;
    const [a, b] = [ground[i], ground[i + 1] || ground[i]], tilt = (b[1] - a[1]) / Math.max(1, b[0] - a[0]);
    const thin = Math.max(0, 2 - Math.min(x - from, to - x)), low = Math.round(a[1] + tilt * (x - a[0])) + 2 - thin;
    const thick = Math.round(6 + 4 * Math.abs(tilt)) - 2 * thin;
    d += `M${x} ${low}v${-thick}h1v${thick}z`;
  }
  p.setAttribute("d", d);
  svg.setAttribute("viewBox", `0 0 ${w} ${high + 3}`);
  svg.setAttribute("class", "under");
  svg.append(p);
  return svg;
}

const RESIZED = "padkos:size"; // a picture arrived and takes its room: main.js lays the screen out again
function carPic(car, asked) {
  const img = h("img", { alt: "", draggable: "false" }), body = h("div.body", {}, img);
  const box = h("div.spr", {}, asked ? sign("marker") : null, body);
  img.addEventListener("load", () => {
    const read = readCar(img);
    body.style.setProperty("--w", read.w);
    body.style.setProperty("--h", read.high);
    body.prepend(underneath(read));
    box.dispatchEvent(new Event(RESIZED, { bubbles: true }));
  }, { once: true });
  // No picture of this one yet: a board at the roadside says so.
  img.addEventListener("error", () => img.replaceWith(h("div.board", {}, h("span", {}, "No photo yet"))));
  img.src = carSrc(car);
  return box;
}

// Once the make has been seen, a long name can do without it.
const brief = (car) => (car.name.length > 15 ? shortName(car) : car.name);

// The two cars, nose to nose. They stay where they are from the choice until the road moves.
function carStage(cars, { arrive, asked, mine } = {}) {
  const names = cars.map((c) => (asked ? brief(c) : c.name));
  const long = names.some((n) => n.length > 15) ? ".long" : ""; // both the same size, or one car looks more important
  const stage = h("div.stage" + (arrive ? ".arrive" : ""), { "aria-hidden": "true" }, cars.map((c, i) =>
    h(`div.car.${i ? "right" : "left"}`, { "data-key": c.key },
      carPic(c, c.key === asked),
      h("p.name.o" + long, {}, names[i]),
      c.key === mine ? h("p.mine.o", {}, "your pick") : null)));
  stage.addEventListener(RESIZED, () => {
    stage.style.setProperty("--high", Math.max(...[...stage.querySelectorAll(".body")].map((b) => Number(b.style.getPropertyValue("--h")) || 40)));
  });
  return stage;
}

/** Does this screen need more height than there is? Reads boxes, not scrollHeight: that also counts cars that are still rolling. */
export function tooTall(root) {
  let low = 0;
  for (const e of root.querySelectorAll(".btn, .facts, .name, .mine, .lot")) {
    let y = e.offsetHeight;
    if (!y) continue;
    for (let at = e; at; at = at.offsetParent) y += at.offsetTop;
    low = Math.max(low, y);
  }
  return low + 4 > innerHeight; // with the ink around the last button
}

/** Where the cars stand now, so that on the next screen they can roll from there to their new place. */
export const whereCars = (root) => new Map([...root.querySelectorAll(".car")].map((c) => {
  const b = c.querySelector(".body").getBoundingClientRect();
  return [c.dataset.key, [b.left + b.width / 2, b.bottom]];
}));
export function rollCars(root, before) {
  const px = gamePx(), snap = (v) => Math.round(v / px) * px;
  for (const c of root.querySelectorAll(".car")) {
    const was = before.get(c.dataset.key), b = c.querySelector(".body").getBoundingClientRect();
    if (!was) continue;
    const dx = was[0] - b.left - b.width / 2, dy = was[1] - b.bottom;
    if (Math.hypot(dx, dy) < px) continue;
    c.animate([1, 0.8, 0.6, 0.42, 0.26, 0.12, 0.04, 0].map((t) => ({ transform: `translate(${snap(dx * t)}px, ${snap(dy * t)}px)`, easing: "steps(1)" })), { duration: 280 });
  }
}

// The cars stand on the road just this side of the horizon, so what is on the horizon shows above and between them.
const gamePx = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--px")) || 2;
const horizonFor = (stage) => {
  const box = stage.querySelector(".spr").getBoundingClientRect();
  return Math.round(box.bottom - Math.min(box.height, 46 * gamePx() * zoomOf(stage)) * 0.78 + scrollY);
};
const zoomOf = (stage) => Number(stage.style.getPropertyValue("--zoom")) || 1;

// ------------------------------------------------------------------ top bar
export function renderHud(el, { state, next, soundOn, hasSound, onExit, onSound, onHow }) {
  const soundBtn = hasSound && h("button.icon-btn.snd", { type: "button", "aria-pressed": String(soundOn), "aria-label": "Sound", onclick: onSound }, sign(soundOn ? "soundOn" : "soundOff"));
  if (!state) { // no trip: the start, or an arrival
    el.replaceChildren(onHow ? h("button.icon-btn.text", { type: "button", onclick: onHow }, "How to play") : "", h("span.gap"), ...(soundBtn ? [soundBtn] : []));
    return;
  }
  let progress;
  if (state.maxFlats) {
    progress = h("div.tyres", { role: "img", "aria-label": `${state.flats} of ${state.maxFlats} tyres flat` },
      Array.from({ length: state.maxFlats }, (_, i) => sign(i < state.maxFlats - state.flats ? "tyre" : "flat")));
  } else {
    const total = state.totalRounds || 7;
    const right = state.history.filter((r) => r.correct).length;
    progress = h("div.pips", { role: "img", "aria-label": `Round ${Math.min(state.history.length + 1, total)} of ${total}, ${right} right so far` },
      pips(state.history, total));
  }
  el.replaceChildren(
    h("p.hud-km.o", {}, h("span.sr", {}, `${kmText(state.km)}. `), digits(h("b", { "aria-hidden": "true" }), kmText(state.km)),
      next ? h("span.next", {}, `${next.name} ${kmText(next.in)}`) : null),
    progress,
    ...(soundBtn ? [soundBtn] : []),
    h("button.icon-btn", { type: "button", "aria-label": "Stop here. Your trip is saved.", onclick: onExit }, sign("cross")),
  );
}
export const hudKm = (el, km) => { const b = el.querySelector(".hud-km b"); if (b) digits(b, kmText(km)); };

const pips = (history, total) => Array.from({ length: total }, (_, i) => {
  const r = history[i];
  return h("i" + (r ? (r.correct ? ".right" : ".wrong") : i === history.length ? ".now" : ""));
});

// ------------------------------------------------------------------ windows on top of the game
export function popup(title, kids, { button = "Close" } = {}) {
  const d = h("dialog.win.pop", { "aria-labelledby": "pop-title" },
    h("h2", { id: "pop-title", tabindex: "-1", autofocus: true }, title), h("div.pop-body", { tabindex: "0", role: "group", "aria-labelledby": "pop-title" }, kids),
    h("button.btn.main", { type: "button", onclick: () => d.close() }, button));
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
  document.body.append(d);
  d.showModal();
  return d;
}

export const howTo = () => popup("How to play", [
  h("ol.how", {},
    h("li", {}, "A buyer needs a car. Pick the one that suits them. Be honest: your pick never counts for points."),
    h("li", {}, "Guess the crowd. We name one of the two cars. Would more or fewer players pick it than the line says?"),
    h("li", {}, "Guess right and you drive, further for each one in a row. Seven gets you from Cape Town to Musina.")),
], { button: "Got it" });

// ------------------------------------------------------------------ start
export function startView({ day, dateText, daily, late, endless, onDaily, onEndless }) {
  const dailyTitle = late ? "Finish yesterday’s trip" : daily === "done" ? "See today’s trip" : daily === "open" ? "Carry on with today" : "Drive today’s trip";
  return h("div.screen.start", {},
    h("div.title", {},
      h("h1.logo", { tabindex: "-1" }, h("span.sr", {}, "Padkos"),
        h("span.letters", { "aria-hidden": "true" }, [..."PADKOS"].map((c) => h("i", { "data-c": c }, c)))),
      h("p.tag.o", {}, "Pick cars for strangers. Guess what everyone else said. Get to Musina.")),
    h("div.dock", {},
      h("button.btn.main.mode", { type: "button", onclick: onDaily }, h("b", {}, dailyTitle), h("small", {}, late ? `Day ${day - 1}. Today’s trip comes after it.` : `Day ${day}, ${dateText}. 7 rounds.`)),
      h("button.btn.mode", { type: "button", onclick: onEndless }, h("b", {}, endless === "open" ? "Carry on with endless" : "Endless"), h("small", {}, "Until your third flat tyre.")),
      h("p.small-print.o", {}, "Your picks help train a car recommender. We don’t ask your name.", h("span.so-far"), " ", h("a.link", { href: "/privacy.html" }, "Privacy"), " ", h("a.link", { href: "/credits.html" }, "Credits"))));
}
/** The title stands in the sky and the whole Golf has to fit between it and the buttons. */
export function startHorizon(el) {
  const dock = el.querySelector(".dock").getBoundingClientRect().top + scrollY;
  if (getComputedStyle(el).getPropertyValue("--shape").trim() === "wide") {
    const tag = el.querySelector(".tag").getBoundingClientRect().bottom + scrollY;
    return Math.round(Math.min(tag + 58 * gamePx(), dock - 70 * gamePx())); // with the mountain under the title
  }
  return Math.round(Math.min(innerHeight * 0.42, Math.max(innerHeight * 0.26, dock - 10 - innerWidth * 0.75)));
}
export const statsText = (s) => (s && s.picks > 0 ? ` So far: ${plural(s.picks, "pick")} from ${plural(s.players, "player")}.` : "");

// ------------------------------------------------------------------ pick
const rand = (v) => (typeof v === "number" ? `R${num(v)}` : String(v ?? ""));
const ROADS = { City: "city ", Highway: "highway ", "Gravel/farm": "gravel " };
const plugsIn = (car) => /electric|plug/i.test(car.fuelType || "");

/** The light this buyer brings (ART.md). The scene paints it, and styles.css gives both cars the same. */
export const moodOf = (b) => (b.luxury === "luxury" ? "gold" : b.luxury === "premium" ? "goldsoft" : b.area === "Gravel/farm" ? "dust" : b.use === "E-hailing" ? "dusk" : null);

// Short phrases with the part that matters in ink. The words in between are only there to make it read well.
// The buyer's window gets four at most, and only what is out of the ordinary. The last in the list is the first to go.
function needs(b, cars, all = false) {
  const wants = { premium: ["wants a ", "premium", " make"], luxury: ["wants ", "real luxury", ""] }[b.luxury];
  const chargers = cars.some(plugsIn) && b.chargers && ["", b.chargers, " chargers nearby"];
  const say = [
    ["", rand(b.budget), " to spend"],
    b.km_month && ["", `${num(b.km_month)} ${ROADS[b.area] || ""}km`, " a month"],
    (all || b.seats !== 5) && ["needs ", `${b.seats} seats`, ""],
    wants || (all && ["any ", "normal", " make"]),
    chargers,
    b.hijacking && (all || b.hijacking === "high") && ["", b.hijacking, " hijacking risk"],
    all && b.theft && ["", b.theft, " theft risk"],
  ].filter(Boolean);
  return h("ul.needs", {}, (all ? say : say.slice(0, 4)).map(([before, main, after]) => h("li", {}, before, h("b", {}, main), after)));
}

const known = (f) => f && f.value != null && f.value !== "" && !/^not (known|enough info)/i.test(f.value);

// What matters most to whom, most important first. It depends on the buyer and on whether a car plugs in, never on which
// car it favours: the picks are training data, so the screen may not lean either way.
const ROUGH = ["clearance", "drive", "boot", "power", "torque", "service_plan", "warranty"];
const MATTERS = {
  Family: ["airbags", "boot", "service_plan", "warranty", "clearance"],
  Commuting: ["service_plan", "warranty", "airbags", "boot", "popularity"],
  "E-hailing": ["service_plan", "warranty", "boot", "popularity", "airbags"],
  "Work/towing": ROUGH, Adventure: ROUGH,
};
function matters(buyer, cars) {
  const use = [...(MATTERS[buyer.use] || [])];
  if (buyer.hijacking === "high") use.splice(2, 0, "hijack");
  return [...new Set([
    ...(cars.some(plugsIn) ? ["runs", "range"] : []),
    ...(buyer.seats >= 6 ? ["seats"] : []),
    ...(moodOf(buyer)?.startsWith("gold") ? ["luxury"] : []),
    ...(buyer.area === "Gravel/farm" ? ["clearance", "drive"] : []),
    ...use,
  ])];
}

/** Everything about the two cars: what differs in rows, most important to this buyer first, and what doesn't in words. */
function compare(buyer, cars) {
  const [left, right] = cars.map((c) => [...c.facts.flatMap((f) => (f.key === "fuel_month" ? [f, { key: "runs", label: "Runs on", value: c.fuelType }] : [f])), { key: "version", label: "Version", value: c.variant }]);
  const order = matters(buyer, cars), rows = [], same = [], neither = [];
  left.forEach((a, i) => {
    const b = right[i], both = known(a) && known(b), at = order.indexOf(a.key);
    if (!known(a) && !known(b)) neither.push(a.label.toLowerCase());
    else if (a.value === b.value) same.push(SAME[a.key]?.(a.value) ?? `${a.label.toLowerCase()} ${a.value}`);
    // price and fuel, then what is known for both cars, then for one of them, and the name of the version last
    rows.push({ a, b, differs: a.value !== b.value && (known(a) || known(b)), rank: a.key === "price" ? -2 : a.key === "fuel_month" ? -1 : (a.key === "version" ? 200 : both ? 0 : 100) + (at < 0 ? 20 + i : at) });
  });
  rows.sort((x, y) => x.rank - y.rank);
  return { rows: rows.filter((r) => r.differs), top: rows.filter((r) => r.rank < 0 || (r.differs && r.rank < 200)).slice(0, 5), same, neither };
}

// Short words for a narrow table. A label or value that isn't listed is shown as the server sent it. Units are in smaller
// type than the figure, on both sides alike.
const LABELS = { "Fuel or electricity": "Fuel/charging", "Sales of the make": "Make sells", "Ground clearance": "Clearance", "Range on battery": "Battery range" };
const cell = (f) => {
  if (!known(f)) return ["Not known"];
  const [, main, note] = /^(.+?)(?: \(all of (.+)\))?$/.exec(f.value);
  if (f.key === "luxury") return [f.value.replace("Mainstream", "Normal")];
  if (f.key === "hijack") return [main.replace(/^Some signs.*/, "Some signs")];
  if (f.key === "version") return [main];
  const word = f.label.toLowerCase(), short = main.toLowerCase().endsWith(` ${word}`) ? main.slice(0, -word.length - 1) : main.replace(/ wheels$/, "");
  const [, figure, unit] = /^(R?\d[\d\s]*?)(?: ([a-z].*))?$/i.exec(short) || [];
  return [figure ? h("b", {}, figure) : short, unit && [" ", h("small", {}, unit)], note && h("small.group", {}, `all of ${note}`)]; // the whole group's sales
};

// "The same on both" is read as a sentence, so it needs whole phrases.
const SAME = {
  seats: (v) => v, airbags: (v) => v, power: (v) => v, fuel_month: (v) => `${v} on fuel or charging`,
  boot: (v) => (/^\d/.test(v) ? `${v} of boot` : v.toLowerCase()),
  service_plan: (v) => (/^\d/.test(v) ? `${v} service plan` : "no service plan"),
  warranty: (v) => `${v} of warranty`, drive: (v) => `${v.toLowerCase().replace("all four", "four").replace(" wheels", "-wheel")} drive`, luxury: (v) => `${v.toLowerCase().replace("mainstream", "normal")} make`,
  popularity: (v) => `make sells ${v}`, hijack: (v) => (/^often/i.test(v) ? "often targeted by hijackers" : "some signs of hijackers’ interest"),
  range: (v) => (/^\d/.test(v) ? `${v} on battery` : "neither plugs in"), runs: (v) => v.toLowerCase(), gearbox: (v) => `${v.toLowerCase()} gearbox`,
};

// `id` keeps the two tables apart: the one behind "All facts" is there at the same time as the short one.
function factsTable(rows, [l, r], id) {
  const value = (f, car) => h("td" + (known(f) ? "" : ".unknown"), { role: "cell", headers: `${id}-${car} ${id}-${f.key}` }, cell(f));
  const head = (car, n) => h("th", { role: "columnheader", scope: "col", id: `${id}-${n}` }, car.name);
  return h("div.table", {}, h("table", { role: "table" },
    h("colgroup", {}, h("col"), h("col.mid"), h("col")),
    h("thead", { role: "rowgroup" }, h("tr", { role: "row" }, head(l, 1), h("td", { role: "cell" }), head(r, 2))),
    h("tbody", { role: "rowgroup" }, rows.map(({ a, b }) => h("tr", { role: "row" },
      value(a, 1), h("th", { role: "rowheader", scope: "row", id: `${id}-${a.key}` }, LABELS[a.label] || a.label), value(b, 2))))));
}

const allFacts = (buyer, cars, { rows, same, neither }) => popup("All facts", [
  h("div.who", {}, h("p", {}, buyer.description), needs(buyer, cars, true)),
  factsTable(rows, cars, "all"),
  same.length ? h("p.same", {}, h("b", {}, "The same on both: "), same.join(", ") + ".") : null,
  neither.length ? h("p.same", {}, h("b", {}, "Not known for either: "), neither.join(", ") + ".") : null,
]);

export function pickView({ state, onPick }) {
  const { buyer, cars } = state.pair;
  const [l, r] = cars;
  const choice = (car, key) => {
    const text = shortName(car);
    return h("button.btn.main.choice" + (text.length > 11 ? ".long" : "") + (/\S{10}/.test(text) ? ".wordy" : ""), { type: "button", "data-choice": car.key, "aria-label": `Pick the ${car.name}`, onclick: () => onPick(car.key) },
      h("span", {}, car.name === text ? null : h("span.make", {}, car.name.slice(0, car.name.length - text.length)), text), h("kbd", { "aria-hidden": "true" }, key));
  };
  const buttons = [
    choice(l, "A"),
    h("button.btn.skip", { type: "button", "data-choice": "skip", onclick: () => onPick("skip") }, h("span", {}, "Can’t decide"), h("kbd", { "aria-hidden": "true" }, "S")),
    choice(r, "B"),
  ];
  const stage = carStage(cars, { arrive: true });
  const facts = compare(buyer, cars);
  const open = () => {
    if (all.hasAttribute("aria-disabled")) return; // the pick is on its way
    allFacts(buyer, cars, facts).addEventListener("close", () => all.focus({ preventScroll: true }));
  };
  const all = h("button.btn.all", { type: "button", "aria-haspopup": "dialog", "aria-label": "All facts about the two cars and the buyer", onclick: open }, h("span", {}, "All facts"), h("kbd", { "aria-hidden": "true" }, "F"));
  const el = h("div.screen.pick", {},
    h("div.top", {},
      h("section.win.buyer", { "aria-label": "The buyer" },
        h("h1", { tabindex: "-1" }, buyer.description),
        needs(buyer, cars),
        h("p.question" + (state.round === 1 ? "" : ".again"), {}, state.round === 1 ? ["Which car suits them? ", h("span", {}, "Be honest, no points.")] : "Which car suits them better?")),
      stage),
    h("section.win.facts", { "aria-label": "The two cars side by side" }, factsTable(facts.top, cars, "top"), all),
    h("div.bar.choose", { role: "group", "aria-label": "Your pick" }, buttons));
  return {
    el,
    keys: { ArrowLeft: () => onPick(l.key), a: () => onPick(l.key), ArrowRight: () => onPick(r.key), b: () => onPick(r.key), s: () => onPick("skip") },
    looks: { f: open }, // keys that pick nothing
    horizon: () => horizonFor(stage),
    /** The cars get twice the size and the facts large type, as far as there is room for it. On the smallest phones the title goes down a size. */
    layout() {
      const zooms = stage.clientWidth < 344 * gamePx() + 16 ? [1] : [2, 1];
      for (const [zoom, size] of [...zooms.flatMap((z) => [[z, "roomy"], [z, ""]]), [1, "snug"]]) {
        stage.style.setProperty("--zoom", zoom);
        for (const c of ["roomy", "snug"]) el.classList.toggle(c, c === size);
        if (!tooTall(el)) return;
      }
    },
    /** Shows what was pressed. Resolves when the car has had its hop. */
    busy(value) {
      hold([...buttons, all], value, "choice");
      stage.classList.remove("arrive");
      for (const c of stage.children) {
        c.classList.toggle("hop", c.dataset.key === value);
        c.classList.toggle("shrug", value === "skip");
      }
      return new Promise((ok) => setTimeout(ok, value ? 420 : 0));
    },
  };
}

// While an answer is on its way. Not `disabled`, because that would throw keyboard focus back to the page.
function hold(buttons, value, key) {
  for (const b of buttons) {
    if (value == null) b.removeAttribute("aria-disabled"); else b.setAttribute("aria-disabled", "true");
    b.classList.toggle("chosen", b.dataset[key] === value);
  }
}

// ------------------------------------------------------------------ what a share is
// Real crowd shares "picked". While few have played, the number is our model's, and every sentence says so.
export function shareLine(rev) {
  if (!rev.estimated) return `${rev.share}% of ${plural(rev.votes, "player")} picked the ${rev.askName}.`;
  if (!rev.votes) return `Our model expects ${rev.share} in 100 for the ${rev.askName}.`;
  return `About ${rev.share} in 100 for the ${rev.askName}, estimated from our model plus ${plural(rev.votes, "player")} so far.`;
}
const besideShare = (rev, name) => (rev.estimated ? `in 100 would pick the ${name}.` : `of ${plural(rev.votes, "player")} picked the ${name}.`);
export function sourceText(rev) {
  if (!rev.estimated) return "";
  return rev.votes ? `An estimate from our model plus ${plural(rev.votes, "player")} so far.` : "Our model’s estimate, no other picks yet.";
}

// ------------------------------------------------------------------ the car park
// A hundred bays on a piece of tar beside the road, one for each player in a hundred. Cars fill it row by row
// from the front, and the line is painted across it in road yellow.
const TEN = 10, CAR_W = 13, CAR_H = 7;
const TAR = "#4b4a57", TAR_DARK = "#403f4c", TAR_LIGHT = "#5c5b69", LINE = INKS.y;
// L, M and D are the paint in the light, in between and in the shade; k is ink, g a hub, w a headlight.
const MINI = {
  hatchback: ["...LLLLLL....", "..LkkLkkkL...", ".LMkkMkkkML..", ".MMMMMMMMMMLL", ".MMMMMMMMMMMw", ".DkkkDDDDkkkD", "..kgk....kgk."],
  sedan: ["....LLLLL....", "...LkkLkkL...", "LLLMkkMkkMLLL", "MMMMMMMMMMMMM", "MMMMMMMMMMMMw", "DkkkDDDDDkkkD", ".kgk.....kgk."],
  suv: [".LLLLLLLLL...", ".LkkLkkLkkL..", ".MkkMkkMkkML.", ".MMMMMMMMMMLL", ".MMMMMMMMMMMw", ".kkkkDDDkkkkD", ".kkgk...kkgk."],
  bakkie: ["......LLLL...", ".....LkkLkL..", "L...LMkkMkkL.", "LLLLLMMMMMMLL", "MMMMMMMMMMMMw", "DkkkDDDDDkkkD", ".kgk.....kgk."],
  mpv: ["LLLLLLLLL....", "LkkLkkLkkLL..", "MkkMkkMkkMkL.", "MMMMMMMMMMMML", "MMMMMMMMMMMMw", "DkkkDDDDDkkkD", ".kgk.....kgk."],
};
// They come in from the right, so they face left.
function miniCar(body, colour, bright) {
  const c = canvas(CAR_W, CAR_H), x = c.getContext("2d"), rows = MINI[(body || "").toLowerCase()] || MINI.suv;
  const lit = bright ? mix(colour, [255, 255, 255], 0.7) : colour;
  const ink = { L: rgb(mix(lit, [255, 255, 255], 0.45)), M: rgb(lit), D: rgb(mix(lit, [27, 23, 48], 0.42)), k: INKS.k, g: INKS.g, w: "#fff6d6" };
  rows.forEach((row, y) => [...row].forEach((ch, i) => { if (ink[ch]) { x.fillStyle = ink[ch]; x.fillRect(CAR_W - 1 - i, y, 1, 1); } }));
  return c;
}

const EASE = 230; // ms from the edge of the tar into the bay
function carLot(line, body) {
  const cv = h("canvas"), flag = h("b.flag.o", {}, String(line)), box = h("div.lot", { "aria-hidden": "true" }, h("div.lot-in", {}, cv, flag));
  const x = cv.getContext("2d"), ground = canvas(1, 1), g = ground.getContext("2d");
  let cw = 16, ch = 9, car = null, bright = null, count = 0, due = null, now = 0, flash = false, colour = [150, 160, 176];
  const spot = (i) => [3 + (i % TEN) * cw, 3 + (TEN - 1 - Math.floor(i / TEN)) * ch];
  const noise = (n) => { const v = Math.sin(n * 127.1) * 43758.5453; return v - Math.floor(v); };

  function build(wide, high) {
    [cw, ch] = [wide, high];
    cv.width = ground.width = TEN * cw + 7;
    cv.height = ground.height = TEN * ch + 7;
    cv.style.width = `calc(var(--px) * ${cv.width})`;
    cv.style.height = `calc(var(--px) * ${cv.height})`;
    pave();
    paint();
  }
  function pave() {
    const W = ground.width, H = ground.height;
    g.clearRect(0, 0, W, H);
    // the edge of old tar crumbles, and the ground beside it is worn
    for (let y = 0; y < H; y++) {
      const edge = y < 1 || y > H - 2 ? 3 : 0, l = edge + Math.floor(noise(y >> 1) * 2.4), rr = edge + Math.floor(noise((y >> 1) + 50) * 2.4);
      g.fillStyle = "rgb(27 23 48 / 0.32)";
      g.fillRect(0, y, W, 1);
      g.clearRect(l, y, W - l - rr, 1);
      g.fillStyle = y > H - 3 ? TAR_DARK : TAR;
      g.fillRect(l, y, W - l - rr, 1);
    }
    for (let i = 0; i < W * H / 34; i++) {
      g.fillStyle = i & 1 ? TAR_DARK : TAR_LIGHT;
      g.fillRect(4 + Math.floor(noise(i + 9) * (W - 9)), 2 + Math.floor(noise(i + 900) * (H - 5)), i % 5 ? 1 : 2, 1);
    }
    // bays: up to the line they are marked out, past it the paint has nearly gone
    for (let i = 0; i < 100; i++) {
      const [bx, by] = spot(i), top = by, low = by + ch - 1;
      if (i < line) {
        g.fillStyle = "#8b899b";
        g.fillRect(bx, top + 1, 1, ch - 2); g.fillRect(bx + cw, top + 1, 1, ch - 2); g.fillRect(bx, low, cw + 1, 1);
      } else {
        g.fillStyle = "#666474";
        g.fillRect(bx, top + 2, 1, ch - 4); g.fillRect(bx + cw, top + 2, 1, ch - 4);
      }
    }
    // the line, two dots thick, with a step where it ends inside a row
    const full = Math.floor(line / TEN), rest = line % TEN, low = 3 + (TEN - full) * ch - 1, high = low - ch, step = 3 + rest * cw, end = 3 + TEN * cw + 1;
    g.fillStyle = LINE;
    if (rest) { g.fillRect(2, high, step - 1, 2); g.fillRect(step, high, 2, ch + 2); g.fillRect(step, low, end - step, 2); }
    else g.fillRect(2, low, end - 2, 2);
    flag.style.top = `calc(var(--px) * ${low + 1})`;
  }
  function paint() {
    if (!car) { car = miniCar(body, colour); bright = miniCar(body, colour, true); }
    x.clearRect(0, 0, cv.width, cv.height);
    x.drawImage(ground, 0, 0);
    for (let i = 0; i < 100; i++) {
      const late = due ? due[i + 1] - now : i < count ? 0 : EASE;
      if (late >= EASE) break;
      const [bx, by] = spot(i), way = cv.width - bx;
      const from = late > 0 ? Math.round(way * (late / EASE) ** 1.5) : 0;
      x.drawImage(flash && i >= line ? bright : car, bx + 1 + Math.floor((cw - CAR_W) / 2) + from, by + ch - 1 - CAR_H);
    }
  }
  return {
    box, build,
    tint(c) { colour = c; car = null; paint(); },
    /** Cars arrive at the times in `when` (ms, from 1); `t` is the time now. Without them: this many are parked. */
    drive(when, t) { due = when; now = t; paint(); },
    park(n) { due = null; count = n; paint(); },
    /** Cars past the line light up when it was the right guess. */
    land(won, still) {
      if (!won || still) return;
      [60, 150, 240, 330].forEach((t, i) => setTimeout(() => { flash = i % 2 === 0; paint(); }, t));
    },
  };
}

// ------------------------------------------------------------------ guess and reveal
// The window holds the question, and later the answer. Everything else happens on the road.
export function guessView({ state, onGuess, few }) {
  const { line, ask, pair, myPick } = state;
  const { buyer, cars } = pair;
  const mine = cars.find((c) => c.key === myPick), askCar = cars.find((c) => c.key === ask.key);
  const asked = brief(askCar ?? ask);

  const stage = carStage(cars, { asked: ask.key, mine: myPick });
  const lot = carLot(line, askCar?.body);
  const pic = stage.querySelector(`[data-key="${ask.key}"] img`);
  pic?.addEventListener("load", () => lot.tint(readCar(pic).colour));

  const big = h("b.num", { "aria-hidden": "true" }), heard = h("span.sr"), title = h("h2"), loud = h("b"), words = h("p"), foot = h("p.foot");
  const answer = h("div.answer", { hidden: true }, h("div.verdict", {}, title, loud), h("div.figure", {}, big, h("div", {}, heard, words)));
  const worth = h("b", {}, kmText(state.nextKm || 0));
  const question = h("div.question-box", {},
    h("h1", { tabindex: "-1" }, `Would more or fewer than ${line} in 100 ${state.round === 1 ? "players " : ""}pick the ${asked}?`),
    h("p", {}, "Worth ", worth, few ? ". Our model estimates the answer." : state.round === 1 ? ". Where few have picked, our model estimates." : " if you’re right."),
    h("p.sr", {}, `${buyer.description}. `, mine ? `You picked the ${mine.name}.` : "You couldn’t decide."));
  const quiz = h("section.win.quiz", { "aria-label": "The question" }, question, answer, foot);
  foot.hidden = true;

  const guessBtn = (g, text, key, arrow) => h(`button.btn.main.big.${g}`, { type: "button", "data-guess": g, "aria-label": `${text} than ${line}`, onclick: () => onGuess(g) }, sign(arrow), h("span", {}, text), h("kbd", { "aria-hidden": "true" }, key));
  const buttons = [guessBtn("lower", "Lower", "L", "down"), guessBtn("higher", "Higher", "H", "up")];
  const bar = h("div.bar.guess-bar", { role: "group", "aria-label": "Your guess" }, buttons);
  const el = h("div.screen.guess", {}, quiz, lot.box, stage, bar);

  const say = (rev) => words.replaceChildren(...[besideShare(rev, asked), sourceText(rev)].filter(Boolean).map((t) => h("span", {}, t)));
  const note = (text) => { foot.textContent = text; foot.hidden = !text; };
  let phase = "ask", tail = "", sized = "";
  const show = (n) => digits(big, n + tail);

  /** How high the window gets with the longest answer, so that the lot leaves room for it from the start. */
  function answerHeight() {
    if (phase !== "ask") return quiz.offsetHeight;
    const asking = quiz.offsetHeight;
    question.hidden = true; answer.hidden = false;
    title.textContent = "No, it’s higher"; loud.textContent = "Missed by 50"; show("50");
    say({ estimated: true, votes: 20 });
    note("Your run of 2 ends. It was a good one.");
    const most = Math.max(asking, quiz.offsetHeight);
    question.hidden = false; answer.hidden = true;
    title.textContent = loud.textContent = words.textContent = big.textContent = "";
    note("");
    return most;
  }

  return {
    el,
    keys: { l: () => onGuess("lower"), ArrowLeft: () => onGuess("lower"), h: () => onGuess("higher"), ArrowRight: () => onGuess("higher") },
    horizon: () => Math.round(lot.box.getBoundingClientRect().top + scrollY - gamePx() * 7),
    /** Sizes everything for this screen. Nothing is remembered from an earlier size, so turning the phone is safe at any moment. */
    layout() {
      const key = `${innerWidth} ${innerHeight} ${gamePx()} ${document.body.classList.contains("tall")}`;
      if (key === sized && phase !== "ask") return; // the count and the answer may not move anything
      sized = key;
      quiz.classList.remove("snug");
      const px = gamePx(), room = el.clientWidth, shape = getComputedStyle(el).getPropertyValue("--shape").trim(); // set in styles.css
      const side = 86 * px + 34; // a car next to the lot
      const free = shape === "wide" ? room - 2 * side : shape === "low" ? room / 2 : room;
      const wide = Math.max(14, Math.min(17, Math.floor(((free - 34) / px - 7) / TEN)));
      lot.build(wide, 8);
      // The smallest phones with a long name: the question goes a size down before anything leaves the screen.
      if (shape === "tall" && !document.body.classList.contains("tall")) quiz.classList.toggle("snug", bar.getBoundingClientRect().bottom + scrollY > innerHeight);
      const zoom = (n) => stage.style.setProperty("--zoom", n);
      const top = shape === "low" ? 0 : quiz.getBoundingClientRect().top + answerHeight();
      const above = () => (lot.box.getBoundingClientRect().top - top) / px - (shape === "low" ? 24 : 26); // the rest is for the view
      zoom(shape === "wide" && room - lot.box.offsetWidth > 2 * (172 * px + 30) ? 2 : 1);
      if (shape === "tall" && room > 344 * px + 16) { zoom(2); if (above() < 20) zoom(1); }
      const spare = above();
      lot.build(wide, Math.max(8, Math.min(11, 8 + Math.floor(spare / TEN))));
    },
    busy(g) { hold(buttons, g, "guess"); },
    // Cars drive in one after the other, slower and slower towards the line. Returns {done, skip}.
    run(rev, still) {
      const { share } = rev;
      phase = "count";
      tail = rev.estimated ? "" : "%";
      title.textContent = `You said ${rev.guess} than ${line}`;
      say(rev);
      show(0);
      question.hidden = true;
      answer.hidden = false;
      let raf, finish;
      const done = new Promise((ok) => { finish = () => { cancelAnimationFrame(raf); lot.park(share); show(share); ok(); }; });
      if (still) { finish(); return { done, skip() {} }; }
      const base = Math.min(60, 1000 / share), at = [0, EASE];
      for (let i = 2; i <= share; i++) at.push(at[i - 1] + base + 170 * Math.exp(-(((i - line - 0.5) / 3) ** 2)));
      while (at.length <= 101) at.push(Infinity);
      let t0, n = 0;
      const step = (now) => {
        t0 ??= now;
        const t = now - t0;
        while (n < share && at[n + 1] <= t) n++;
        show(n);
        if (n < share) { lot.drive(at, t); raf = requestAnimationFrame(step); } else finish();
      };
      raf = requestAnimationFrame(step);
      return { done, skip: finish };
    },
    /** Right or wrong, all at once. */
    verdict(rev, { mode, maxFlats, flats, past, nextLabel, onNext, still }) {
      const t = verdictText(rev, { mode, maxFlats, flats, past });
      phase = "answer";
      title.textContent = t.title;
      loud.textContent = t.loud;
      heard.textContent = `${rev.share}${rev.estimated ? "" : "%"} `;
      quiz.classList.add("landed", rev.correct ? "good" : "bad");
      if (!rev.correct && !still) el.classList.add("jolt");
      lot.land(rev.correct, still);
      note(t.note);
      const next = h("button.btn.main.big", { type: "button", onclick: onNext }, h("span", {}, nextLabel));
      bar.className = "bar";
      bar.replaceChildren(next);
      bar.removeAttribute("aria-label");
      return { next, say: [`${t.title}. ${t.loud}.`, shareLine(rev), `The line was ${line}.`, t.note].filter(Boolean).join(" ") };
    },
    /** The cars pull off and the lot is left behind, so the road can move. */
    clear() { el.classList.add("gone"); },
  };
}

function verdictText(rev, { mode, maxFlats, flats, past }) {
  if (rev.correct) {
    return { title: rev.share === rev.line ? "Dead on, that counts" : `Right, it’s ${rev.share > rev.line ? "higher" : "lower"}`,
      loud: `+${kmText(rev.kmGained)}`, note: past || (rev.streak > 1 ? `${rev.streak} right in a row.` : "") };
  }
  const miss = Math.abs(rev.share - rev.line);
  const after = mode === "endless"
    ? flats >= maxFlats ? "That was the last tyre." : `Flat tyre, ${flats} of ${maxFlats}. The spare goes on.`
    : miss <= 5 ? "So close it hurts." : rev.lostStreak > 1 ? `Your run of ${rev.lostStreak} ends. It was a good one.` : "No km, but the road’s still there.";
  return { title: `No, it’s ${rev.share > rev.line ? "higher" : "lower"}`, loud: `Missed by ${miss}`, note: after };
}

// ------------------------------------------------------------------ result
export function resultView({ state, again, late, local, behind, onShare, onEndless, onToday, onHome }) {
  const r = state.result, daily = state.mode === "daily";
  const perfect = daily && r.correct === r.rounds;
  // Between two towns you are past the last one, and the scene and this text both name that town.
  const lead = r.km === 0 ? "Still in" : perfect ? "Every guess right, all the way to" : `${daily ? `Day ${state.day}: you got` : "Third flat. You got"} ${behind ? "past" : "to"}`;
  const stats = daily
    ? local && local.played > 1 ? `${plural(local.played, "daily trip")} so far, best ${kmText(local.bestKm)}. ${plural(local.streakDays, "day")} in a row.` : null
    : local && local.bestEndlessKm > r.km ? `Your best endless trip: ${kmText(local.bestEndlessKm)}.` : null;
  const log = () => popup(`${r.correct} of ${r.rounds} right`, [
    h("ol.log", {}, state.history.map((x) => h("li" + (x.correct ? ".good" : ".bad"), {},
      sign(x.correct ? "tick" : "cross"),
      h("span", {}, h("span.sr", {}, x.correct ? "Right. " : "Wrong. "), `${shareLine(x)} You said ${x.guess} than ${x.line}.`),
      h("b", {}, x.correct ? `+${kmText(x.kmGained)}` : kmText(0))))),
    stats && h("p", {}, stats)]);
  const clock = h("b.clock", { role: "timer", "aria-live": "off" }, "--:--:--");
  const el = h("div.screen.end", {},
    h("div.arrival", {},
      h("h1.o", { tabindex: "-1" }, h("small", {}, lead), " ", h("span.place", {}, r.place), " ", h("span.far", {}, kmText(r.km))),
      h("p.o", {}, r.km === 0 ? "Nice view, at least." : r.nextPlace && r.kmToNext > 0 ? `${r.nextPlace} is another ${kmText(r.kmToNext)}.` : null)),
    h("div.dock", {},
      again && !late && h("p.o.lined", {}, "You’ve already driven today. This is how it went."),
      h("button.win.strip", { type: "button", "aria-haspopup": "dialog", "aria-label": `${r.correct} of ${r.rounds} right, longest run ${r.bestStreak}. Show the rounds.`, onclick: log },
        state.history.length <= 14 ? h("span.pips", {}, pips(state.history, state.history.length)) : null,
        h("span", {}, `${r.correct} of ${r.rounds} right`), sign("more")),
      late && h("button.btn.main.big.today", { type: "button", onclick: onToday }, h("span", {}, "Today’s trip is ready")),
      h("div.acts", {},
        h("button.btn.big" + (late ? "" : ".main"), { type: "button", onclick: onShare }, h("span", {}, "Share")),
        h("button.btn.big", { type: "button", onclick: onEndless }, h("span", {}, daily ? "Endless" : "Drive again"))),
      h("p.o.lined", {}, daily && !late && h("span.next-trip", {}, "Next trip in ", clock), " ", h("button.link", { type: "button", onclick: onHome }, "Back to the start"))));
  return { el, clock: daily && !late ? clock : null };
}

// ------------------------------------------------------------------ loading and trouble
export const waitView = (text) => h("div.screen.wait", { role: "status" }, h("p.o", { tabindex: "-1" }, text, h("span.dots", { "aria-hidden": "true" }, h("i"), h("i"), h("i"))));

const TROUBLE = {
  offline: ["No signal out here", "You’re offline. Your trip is saved, so try again when you’re back online."],
  network: ["Can’t reach the server", "The connection dropped. Your trip is saved up to your last answer."],
  timeout: ["That took too long", "The server didn’t answer in time. Try again."],
  rate_limited: ["Slow down a little", "Too many requests came from your connection. Wait a moment, then try again."],
};

export function troubleView(err, { onRetry, onHome }) {
  const [title, text] = TROUBLE[err.code] || ["Something broke down", "The game hit a problem. Try again, or go back to the start."];
  const wait = err.code === "rate_limited" && err.retryAfter ? ` About ${plural(err.retryAfter, "second")}.` : "";
  return h("div.screen.stuck", {},
    h("section.win.trouble", { role: "alert" }, h("h1", { tabindex: "-1" }, title), h("p", {}, text + wait)),
    h("div.dock", {}, h("div.acts", {},
      h("button.btn.main.big", { type: "button", onclick: onRetry }, h("span", {}, "Try again")),
      h("button.btn.big", { type: "button", onclick: onHome }, h("span", {}, "Home")))));
}
