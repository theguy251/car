# Padkos: game spec (the contract between all parts)

Padkos is a public browser game. You see a made-up South African car buyer and two real cars. You pick the
car you honestly think suits them. Then you play Higher/Lower on what other players chose. Good guesses
drive you up the N1 from Cape Town to Musina. Every pick is saved to train the car recommender in ../src.

Inspired by the structure of Krillion (7 rounds, a distance, a daily, a shareable result). Do not copy its
name, art, wording, sea theme or tiers.

## Rules
1. **Pick** (no timer, no points): "Which car suits this buyer better?" A, B or "Can't decide" (= skip).
   The pick is saved before anything about other players is shown. It can't be changed.
2. **Guess**: the game names ONE car of the pair, fixed per pair and unrelated to the pick, and shows a line:
   "Would more or fewer than 62% choose the Suzuki Swift?" -> higher / lower.
   The line is 50 in round 1. After that it is the share revealed in the previous round (real Higher/Lower).
   Exactly equal counts as correct. The pick NEVER affects the score, so there is no reason to pick dishonestly.
   The UI must say so once, briefly.
3. **Drive**: km for the n-th correct guess in a row: 160, 200, 240, 280, 320, 350, 380 (then 380 each).
   Wrong = 0 km and the streak goes back to 0. A perfect daily is 1,930 km: exactly Musina.
4. **Daily**: 7 pairs, the same for everyone, new at midnight South African time (UTC+2). Once per player per
   day. A reload resumes it. Day 1 = 2026-12-24.
   The 7 pair ids of a day are stored on first use, so new content can't change a day that has begun. A daily with at
   least one pick resumes on reload during the next day too; after that the new day is available.
5. **Endless**: until 3 wrong guesses ("3 flat tyres"). Beyond Musina the route goes on to Cairo.
   A fair coin puts the next pair's share above or below the line, 6-25 points away where possible, so always
   guessing back towards 50% is no better than the coin. No buyer from the last 5 rounds.

## The share, and honesty about it
Below 30 votes the share is an estimate: (votes for the asked car + K * model chance) / (votes + K), K = 12, rounded to
a whole percent, clamped to 3..97. From 30 votes on it is the plain share of the votes, without the model. The next line
is the last share, clamped to 3..97. Votes = one per player per pair (first pick only), without skips, without picks under 1500 ms, without the
current player's own vote, without players flagged as spam, and only from players with at least 4 non-skip picks in
total. Below 30 (counted) votes the API says `estimated: true` and the UI MUST say that it is an
estimate from our model plus N players so far, never "X% of players chose". Never invent player counts or other fake activity.

## Files and owners (only touch your own)
| Owner | Files |
|---|---|
| content | tools/build_content.py, tools/merge_pictures.py, tools/export_picks.py, tools/backup_picks.py, content/pairs.json, content/cars.json, public/credits.json, tests/test_content.py, tests/test_export.py, tests/test_backup.py |
| server | server/*.mjs, tests/server*.test.mjs, package.json |
| ui | public/js/route.js (a copy of content/route.json: keep them the same), public/index.html, public/styles.css, public/js/main.js, public/js/api.js, public/js/views.js, public/credits.html, public/photos.html, public/privacy.html, public/js/photos.js, public/js/page.js, public/fonts/* |
| scene | public/js/scene.js, public/scene.css, public/js/scene-demo.js, public/scene-demo.html, public/places/*, public/icons/*, content/places.json, tools/pixelate.py |
| photos | public/cars/*.png, content/cars-*.json (one file per batch) |
| share | public/js/share.js, public/js/sound.js, public/manifest.webmanifest, tests/share.test.mjs |
Shared, already written: content/route.json, this file. Never edit ../src or ../data. No git commits.

## Stack
Node 24, ZERO npm dependencies (node:http, node:sqlite, node:test, node:crypto). Plain ES modules in the browser, no build
step, no CDN, no external requests of any kind (fonts and pictures are self-hosted). Python only in tools/.
Start: `node game/server/index.mjs` (PORT default 4173, DB_PATH default game/server/data/padkos.sqlite).

## content/pairs.json
{ "version": "<short hash of content>", "pairs": [ {
  "id": "p_<10 hex of buyer|car_a|car_b>", "pool": "daily" | "endless", "buyer_id": "b03",
  "ask": "A" | "B", "modelChanceA": 0.63,            // never sent to the browser
  "buyer": { "description", "budget", "seats", "area", "use", "km_month", "province", "place", "luxury": "mainstream|premium|luxury",
             "hijacking": "low|medium|high", "theft": "...", "chargers": "few|some|many" },
  "cars": { "A": Car, "B": Car } } ] }
Car = { "id": car_id, "name": "Suzuki Swift", "make", "model", "variant", "body",
  "img": the picture is /cars/<img>.png, "fuelType", "facts": [ Fact ] }
Fact = { "key", "label", "value": display string or "Not known", "number": number|null, "better": "high"|"low"|null }
Both cars have the same facts, in the same order. Keys, in order: price, fuel_month, seats, boot, airbags, clearance,
service_plan, warranty, drive, popularity, luxury, hijack; then only when relevant: range, gearbox, power, torque.
Do not show reliability or resale (we lack permission to publish those sources). The labels are plain language.

When the content is rebuilt, `build_content.py --keep <copy of the online database>` puts the pairs of the last two days in the endless
pool, so that a daily that people have begun stays the same.

## API (JSON; errors are {error: code, message} with a fitting 4xx)
The player is an anonymous random id in an HttpOnly, SameSite=Lax cookie. No names, e-mail or IPs are stored.
- POST /api/session {mode: "daily"|"endless", fresh?: bool} -> State. Resumes an unfinished session of that mode.
- POST /api/pick {sessionId, pairId, choice: "A"|"B"|"skip", ms} -> State (phase "guess")
- POST /api/guess {sessionId, pairId, guess: "higher"|"lower"} -> { reveal: Reveal, state: State }
- GET /api/stats -> { picks, players }   real counts only, up to 60 s old
- GET /api/health -> { ok: true }, or 503 when the database can't be written (checked at most every 10 s)
State = { sessionId, mode, day: number|null, date, round, totalRounds: 7|null, phase: "pick"|"guess"|"finished", km, streak,
  nextKm: number|null (what a correct guess would give now; null when finished), flats, maxFlats: 3|null, line,
  history: [Reveal], pair: PublicPair|null, ask: {key, name}|null (only in phase guess),
  myPick: "A"|"B"|"skip"|null, result: Result|null, nextDailyAt: ISO }
PublicPair = the pair without modelChanceA, ask, pool; `cars` is an ARRAY of two {key: "A"|"B", ...Car} in display order.
  The server shuffles that order per session (stable on reload) and stores which was first, to cancel out side bias.
Reveal = { round, pairId, askKey, askName, line, share, votes, estimated, guess, correct, kmGained, km, streak,
  lostStreak: number (the streak this wrong guess ended, else 0), myPick }
Result = { km, correct, rounds, bestStreak, place, nextPlace, kmToNext }
All game logic is on the server. The browser is never sent the share, model chance or other players' picks before the guess.

## What is saved per pick (table picks)
time (ISO), player_id, session_id, mode, day, round, pair_id, buyer_id, car_a, car_b, choice,
first_shown, ms, content_version, screen = "game".
Keep skips too. The guess, line and share go into their own table (guesses).

## tools/export_picks.py
Reads the sqlite file, writes a CSV with exactly the columns of ../data/picks.csv (time,picker,buyer_id,car_a,car_b,winner,screen)
with picker = "G-" + first 8 characters of a hash of player_id and screen "game". Default output game/server/data/game_picks.csv,
NEVER ../data/picks.csv. Leaves out skips, repeats of a pair by one player, picks under 1500 ms, and players who look
like they aren't trying (documented, simple rules), and caps each player's number of picks. Prints how many were left out and why.
With --train it writes ../data/game_totals.csv instead: buyer_id, car_a, car_b, a_picks, b_picks. That file is public, so it never says
who picked or when. ../src/train.py learns from it, within limits.

## Tone and look
Warm, dry South African road-trip humour, plain short English, never at a buyer's expense. "Bakkie", "padkos", "robot" are fine;
don't overdo it. Phone first (360 px wide), also good on desktop. Fully usable by keyboard and screen reader, contrast AA,
respects prefers-reduced-motion. [ART.md](ART.md) has the look: real photographs as pixel art.

## Photographs
Every car and place is a photograph from Wikimedia Commons (CC0, public domain, CC BY or CC BY-SA only), cut out and
turned into pixel art. photos.html names each photographer, licence and source, and passes CC BY-SA on. A car
without a photograph of the right generation doesn't take part: tools/build_content.py uses only the cars in content/cars.json.

Photographs can sway a pick: a red car in the sun looks better than a grey one in the rain. The training data must not pay for
that, so all cars are shown at the same width and angle, and the sides are shuffled. If the pick screen changes a lot
after launch, give `screen` a new name (now "game") so that the picks of the two can be told apart.

The pick screen must not mark which figure is better: that would nudge the picks we train on.

It shows at most five facts: price, fuel, and the three that matter most to this buyer. Which three depends on the buyer, on whether
one of the cars plugs in, and on which facts are known and differ, never on which car they favour. "All facts" opens the rest.
Players judge mostly on what they see first, so picks from the game say little about the facts behind that button.

## Browser module contracts
scene.js:  `createScene(el, {route, reducedMotion}) -> { setMode(mode), setMood(mood), setKm(km, {animate}), drive(fromKm, toKm) -> Promise, flat() -> Promise, wait() -> Promise, destroy() }`.
           Modes and moods: ART.md. Calls must be safe to interrupt. drive() takes at most 1.8 s.
share.js:  `shareText(state, url) -> string`, `share(state, url) -> Promise<"shared"|"copied"|"failed">`,
           `saveDaily(state)`, `localStats() -> {played, streakDays, bestKm, bestEndlessKm}` (localStorage, must survive it being blocked)
sound.js:  `sound = { enabled, toggle(), play("pick"|"right"|"wrong"|"drive"|"arrive") }` made with WebAudio, OFF by default, remembered.
api.js:    `startSession(mode, fresh)`, `pick(...)`, `guess(...)`, `stats()`; throws Error with .code
