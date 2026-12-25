// The pages with only text: the same world as in the game behind them, standing still.
import("./scene.js").then((m) => {
  const scene = m.createScene(document.getElementById("scene"), { reducedMotion: true });
  scene.setKm(0, { animate: false });
  scene.setMode("pick");
}).catch(() => {});
