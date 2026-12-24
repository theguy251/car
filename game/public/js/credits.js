// Fills the lists on credits.html from /credits.json. Names and titles come from other people, so they only go in as text.
import { h } from "./views.js";

const link = (href, text) => {
  let ok = false;
  try { ok = /^https?:$/.test(new URL(href, location.href).protocol); } catch { /* not an address */ }
  return ok && href ? h("a", { href, rel: "noopener" }, text) : text;
};
const line = ({ name, title, page, artist, license, licenseUrl }) => h("li", {},
  name ? h("b", {}, `${name}. `) : null,
  link(page, title?.replace(/^File:/, "") || "Photograph"), artist ? ` by ${artist}` : "", license ? [", ", link(licenseUrl, license)] : null, ".");

const show = (id, list) => document.getElementById(id).replaceChildren(...(list?.length ? list.map(line) : [h("li", {}, "Nothing here yet.")]));

async function load() {
  try {
    const res = await fetch("/credits.json");
    if (!res.ok) throw new Error(res.status);
    const all = await res.json();
    show("cars", all.cars);
    show("places", all.places);
  } catch {
    for (const id of ["cars", "places"]) {
      document.getElementById(id).replaceChildren(h("li", {}, "The list didn’t load. ", h("button.retry", { type: "button", onclick: load }, "Try again")));
    }
  }
}
load();

// The same world behind it, standing still.
import("./scene.js").then((m) => {
  const scene = m.createScene(document.getElementById("scene"), { reducedMotion: true });
  scene.setKm(0, { animate: false });
  scene.setMode("pick");
}).catch(() => {});
