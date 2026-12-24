// What the world is made of: the land along the road, the things beside it, and the letters on the signs.
// The colours were read from the photographs (see tools/pixelate.py); the pictures are the PNGs next to this file.

/** "c79a58" as the scene stores it: 0xAABBGGRR. */
const hex = (s) => { const n = parseInt(s, 16); return (0xff000000 | ((n & 255) << 16) | (n & 0xff00) | (n >> 16)) >>> 0; };
const list = (s) => s.split(" ").map(hex);
const dim = (c, k) => { let o = 0xff; for (const s of [16, 8, 0]) o = (o << 8) | Math.round(((c >> s) & 255) * k); return o >>> 0; };
const bands = (s, k = 0.9) => { const a = list(s); return [a, a.map((c) => dim(c, k))]; };

/**
 * tall   height in road units (half a road width, about 5 m, and drawn larger than life)
 * out    how far from the middle of the road it stands at least
 * tree   on a wide screen it stands far out
 * wide   width of its shadow as a share of its own
 */
export const THINGS = {
  windpump: { tall: 2.3, wide: 0.4, out: 3 }, dam: { tall: 1.15, wide: 0.7, out: 3 }, spire: { tall: 3.2, wide: 0.9, out: 3 },
  tree: { tall: 2.1, tree: true, wide: 0.9, out: 2.7 }, tree2: { tall: 2.2, tree: true, wide: 0.5, out: 2.7 },
  baobab: { tall: 2.9, tree: true, wide: 0.4, out: 2.3 }, baobab2: { tall: 2.9, tree: true, wide: 0.6, out: 2.6 }, baobab3: { tall: 2.2, tree: true, wide: 0.4, out: 2.1 },
  poplar: { tall: 2.7, tree: true, wide: 0.9, out: 2.9 }, acacia: { tall: 1.1, wide: 0.9, out: 2.4 }, rocks: { tall: 1.7, wide: 1, out: 2.4 }, rock: { tall: 0.3, wide: 1 },
  donkey: { tall: 0.62, out: 1.7 }, donkey2: { tall: 0.9, out: 1.7, wide: 0.6 }, donkeys: { tall: 0.72, out: 1.8 }, camel: { tall: 1.05, out: 1.7 }, camels: { tall: 1.1, out: 1.9 },
  scrub1: { tall: 0.24 }, scrub2: { tall: 0.19 }, scrub3: { tall: 0.13 }, scrub4: { tall: 0.2 },
  grass1: { tall: 0.17, bare: true }, grass2: { tall: 0.17, bare: true }, grass3: { tall: 0.17, bare: true },
  truckf: { tall: 1.3 }, taxi: { tall: 1 }, pole: { tall: 2.1, bare: true }, sign: { tall: 1.2, bare: true }, wheel: { tall: 0.22 },
};

// id: also the name of its horizon. km: where it starts. mark: from where to where its landmark is, in pixels from the middle of the
// horizon; on a wide screen no tree stands in front of it. sky: top and bottom. ground: four tones, dark to light, patch: the same for the
// other growth between it, tile: 0 scrub,
// 1 grass, 2 sand, 3 meadow. cloudX: which part of the clouds. tar: two bands, then the same worn smooth by wheels. rows: what stands beside the road, the
// higher `thin` the less often. tufts: what grows by the edge. poles: on which side. pose: what you see where the car stops,
// as [thing, sideways, ahead, mirrored].
export const REGIONS = [
  { id: "cape", km: 0, mark: [-95, 58], sky: list("5f9fd8 b9dcf0"), cloud: "cloud1", cloudX: 104, cloudUp: 4, ground: bands("4f6420 61761f 74822b 8f9a48", 0.88), patch: bands("6b652a 82783a 978c4a b0a45e", 0.88), verge: list("a08a52 937e4a"), tar: list("55545c 4e4d55 5b5a62 545359"), tile: 3, rows: ["tree2", "tree"], thin: 2.4, tufts: ["grass2", "scrub3"], poles: 1, pose: [["tree2", -3.8, 11]] },
  { id: "hex", km: 90, sky: list("5aa6f2 b8e0fb"), cloud: "cloud2", cloudX: -40, ground: bands("545f2a 636a35 727840 838648", 0.9), patch: bands("5e582c 706638 847845 978a50", 0.9), verge: list("b08a4e a47f46"), tar: list("55565f 4e4f58 5b5c65 54555d"), tile: 1, rows: ["tree2", "poplar", "tree"], thin: 1.9, tufts: ["grass2", "scrub3", "grass3"], pose: [["poplar", -3.9, 14]] },
  { id: "karoo", km: 230, sky: list("4f8cec a5d2fb"), cloud: null, ground: bands("80654d 90755a 9d8265 b0977a", 0.9), patch: bands("6e5a4a 7f6b58 8f7a67 a58e82", 0.9), verge: list("bb9a72 af8e68"), tar: list("55556a 4d4d61 5c5c71 545469"), tile: 0, rows: ["windpump", "donkey"], thin: 5, tufts: ["scrub1", "scrub2", "scrub3", "scrub4"], poles: -1, pose: [["windpump", 2.6, 10]] },
  { id: "beaufort", km: 430, mark: [-80, 55], sky: list("4a7ec4 a9cdec"), cloud: "cloud2", cloudX: 40, cloudFlip: true, ground: bands("7f632e 8e7335 9a7f41 ab8c50", 0.9), patch: bands("6b552c 7d6432 8f7038 a1803f", 0.9), verge: list("b08d5c a48253"), tar: list("55555f 4d4d57 5c5c66 54545e"), tile: 0, rows: ["windpump", "donkeys", "tree2"], thin: 4, tufts: ["scrub1", "scrub2", "scrub4", "grass3"], poles: 1, pose: [["spire", -3, 12]] },
  { id: "colesberg", km: 690, mark: [-70, 88], sky: list("7db8d6 cfe6ec"), cloud: "cloud1", cloudX: 60, cloudFlip: true, ground: bands("a07838 b1864a be9150 cb9d5c", 0.9), patch: bands("8c7438 a08644 b3974f c2a65c", 0.9), verge: list("94744a 896a42"), tar: list("4a4a5a 454556 515161 4c4c5d"), tile: 1, rows: ["windpump", "donkey", "poplar"], thin: 5, tufts: ["grass3", "scrub3"], poles: -1, pose: [["windpump", 2.5, 9]] },
  { id: "free", km: 930, sky: list("4a7fd0 b4d9f4"), cloud: "cloud1", cloudX: -70, ground: bands("a08a42 b39b4b bfa652 cfb65f", 0.9), patch: bands("88803a 9a9045 aa9c4d baab58", 0.9), verge: list("a5854f 987a48"), tar: list("605f64 58575c 67666b 5f5e63"), tile: 1, rows: ["tree2", "poplar", "dam", "poplar"], thin: 3, tufts: ["grass1", "grass3"], poles: 1, pose: [["dam", -3.2, 11], ["windpump", -3.1, 12.5]] },
  { id: "joburg", km: 1330, mark: [-82, 58], sky: list("3f78b4 a8cbe6"), cloud: "cloud1", cloudX: 70, ground: bands("72622c 8a7138 9a814f b09a5e", 0.88), patch: bands("5c6030 6d6e38 7e7d43 908c50", 0.88), verge: list("a56f4a 986542"), tar: list("56555c 4e4d54 5d5c63 55545b"), tile: 3, rows: ["tree2", "tree"], thin: 3, tufts: ["grass2", "grass3"], pose: [["tree2", -3.6, 12]] },
  { id: "limpopo", km: 1560, mark: [-76, 80], sky: list("7fb2dc d9ecf4"), cloud: "cloud2", cloudX: 10, ground: bands("5d6829 6d7432 7e7d3b 959345", 0.9), patch: bands("766a32 877a3c 988a48 aa9a55", 0.9), verge: list("b06a3c a26035"), tar: list("8f6458 865c51 976b5f 8d6357"), tile: 1, rows: ["tree", "tree2"], thin: 1.6, tufts: ["grass2", "grass3"], pose: [["tree", 3.6, 11]] },
  { id: "musina", km: 1860, sky: list("6fa3e0 d3e4f2"), cloud: null, ground: bands("a8561f b7642a c37436 d18645", 0.92), patch: bands("934a1d a45825 b5682f c67a3e", 0.92), verge: list("c8703a b9652f"), tar: list("6b5a58 635250 726160 6a5957"), tile: 2, rows: ["baobab", "baobab2", "baobab3", "donkeys"], thin: 1.8, tufts: ["grass1", "scrub3", "scrub4"], poles: -1, pose: [["baobab", -2.8, 9.5], ["baobab2", 3.8, 13]] },
  // Beyond Musina, for the endless game.
  { id: "zimbabwe", km: 2200, mark: [-48, 42], sky: list("5f86c0 b9cfe0"), cloud: null, ground: bands("9a7f3e ab8f48 bfa353 d0b660", 0.9), patch: bands("85773a 978742 a9964c bba857", 0.9), verge: list("b0713a a26634"), tar: list("55504e 4d4846 5c5755 54504d"), tile: 1, rows: ["tree2", "tree"], thin: 3.2, tufts: ["grass1", "grass3"], poles: 1, pose: [["tree", 3.6, 11]] },
  { id: "savanna", km: 3400, sky: list("5fa0dc cfe4ee"), cloud: "cloud1", cloudX: 20, cloudFlip: true, ground: bands("93803a a59144 b9a550 c9b661", 0.9), patch: bands("787a38 8a8a41 9b984a aea655", 0.9), verge: list("b0713a a26634"), tar: list("5b5654 534e4c 625d5b 5a5553"), tile: 1, rows: ["acacia", "acacia", "tree2"], thin: 2, tufts: ["grass1", "grass3"], pose: [["acacia", -2.9, 9]] },
  { id: "nubia", km: 7200, sky: list("a9b6cc e6dfd2"), cloud: null, ground: bands("cf9d56 dcab62 e8b96f f3c980", 0.94), patch: bands("c4924d d09f58 dcac64 e9bc74", 0.94), verge: list("c89048 bb8541"), tar: list("555a5a 4d5252 5c6161 545959"), tile: 2, rows: ["camel", "camels", "rocks"], thin: 3.4, tufts: ["rock", "scrub3", null], pose: [["camel", 2.2, 8], ["rocks", -3.6, 12]] },
  { id: "giza", km: 9600, sky: list("6d97cc e2dccb"), cloud: null, ground: bands("c39a5c d0a868 dcb575 e8c385", 0.94), patch: bands("b78f54 c49c5f d0a96b dcb67a", 0.94), verge: list("bd8f52 b0844b"), tar: list("5b5857 53504f 625f5e 5a5756"), tile: 2, rows: ["camels", "camel"], thin: 3.6, tufts: ["rock", null, null, null], pose: [["camels", 2.6, 8]] },
];

for (const r of REGIONS) r.grain = [dim(r.tar[0], 0.93), dim(r.tar[1], 0.93)];

// Capitals and figures, five dots high, for the signs.
const DOTS = `A.#.#.#####.##.# B##.#.###.#.###. C.###..#..#...## D##.#.##.##.###. E####..##.#..### F####..##.#..#.. G.###..#.##.#.## H#.##.#####.##.# I##### J..#..#..##.#.#.
K#.##.###.#.##.# L#..#..#..#..### M#...###.###.#.##...##...# N#..###.##.###..##..# O.#.#.##.##.#.#. P##.#.###.#..#.. R##.#.###.#.##.# S.###...#...###. T###.#..#..#..#. U#.##.##.##.#### V#.##.##.##.#.#. W#...##...##.#.##.#.#.#.#. X#.##.#.#.#.##.# Y#.##.#.#..#..#. Z###..#.#.#..###
0####.##.##.#### 1.#.##..#..#.### 2##...#.#.#..### 3##...#.#...###. 4#.##.####..#..# 5####..##...###. 6.###..####.#### 7###..#.#..#..#. 8####.#####.#### 9####.####..###.`;
export const GLYPHS = Object.fromEntries(DOTS.split(/\s+/).map((g) => { const w = (g.length - 1) / 5; return [g[0], Array.from({ length: 5 }, (_, i) => g.slice(1 + i * w, 1 + (i + 1) * w))]; }));
