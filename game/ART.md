# Padkos: how it looks

**A 16-bit road racer made from real photographs.** The cars are the real cars and the places are the real
places, cut out and brought down to a few dozen pixels. Everything sits in one world on one pixel grid, and the
road never stops. It is a game that you happen to pick cars in, not a form with a picture on top.

The first version looked AI-made: flat cartoon scenery, the same blue drawing for every car, rounded cards
inside rounded cards, one flat mustard background, no typeface of its own. None of that comes back.

## The grid
- One game pixel is `--px` CSS pixels: 2 on phones, 3 or more on big screens, always a whole number. The scene,
  the sprites, borders, bevels, gaps and type all land on it. `image-rendering: pixelated`.
- Never mix pixel sizes. A sprite is never scaled by anything but a whole number of game pixels.

## Pictures
- Cars: `public/cars/<slug>.png`, front three-quarter, facing right, at most 84 game pixels wide. All
  silhouettes cover about the same area, or a photo from close by would make a small car look big. Mirror the left or
  right one with CSS so that the two face each other. No drawn cars, except
  the hundred tiny ones on the guess screen's parking lot: at 13 pixels a photograph is only a smear.
- Places: real photographs along the N1, cropped to the horizon band, about 24 colours. No drawn scenery,
  apart from the road itself, the ground bands, and the sky's flat steps of colour.
- The player's car is a Citi Golf seen from behind, loaded for a trip.
- Every photograph is credited, with its licence, on `photos.html`, which `credits.html` links to.

## Type
Jersey (OFL, self-hosted: fonts/jersey10.woff2, jersey20.woff2) and nothing else. Jersey 10 everywhere, Jersey 20 only for
longer reading (about, credits). Jersey 10 has one dot per CSS pixel at 18.667px, so its sizes are 18.667, 28, 37.333, 56, 74.667
and so on; nothing smaller. Sentence case; capitals only for the title and tiny labels on the scene.

## Colour
Taken from the photographs: Karoo sky, tar, red soil, dry grass. Ink is a dark aubergine, never pure black.
One loud colour, the yellow line on the side of a South African road, and only for what you can press or have
just won. Daylight, unless the buyer brings another light (see below). No neon, no glow, no scanlines, no CRT effects,
no purple gradients.

## The buyer's light
The buyer changes the light on the whole scene, from the moment the pair comes up until the road moves on:
- `gold`, wants real luxury: golden hour, a few pixel sparkles, and a frame of old gold around the buyer's window. Old gold
  is not the button yellow.
- `goldsoft`, wants a premium make: the same, fainter.
- `dust`, gravel and farm roads: dry, pale light and haze at the horizon.
- `dusk`, e-hailing drivers: just after sunset, with a few lights in the distance.
- Everyone else keeps plain daylight.

The scene does this in its own pixels, not with a see-through layer, and changes over pixel by pixel. Windows, facts and
buttons keep their colours, so they stay easy to read. Both cars always get exactly the same light: the picks train a model.

## The world behind everything
The scene is one canvas that fills the whole screen; the interface sits on top of it. It publishes `--px` and `--horizon`
(CSS pixels from the top) on `:root`. Modes: `attract` (start screen: driving by itself), `pick` (parked at the roadside, no
player car, room for the two cars on the shoulder), `guess`, `drive`, `end` (arrived: the place shown well).
Scene API: `createScene(el, {route, reducedMotion}) -> { setMode(mode), setMood(mood), setKm(km, {animate}), drive(from, to) -> Promise,
flat() -> Promise, wait() -> Promise, destroy() }`. wait(): a wrong guess on the daily trip, donkeys cross in front of the
standing car. drive(), flat() and wait() take at most 1.8 s, everything can be interrupted, and every promise resolves.

## Windows and buttons
Text sits in game windows: a flat, cool, pale fill (daylight on paper, not cream), a one-pixel ink outline with the corner pixels missing, a one-pixel light
edge on top. One style everywhere. No rounded corners, no blurred shadows, no window inside a window. Text
straight on the scene gets a one-pixel ink outline. A pressed button moves down one game pixel and loses its light edge.

## Motion
Stepped, like a console: sprites move by whole game pixels and windows open in 3 or 4 steps. The road is the one
smooth thing. Nothing fades or floats up. Reduced motion: the road stands still and windows just appear.

## Must stay
The rules, the copy's honesty about estimates, one table with both cars, nothing that marks one car as better,
keyboard and screen reader use, contrast AA, 320 px without sideways scroll, and the strict CSP.
