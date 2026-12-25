import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { request } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { after, test } from 'node:test';
import { brotliDecompressSync, gunzipSync } from 'node:zlib';
import { LIMITS, createApp } from '../server/app.mjs';

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const route = read('../content/route.json');
const NOON = Date.parse('2026-12-24T10:00:00Z');
const chance = (i) => Number((0.5323 + i * 0.03).toFixed(4)); // a different share for every pair

const car = (id) => ({ id, name: `Car ${id}`, facts: [{ key: 'price', label: 'Price', value: 'R1', number: 1, better: 'low' }] });
const pair = (pool, i, extra = {}) => ({
  id: `p_${pool}${i}`, pool, buyer_id: `b${i}`, ask: i % 2 ? 'B' : 'A', modelChanceA: chance(i),
  buyer: { description: `Buyer ${i}` }, cars: { A: car(`a${i}`), B: car(`b${i}`) }, ...extra,
});
const fixture = (daily = 14, endless = 12) => ({
  version: 'v1',
  pairs: [...Array.from({ length: daily }, (_, i) => pair('daily', i)), ...Array.from({ length: endless }, (_, i) => pair('endless', i))],
});

const scratch = mkdtempSync(join(tmpdir(), 'padkos-'));
after(() => rmSync(scratch, { recursive: true, force: true }));

/** A running app on a free port with its own clock, plus browsers ("players") that keep their cookie. */
async function setup(t, options = {}) {
  const clock = { now: NOON };
  const app = createApp({
    dbPath: ':memory:', content: fixture(), route, now: () => clock.now,
    limits: { player: { max: 1e9, windowMs: 1e12 }, ip: { max: 1e9, windowMs: 1e12 }, newPlayers: { max: 1e9, windowMs: 1e12 } }, ...options,
  });
  await new Promise((resolve) => app.server.listen(0, '127.0.0.1', resolve));
  t.after(() => app.close());
  const { port } = app.server.address();
  const base = `http://127.0.0.1:${port}`;

  function player() {
    const me = { cookie: null, bodies: [] };
    me.post = async (path, body, headers = {}) => {
      const res = await fetch(base + path, {
        method: 'POST', body: typeof body === 'string' ? body : JSON.stringify(body),
        headers: { 'Content-Type': 'application/json', ...(me.cookie && { Cookie: me.cookie }), ...headers },
      });
      const set = res.headers.get('set-cookie');
      if (set) me.cookie = set.split(';')[0];
      const text = await res.text();
      me.bodies.push(text);
      return { status: res.status, headers: res.headers, set, ...JSON.parse(text), body: JSON.parse(text) };
    };
    me.start = async (mode, fresh) => (await me.post('/api/session', { mode, fresh })).body;
    me.pick = (s, choice = 'A', ms = 5000) => { clock.now += ms; return me.post('/api/pick', { sessionId: s.sessionId, pairId: s.pair.id, choice, ms }); };
    me.guess = (s, guess = 'higher') => me.post('/api/guess', { sessionId: s.sessionId, pairId: s.pair.id, guess });
    return me;
  }
  /** Without votes the share is the model's own chance. */
  const rightGuess = (s) => {
    const a = chance(Number(s.pair.id.match(/\d+$/)[0]));
    return Math.round(100 * (s.ask.key === 'A' ? a : 1 - a)) >= s.line ? 'higher' : 'lower';
  };
  const count = (table) => app.db.raw.prepare(`SELECT COUNT(*) AS n FROM ${table}`).get().n;
  return { app, clock, base, port, player, rightGuess, count };
}

/** fetch() tidies paths and won't send some headers, so these tests use a raw request. */
const raw = (port, path, options = {}) => new Promise((resolve, reject) => {
  const req = request({ host: '127.0.0.1', port, path, ...options }, (res) => {
    const chunks = [];
    res.on('data', (c) => chunks.push(c)).on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks) }));
  });
  req.on('error', reject).end(options.body);
});

test('a perfect daily: 7 rounds, 1,930 km, Musina, once a day', async (t) => {
  const { player, rightGuess, count, clock, app } = await setup(t);
  const me = player();
  let s = await me.start('daily');
  assert.deepEqual([s.day, s.date, s.round, s.totalRounds, s.phase, s.line, s.maxFlats], [1, '2026-12-24', 1, 7, 'pick', 50, null]);
  assert.equal(s.nextKm, 160);
  let km = 0;
  for (let round = 1; round <= 7; round++) {
    assert.deepEqual([s.round, s.pair.id, s.ask, s.myPick], [round, `p_daily${round - 1}`, null, null]);
    s = (await me.pick(s, round === 2 ? 'skip' : 'A')).body;
    assert.deepEqual([s.phase, s.ask.name, s.myPick], ['guess', s.pair.cars.find((c) => c.key === s.ask.key).name, round === 2 ? 'skip' : 'A']);
    const { line, nextKm } = s;
    const { reveal, state } = await me.guess(s, rightGuess(s));
    km += reveal.kmGained;
    assert.deepEqual([reveal.kmGained, reveal.lostStreak], [nextKm, 0]);
    assert.deepEqual([reveal.round, reveal.line, reveal.correct, reveal.km, reveal.streak, reveal.votes, reveal.estimated], [round, line, true, km, round, 0, true]);
    assert.deepEqual(state.history.at(-1), reveal);
    if (round < 7) assert.equal(state.line, reveal.share);
    s = state;
  }
  assert.deepEqual([s.phase, s.pair, s.ask, s.nextKm], ['finished', null, null, null]);
  assert.deepEqual(s.result, { km: 1930, correct: 7, rounds: 7, bestStreak: 7, place: 'Musina', nextPlace: 'Harare', kmToNext: 580 });

  const again = await me.start('daily', true);
  assert.equal(again.sessionId, s.sessionId);
  assert.equal(again.phase, 'finished');
  assert.equal(again.history.length, 7);
  assert.deepEqual([count('picks'), count('guesses')], [7, 7]);
  const row = { ...app.db.raw.prepare('SELECT * FROM picks ORDER BY id LIMIT 1').get() };
  assert.deepEqual([row.mode, row.day, row.pair_id, row.buyer_id, row.car_a, row.car_b, row.choice, row.ms, row.content_version, row.screen, row.is_first],
    ['daily', 1, 'p_daily0', 'b0', 'a0', 'b0', 'A', 5000, 'v1', 'game', 1]);

  clock.now += 86_400_000;
  const tomorrow = await me.start('daily');
  assert.deepEqual([tomorrow.day, tomorrow.pair.id, tomorrow.phase], [2, 'p_daily7', 'pick']);
});

test('a wrong guess earns nothing and resets the streak', async (t) => {
  const { player, rightGuess } = await setup(t);
  const me = player();
  let s = await me.start('daily');
  const play = async (right) => {
    s = (await me.pick(s)).body;
    const good = rightGuess(s);
    const { reveal, state } = await me.guess(s, right ? good : good === 'higher' ? 'lower' : 'higher');
    s = state;
    assert.deepEqual(state.history.at(-1), reveal);
    return [reveal.correct, reveal.kmGained, reveal.streak, reveal.km, reveal.lostStreak, state.nextKm];
  };
  assert.deepEqual(await play(true), [true, 160, 1, 160, 0, 200]);
  assert.deepEqual(await play(true), [true, 200, 2, 360, 0, 240]);
  assert.deepEqual(await play(false), [false, 0, 0, 360, 2, 160]);
  assert.deepEqual(await play(false), [false, 0, 0, 360, 0, 160]);
  assert.deepEqual(await play(true), [true, 160, 1, 520, 0, 200]);
});

test('endless ends after 3 flats, avoids judged pairs and repeated buyers', async (t) => {
  const { player, rightGuess, count } = await setup(t);
  const me = player();
  const seen = [];
  let s = await me.start('endless');
  assert.deepEqual([s.day, s.totalRounds, s.maxFlats], [null, null, 3]);
  for (const right of [true, false, true, false, true, true, false]) {
    seen.push(s.pair.id);
    s = (await me.pick(s)).body;
    const good = rightGuess(s);
    s = (await me.guess(s, right ? good : good === 'higher' ? 'lower' : 'higher')).body.state;
  }
  assert.deepEqual([s.phase, s.flats, s.result.correct, s.result.rounds, s.result.bestStreak], ['finished', 3, 4, 7, 2]);
  const next = await me.start('endless');
  assert.notEqual(next.sessionId, s.sessionId);
  assert.equal(new Set([...seen, next.pair.id]).size, 8);
  assert.ok(seen.every((id) => id.startsWith('p_endless')), 'endless must not spoil a daily');

  // Go on far past the 12 pairs there are: old pairs come back, never the same buyer twice in a row.
  s = next;
  for (let i = 0; i < 30; i++) {
    const before = s.pair;
    s = (await me.pick(s)).body;
    s = (await me.guess(s, rightGuess(s))).body.state;
    assert.notEqual(s.pair.buyer_id, before.buyer_id);
  }
  assert.equal(count('picks'), 37);
  assert.equal(count('picks WHERE is_first = 1'), 12);
});

test('sessions resume with the right phase, order and history', async (t) => {
  const { player } = await setup(t);
  const me = player();
  for (const mode of ['daily', 'endless']) {
    let s = await me.start(mode);
    assert.deepEqual(await me.start(mode), s);
    s = (await me.pick(s, 'B')).body;
    assert.deepEqual(await me.start(mode), s);
    s = (await me.guess(s)).body.state;
    assert.deepEqual(await me.start(mode), s);
  }
  const old = await me.start('endless');
  const fresh = await me.start('endless', true);
  assert.notEqual(fresh.sessionId, old.sessionId);
  assert.equal((await me.start('endless', true)).sessionId, fresh.sessionId, 'a double click on "new trip" opens one trip');
  assert.equal((await me.pick(old)).error, 'session_closed');
});

test('double clicks never save or score twice', async (t) => {
  const { player, count, app } = await setup(t);
  const me = player();
  const [a, b] = await Promise.all([me.start('daily'), me.start('daily')]);
  assert.equal(count('sessions'), 2, 'two first requests without a cookie are two players');
  assert.notEqual(a.sessionId, b.sessionId);
  let s = await me.start('daily');

  const picks = await Promise.all([me.pick(s, 'A'), me.pick(s, 'A')]);
  assert.deepEqual(picks.map((p) => p.status), [200, 200]);
  assert.deepEqual(picks[0].body, picks[1].body);
  assert.deepEqual([(await me.pick(s, 'B')).status, (await me.pick(s, 'B')).error], [409, 'already_picked']);
  assert.equal(count('picks'), 1);

  const guesses = await Promise.all([me.guess(s, 'higher'), me.guess(s, 'higher')]);
  assert.deepEqual(guesses[0].body, guesses[1].body);
  assert.equal(guesses[0].reveal.kmGained, 160);
  assert.equal((await me.guess(s, 'lower')).error, 'already_guessed');
  assert.equal(count('guesses'), 1);
  assert.equal(app.db.raw.prepare('SELECT MAX(km) AS km FROM sessions').get().km, 160);

  s = guesses[0].state;
  for (let i = 0; i < 6; i++) {
    await me.pick(s);
    const done = await me.guess(s);
    assert.deepEqual((await me.guess(s)).body, done.body, 'also after the last round');
    s = done.state.pair ? done.state : s;
  }
  assert.equal(count('guesses'), 7);
  assert.equal((await me.pick(s)).error, 'finished');
});

test('order, ownership and input are enforced', async (t) => {
  const { player, count } = await setup(t);
  const [me, thief] = [player(), player()];
  const s = await me.start('daily');
  assert.equal((await player().pick(s)).status, 401);
  await thief.start('daily');
  assert.equal((await thief.pick(s)).status, 404);
  assert.equal((await me.guess(s)).error, 'wrong_phase');
  assert.equal((await me.pick({ ...s, pair: { id: 'p_daily3' } })).error, 'wrong_pair');
  assert.equal((await me.pick(s, 'C')).status, 400);
  assert.equal((await me.post('/api/pick', { sessionId: { a: 1 }, pairId: 'x', choice: 'A' })).status, 400);
  assert.equal((await me.post('/api/session', { mode: 'cheat' })).status, 400);
  assert.equal(count('picks'), 0);
  assert.equal((await me.pick(s)).status, 200);
  assert.equal((await me.guess({ ...s, pair: { id: 'p_daily3' } })).error, 'wrong_pair');
  assert.equal((await me.guess(s, 'sideways')).status, 400);
  const forged = player();
  forged.cookie = `padkos=${'0'.repeat(32)}`;
  await forged.post('/api/session', { mode: 'daily' });
  assert.notEqual(forged.cookie, `padkos=${'0'.repeat(32)}`, 'nobody can choose their own player id');
});

test('nothing about the crowd leaks before the guess', async (t) => {
  const { player, rightGuess } = await setup(t);
  const other = player();
  const o = await other.start('daily');
  await other.pick(o);
  for (const mode of ['daily', 'endless']) {
    const me = player();
    let s = await me.start(mode);
    for (let i = 0; i < 5; i++) {
      assert.equal(s.ask, null);
      const picked = await me.pick(s);
      for (const state of [s, picked.body]) {
        assert.equal(state.history.length, i, 'only finished rounds are in the history');
        const { history, line, ...open } = state;
        assert.equal(line, history.at(-1)?.share ?? 50);
        const text = JSON.stringify(open);
        assert.doesNotMatch(text, /modelChance|"share"|"votes"|"pool"|"estimated"|"first_shown"|player_id/);
        assert.ok(!text.includes(String(chance(Number(state.pair.id.match(/\d+$/)[0])))));
        assert.deepEqual(Object.keys(state.pair).sort(), ['buyer', 'buyer_id', 'cars', 'id']);
      }
      s = (await me.guess(picked.body, rightGuess(picked.body))).body.state;
    }
    assert.ok(me.bodies.every((b) => !/modelChance|"pool"|player_id/.test(b) && !/0\.\d{4}/.test(b)));
    assert.ok(me.bodies.every((b) => !b.includes(me.cookie.split('=')[1])), 'the player id stays in the cookie');
  }
});

test('shares count one real vote per player: not skips, repeats, fast picks, newcomers, spam or your own', async (t) => {
  const { player, app, clock } = await setup(t);
  /** A new player who answers the first rounds of the daily; the first answer is the vote we look at. */
  const vote = async (choice, { ms = 5000, rounds = 4, rest = 'A', restMs = 5000 } = {}) => {
    const p = player();
    let s = await p.start('daily');
    for (let i = 0; i < rounds; i++) {
      await p.pick(s, i ? rest : choice, i ? restMs : ms);
      s = (await p.guess(s)).body.state;
    }
    return p;
  };
  for (let i = 0; i < 9; i++) await vote('A');
  for (let i = 0; i < 2; i++) await vote('B');
  await vote('skip', { rounds: 5 });
  await vote('A', { rounds: 3 }); // only 3 picks so far
  await vote('A', { rounds: 6, rest: 'skip' }); // skips don't make a regular
  await vote('A', { ms: 1499 });

  // A clicker: one calm pick on the first pair, then a row of picks in a blink.
  const clicker = await vote('A', { rounds: 7, restMs: 100 });
  let c = await clicker.start('endless');
  for (let i = 0; i < 6; i++) {
    await clicker.pick(c, 'A', 100);
    c = (await clicker.guess(c)).body.state;
    if (!c.pair) c = await clicker.start('endless');
  }
  assert.equal(app.db.raw.prepare('SELECT COUNT(*) AS n FROM players WHERE spam = 1').get().n, 1);

  const reveal = async (p) => { const s = await p.start('daily'); await p.pick(s, 'B'); return (await p.guess(s)).reveal; };
  const share = (a, votes) => Math.round((100 * (a + 12 * chance(0))) / (votes + 12));
  let seen = await reveal(player());
  assert.deepEqual([seen.votes, seen.estimated, seen.share], [11, true, share(9, 11)]);
  const regular = await vote('B', { ms: 1500 });
  seen = await reveal(player());
  assert.deepEqual([seen.votes, seen.estimated, seen.share], [12, true, share(9, 12)]);

  // 14 pairs make 2 days, so on day 3 the same pair is back: a second pick is saved but is no second vote.
  clock.now += 2 * 86_400_000;
  assert.equal((await reveal(regular)).votes, 11, 'your own vote is left out');
  assert.equal((await reveal(player())).votes, 12);

  // With 30 votes the model drops out: 9 of 30.
  for (let i = 0; i < 18; i++) await vote('B');
  seen = await reveal(player());
  assert.deepEqual([seen.votes, seen.estimated, seen.share], [30, false, 30]);
});

test('the browser cannot claim more reading time than really passed', async (t) => {
  const { player, app, clock } = await setup(t);
  const times = [];
  for (const [ms, passed] of [[60_000, 200], [-5, 9000], ['x', 9000], [1e99, 9000], [2500.4, 9000], [undefined, 9000]]) {
    const p = player();
    const s = await p.start('daily');
    clock.now += passed;
    assert.equal((await p.post('/api/pick', { sessionId: s.sessionId, pairId: s.pair.id, choice: 'A', ms })).status, 200);
    times.push(app.db.raw.prepare('SELECT ms FROM picks ORDER BY id DESC').get().ms);
  }
  assert.deepEqual(times, [200, 0, 0, 9000, 2500, 0]);
});

test('a daily begun before midnight is finished first; then the new day is there', async (t) => {
  const { player, clock } = await setup(t);
  clock.now = Date.parse('2026-12-24T21:59:00Z');
  const [me, idle, slow] = [player(), player(), player()];
  let s = await me.start('daily');
  assert.equal(s.nextDailyAt, '2026-12-24T22:00:00.000Z');
  await idle.start('daily');
  await slow.pick(await slow.start('daily'));
  await me.pick(s);

  clock.now = Date.parse('2026-12-24T22:00:30Z');
  assert.equal((await idle.start('daily')).day, 2, 'a daily without a pick does not block the new day');
  s = await me.start('daily');
  assert.deepEqual([s.day, s.date, s.phase, s.round], [1, '2026-12-24', 'guess', 1]);
  for (let i = 0; i < 7; i++) {
    if (s.phase === 'pick') s = (await me.pick(s)).body;
    s = (await me.guess(s)).body.state;
  }
  assert.deepEqual([s.day, s.phase], [1, 'finished']);
  const fresh = await me.start('daily');
  assert.deepEqual([fresh.day, fresh.date, fresh.pair.id], [2, '2026-12-25', 'p_daily7']);
  assert.equal((await me.start('daily')).sessionId, fresh.sessionId);

  clock.now += 86_400_000;
  assert.equal((await slow.start('daily')).day, 3, 'two days later it is too old');
});

test("new content leaves a day that has begun alone, and replaces a dropped pair for everyone alike", async (t) => {
  const { app, player, clock } = await setup(t);
  const ids = () => app.db.raw.prepare('SELECT pair_id FROM daily_pairs WHERE day = 1 ORDER BY position').all().map((r) => r.pair_id);
  await player().start('daily');
  const before = ids();
  const { pairs } = fixture();
  app.setContent({ version: 'v2', pairs: pairs.toReversed() });
  assert.equal((await player().start('daily')).pair.id, 'p_daily0');
  assert.deepEqual(ids(), before);

  app.setContent({ version: 'v3', pairs: pairs.filter((p) => p.id !== 'p_daily0') });
  const [a, b] = [await player().start('daily'), await player().start('daily')];
  assert.equal(a.pair.id, b.pair.id);
  assert.deepEqual(ids(), [a.pair.id, ...before.slice(1)]);
  assert.equal(new Set(ids()).size, 7);
  clock.now += 86_400_000;
  assert.equal((await player().start('daily')).day, 2);
});

test('a pair that is dropped after the pick and then comes back does no harm', async (t) => {
  const { app, player, count } = await setup(t, { content: fixture(7, 2) });
  const { pairs } = fixture(7, 2);
  const without = (id) => app.setContent({ version: `no ${id}`, pairs: pairs.filter((p) => p.id !== id) });
  const me = player();
  const s = await me.start('endless');
  await me.pick(s, 'A');
  without(s.pair.id);
  const swapped = await me.start('endless');
  assert.notEqual(swapped.pair.id, s.pair.id);
  await me.pick(swapped, 'A');
  without(swapped.pair.id);
  const back = await me.start('endless');
  assert.deepEqual([back.pair.id, back.phase], [s.pair.id, 'pick']);
  assert.equal((await me.pick(back, 'B')).status, 200);
  assert.equal((await me.guess(back)).status, 200);
  const saved = app.db.raw.prepare('SELECT choice FROM picks WHERE pair_id = ?').all(s.pair.id).map((r) => r.choice);
  assert.deepEqual([saved, count('picks')], [['A'], 2], 'the first pick stands');
});

test('new content that drops the pair on the table replaces it and keeps the picks', async (t) => {
  const { app, player, count } = await setup(t);
  const me = player();
  const states = {};
  for (const mode of ['daily', 'endless']) {
    let s = await me.start(mode);
    await me.pick(s);
    s = (await me.guess(s)).body.state;
    states[mode] = (await me.pick(s)).body; // left in the guess phase
  }
  const gone = new Set(Object.values(states).flatMap((s) => [s.pair.id, s.history[0].pairId]));
  const { pairs } = fixture();
  app.setContent({ version: 'v2', pairs: pairs.filter((p) => !gone.has(p.id)) });
  for (const mode of ['daily', 'endless']) {
    assert.equal((await me.guess(states[mode])).status, 409);
    let s = await me.start(mode);
    assert.deepEqual([s.phase, s.round, s.history.length], ['pick', 2, 1]);
    assert.ok(!gone.has(s.pair.id));
    assert.deepEqual(await me.start(mode), s);
    while (s.phase !== 'finished' && s.round < 7) { await me.pick(s); s = (await me.guess(s)).body.state; }
  }
  assert.ok(count('picks') >= 4);
  assert.throws(() => app.setContent({ version: 'v3', pairs: [{ id: 'broken' }] }));
  assert.equal((await me.post('/api/session', { mode: 'daily' })).status, 200);
  app.setContent({ version: 'v4', pairs: [] });
  assert.deepEqual([(await player().post('/api/session', { mode: 'daily' })).status], [503]);
});

test('games survive a restart, on a real file', async (t) => {
  const dbPath = join(scratch, 'restart.sqlite');
  const first = await setup(t, { dbPath });
  const me = first.player();
  const s = (await me.pick(await me.start('daily'))).body;
  await first.app.close();
  const second = await setup(t, { dbPath });
  const same = second.player();
  same.cookie = me.cookie;
  assert.deepEqual(await same.start('daily'), s);
});

test('an older database is upgraded with its picks intact', async (t) => {
  const dbPath = join(scratch, 'old.sqlite');
  const first = await setup(t, { dbPath });
  const me = first.player();
  let s = await me.start('daily');
  for (const choice of ['A', 'skip', 'B']) { await me.pick(s, choice); s = (await me.guess(s)).body.state; }
  await first.app.close();

  // Back to how it was: without these columns and tables.
  const old = new DatabaseSync(dbPath);
  old.exec(`DROP TABLE daily_pairs; DROP TABLE health; DROP INDEX votes_by_pair_ms; ALTER TABLE players DROP COLUMN choices;
    CREATE INDEX votes_by_pair ON picks(pair_id, choice, player_id) WHERE is_first = 1;
    CREATE TABLE p2 AS SELECT * FROM picks; ALTER TABLE p2 DROP COLUMN round; DROP TABLE picks; ALTER TABLE p2 RENAME TO picks;`);
  old.close();

  const { app, player } = await setup(t, { dbPath });
  assert.deepEqual(app.db.raw.prepare('SELECT round, choice FROM picks ORDER BY time').all().map((r) => [r.round, r.choice]), [[1, 'A'], [2, 'skip'], [3, 'B']]);
  assert.equal(app.db.raw.prepare('SELECT choices FROM players').get().choices, 2);
  const same = player();
  same.cookie = me.cookie;
  assert.deepEqual(await same.start('daily'), s);
  assert.equal((await same.pick(s)).status, 200);
});

test('a locked database gives a friendly 503 quickly, and health notices', async (t) => {
  const dbPath = join(scratch, 'locked.sqlite');
  const { base, player, clock } = await setup(t, { dbPath });
  const health = async () => (await fetch(`${base}/api/health`)).status;
  const me = player();
  const s = await me.start('daily');
  assert.equal(await health(), 200);
  const other = new DatabaseSync(dbPath);
  other.exec('BEGIN IMMEDIATE');
  const begin = performance.now();
  const res = await me.pick(s);
  assert.deepEqual([res.status, res.error, res.headers.get('retry-after')], [503, 'busy', '1']);
  assert.ok(performance.now() - begin < 2000);
  assert.equal(await health(), 200, 'checked less than 10 s ago');
  t.mock.method(console, 'error', () => {});
  clock.now += 10_000;
  assert.equal(await health(), 503);
  other.exec('ROLLBACK');
  other.close();
  assert.equal((await me.pick(s)).status, 200, 'the same tap works afterwards');
  clock.now += 10_000;
  assert.equal(await health(), 200);
});

test('stats and health tell only real numbers', async (t) => {
  const { player, base, clock } = await setup(t);
  const get = async (path) => (await fetch(base + path)).json();
  assert.deepEqual(await get('/api/health'), { ok: true });
  assert.deepEqual(await get('/api/stats'), { picks: 0, players: 0 });
  const [a, b] = [player(), player()];
  await a.pick(await a.start('daily'));
  await a.pick(await a.start('endless'));
  await b.pick(await b.start('daily'), 'skip');
  assert.deepEqual(await get('/api/stats'), { picks: 0, players: 0 }, 'kept for a minute');
  clock.now += 60_000;
  assert.deepEqual(await get('/api/stats'), { picks: 2, players: 1 });
});

test('cookies, origin, content type, size and method are checked', async (t) => {
  const { player, base, port } = await setup(t, { https: true, publicUrl: 'https://padkos.example' });
  const me = player();
  const { set, headers } = await me.post('/api/session', { mode: 'daily' });
  for (const part of ['HttpOnly', 'SameSite=Lax', 'Secure', 'Path=/']) assert.ok(set.includes(part));
  assert.match(headers.get('content-security-policy'), /script-src 'self';/);
  assert.equal(headers.get('x-content-type-options'), 'nosniff');
  assert.ok(headers.get('strict-transport-security'));

  const send = (extra, body = '{"mode":"daily"}') => raw(port, '/api/session', { method: 'POST', body, headers: { 'Content-Type': 'application/json', ...extra } });
  assert.equal((await send({ Origin: 'https://evil.example' })).status, 403);
  assert.equal((await send({ Origin: 'null' })).status, 403);
  assert.equal((await send({ 'Sec-Fetch-Site': 'cross-site' })).status, 403);
  assert.equal((await send({ Origin: 'https://padkos.example' })).status, 200);
  assert.equal((await send({ Origin: base })).status, 200);
  assert.equal((await send({ 'Content-Type': 'text/plain' })).status, 415);
  assert.equal((await send({}, '{nope')).status, 400);
  assert.equal((await send({}, '[]')).status, 400);
  assert.equal((await send({}, `{"mode":"${'x'.repeat(5000)}"}`)).status, 413);
  assert.equal((await send({ 'Transfer-Encoding': 'chunked' }, 'x'.repeat(5000))).status, 413);
  assert.equal((await fetch(`${base}/api/pick`)).status, 405);
  assert.equal((await fetch(`${base}/api/nope`)).status, 404);
  assert.equal((await fetch(base, { method: 'DELETE' })).status, 405);
});

test('rate limits per player, per address, and for new players', async (t) => {
  const small = (max) => ({ max, windowMs: 60_000 });
  const big = small(1e9);
  const status = async (p) => (await p.post('/api/session', { mode: 'daily' })).status;

  const a = await setup(t, { limits: { player: small(2), ip: big, newPlayers: big } });
  const me = a.player();
  assert.deepEqual([await status(me), await status(me), await status(me), await status(me)], [200, 200, 200, 429]);
  assert.equal(await status(a.player()), 200);
  const blocked = await me.post('/api/session', { mode: 'daily' });
  const wait = Number(blocked.headers.get('retry-after'));
  assert.ok(wait > 0 && wait <= 60);
  a.clock.now += 60_000;
  assert.equal(await status(me), 200);

  const b = await setup(t, { limits: { player: big, ip: big, newPlayers: small(1) } });
  assert.deepEqual([await status(b.player()), await status(b.player())], [200, 429]);

  const viaProxy = (port, forwarded) => raw(port, '/api/health', { headers: { 'X-Forwarded-For': forwarded } }).then((r) => r.status);
  // The normal limits: 600 phones behind one address can all start, play goes on, and a short wait is enough for more.
  const normal = await setup(t, { limits: LIMITS });
  const first = normal.player();
  assert.equal(await status(first), 200);
  for (let i = 1; i < 600; i++) assert.equal(await status(normal.player()), 200);
  const refused = await normal.player().post('/api/session', { mode: 'daily' });
  assert.deepEqual([refused.status, refused.headers.get('retry-after')], [429, '1']);
  assert.equal(await status(first), 200);
  normal.clock.now += 1000;
  assert.equal(await status(normal.player()), 200);

  const direct = await setup(t, { limits: { player: big, ip: small(1), newPlayers: big } });
  assert.deepEqual([await viaProxy(direct.port, '1.1.1.1'), await viaProxy(direct.port, '2.2.2.2')], [200, 429]);
  const proxied = await setup(t, { trustProxy: true, limits: { player: big, ip: small(1), newPlayers: big } });
  assert.deepEqual([
    await viaProxy(proxied.port, '1.1.1.1'), await viaProxy(proxied.port, '2.2.2.2'), await viaProxy(proxied.port, '9.9.9.9, 1.1.1.1'),
    await viaProxy(proxied.port, '2001:db8:1:2::1'), await viaProxy(proxied.port, '2001:db8:1:2:3:4:5:6'), await viaProxy(proxied.port, '2001:db8:1:3::1'),
  ], [200, 200, 429, 200, 429, 200]);

  // Fly.io: its own address is last in X-Forwarded-For, and the visitor's is in a header of its own.
  const onFly = await setup(t, { trustProxy: 'fly-client-ip', limits: { player: big, ip: small(1), newPlayers: big } });
  const viaFly = (ip) => raw(onFly.port, '/api/health', { headers: { 'Fly-Client-IP': ip, 'X-Forwarded-For': `${ip}, 66.241.0.1` } }).then((r) => r.status);
  assert.deepEqual([await viaFly('1.1.1.1'), await viaFly('2.2.2.2'), await viaFly('1.1.1.1')], [200, 200, 429]);
});

test('the privacy page names who is responsible, as text', async (t) => {
  const { port } = await setup(t, { owner: { name: 'Thandi <b>&', email: 'hi@padkos.example' } });
  const page = (await raw(port, '/privacy.html')).body.toString();
  assert.match(page, /Thandi &#60;b&#62;&#38; is responsible/);
  assert.match(page, /href="mailto:hi@padkos\.example">hi@padkos\.example</);
  assert.doesNotMatch(page, /__[A-Z]+__/);
  assert.doesNotMatch((await raw((await setup(t)).port, '/privacy.html')).body.toString(), /__[A-Z]+__/);
});

test('static files: types, compression, ETag, and nothing outside public/', async (t) => {
  const publicDir = join(scratch, 'public');
  mkdirSync(join(publicDir, 'js'), { recursive: true });
  const files = {
    'index.html': '<!doctype html><link href="__ORIGIN__/"><img src="__ORIGIN__/og.png">', 'js/a.js': 'let a = 1; '.repeat(50),
    'app.webmanifest': '{}', 'x.svg': '<svg/>', 'x.png': 'png', '.secret.json': '{}', 'other.html': '__ORIGIN__', 'notes.py': 'x',
  };
  for (const [name, body] of Object.entries(files)) writeFileSync(join(publicDir, name), body);
  writeFileSync(join(scratch, 'outside.json'), '{"modelChanceA":1}');
  symlinkSync(join(scratch, 'outside.json'), join(publicDir, 'link.json'));
  const { port, player } = await setup(t, { publicDir, publicUrl: 'https://padkos.example/a&"b' });
  const get = (path, headers) => raw(port, path, { headers });

  const html = await get('/', { Host: 'evil.example' });
  const origin = 'https://padkos.example/a&#38;&#34;b';
  assert.equal(html.body.toString(), `<!doctype html><link href="${origin}/"><img src="${origin}/og.png">`);
  assert.equal(html.headers['content-type'], 'text/html; charset=utf-8');
  assert.equal((await get('/other.html')).body.toString(), '__ORIGIN__');
  assert.equal((await get('/', { 'If-None-Match': html.headers.etag })).status, 304);
  const elsewhere = await setup(t, { publicDir, publicUrl: 'https://other.example' });
  assert.notEqual((await raw(elsewhere.port, '/')).headers.etag, html.headers.etag);

  const types = { '/js/a.js': /^text\/javascript/, '/app.webmanifest': /^application\/manifest\+json$/, '/x.svg': /^image\/svg\+xml$/, '/x.png': /^image\/png$/ };
  for (const [path, type] of Object.entries(types)) assert.match((await get(path)).headers['content-type'], type);

  mkdirSync(join(publicDir, 'cars'));
  writeFileSync(join(publicDir, 'cars', 'suzuki-swift.png'), 'png');
  assert.equal((await get('/cars/suzuki-swift.png')).headers['cache-control'], 'public, max-age=86400');
  for (const path of ['/', '/js/a.js', '/x.png']) assert.equal((await get(path)).headers['cache-control'], 'no-cache');

  const br = await get('/js/a.js', { 'Accept-Encoding': 'gzip, deflate, br' });
  const gz = await get('/js/a.js', { 'Accept-Encoding': 'gzip, br;q=0' });
  assert.deepEqual([br.headers['content-encoding'], brotliDecompressSync(br.body).toString()], ['br', files['js/a.js']]);
  assert.deepEqual([gz.headers['content-encoding'], gunzipSync(gz.body).toString()], ['gzip', files['js/a.js']]);
  assert.notEqual(br.headers.etag, gz.headers.etag);
  const head = await raw(port, '/js/a.js', { method: 'HEAD' });
  assert.deepEqual([head.status, head.body.length, head.headers['content-length']], [200, 0, String(files['js/a.js'].length)]);

  for (const path of [
    '/../outside.json', '/%2e%2e/outside.json', '/js/..%2f..%2foutside.json', '/..%5coutside.json', '/js/../../outside.json', '//outside.json',
    '/link.json', '/.secret.json', '/notes.py', '/js', '/js/', '/%00', '/nope.js', '/index.html/',
  ]) {
    const res = await get(path);
    assert.equal(res.status, 404, path);
    assert.doesNotMatch(res.body.toString(), /modelChance|at .*\.mjs/);
  }
  assert.equal((await get('/%')).status, 400);
  assert.equal((await player().post('/api/session', { mode: 'daily' })).status, 200);
});

const realPairs = new URL('../content/pairs.json', import.meta.url);
test('the real content plays a full daily and an endless trip', { skip: !existsSync(realPairs) && 'content/pairs.json is not built yet' }, async (t) => {
  const { player } = await setup(t, { content: read('../content/pairs.json') });
  const me = player();
  for (const mode of ['daily', 'endless']) {
    let s = await me.start(mode);
    for (let i = 0; i < 60 && s.phase !== 'finished'; i++) {
      assert.deepEqual(s.pair.cars[0].facts.map((f) => f.key), s.pair.cars[1].facts.map((f) => f.key));
      await me.pick(s, i % 2 ? 'A' : 'B');
      s = (await me.guess(s, i % 3 ? 'higher' : 'lower')).body.state;
      assert.ok(s.history.at(-1).share >= 3 && s.history.at(-1).share <= 97);
    }
    if (mode === 'daily') assert.equal(s.result.rounds, 7);
  }
  assert.ok(me.bodies.every((b) => !/modelChance|"pool"|"ask":"/.test(b)));
});
