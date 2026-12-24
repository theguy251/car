import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import {
  chooseEndless, crowdShare, dailySet, dateOfDay, dayNumber, isCorrect, kmForStreak, lineFrom, looksLikeSpam, nextDailyAt, place,
} from '../server/game.mjs';

const at = (iso) => Date.parse(iso);

test('a perfect daily is 1,930 km and later guesses stay at 380', () => {
  assert.equal([1, 2, 3, 4, 5, 6, 7].reduce((sum, n) => sum + kmForStreak(n), 0), 1930);
  assert.equal(kmForStreak(8), 380);
  assert.equal(kmForStreak(50), 380);
});

test('days change at midnight in South Africa', () => {
  assert.equal(dayNumber(at('2026-12-23T21:59:59.999Z')), 0);
  assert.equal(dayNumber(at('2026-12-23T22:00:00Z')), 1);
  assert.equal(dayNumber(at('2026-12-24T21:59:59Z')), 1);
  assert.equal(dayNumber(at('2026-12-24T22:00:00Z')), 2);
  assert.equal(dateOfDay(1), '2026-12-24');
  assert.equal(dateOfDay(9), '2027-01-01');
  assert.equal(nextDailyAt(at('2026-12-24T10:00:00Z')), '2026-12-24T22:00:00.000Z');
  assert.equal(nextDailyAt(at('2026-12-24T22:00:00Z')), '2026-12-25T22:00:00.000Z');
});

test('the daily takes blocks of 7 in file order and wraps around', () => {
  const pairs = Array.from({ length: 21 }, (_, i) => i);
  assert.deepEqual(dailySet(pairs, 1), [0, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(dailySet(pairs, 3), [14, 15, 16, 17, 18, 19, 20]);
  assert.deepEqual(dailySet(pairs, 4), dailySet(pairs, 1));
  assert.deepEqual(dailySet(pairs, 0), dailySet(pairs, 3));
  assert.equal(new Set(dailySet(pairs.slice(0, 10), 2)).size, 7);
  assert.deepEqual(dailySet([1, 2], 1), []);
});

test('share: an estimate below 30 votes (K = 12, 3..97), the plain votes from 30 on', () => {
  const a = { ask: 'A', modelChanceA: 0.63 };
  const b = { ask: 'B', modelChanceA: 0.63 };
  assert.deepEqual(crowdShare(a, 0, 0), { share: 63, votes: 0, estimated: true });
  assert.deepEqual(crowdShare(b, 0, 0), { share: 37, votes: 0, estimated: true });
  assert.deepEqual(crowdShare(a, 8, 3), { share: 68, votes: 11, estimated: true }); // 15.56 / 23
  assert.deepEqual(crowdShare(b, 8, 4), { share: 35, votes: 12, estimated: true }); // 8.44 / 24
  assert.equal(crowdShare({ ask: 'A', modelChanceA: 1 }, 29, 0).share, 97);
  assert.equal(crowdShare({ ask: 'A', modelChanceA: 0 }, 0, 29).share, 3);
  assert.deepEqual(crowdShare(a, 12, 18), { share: 40, votes: 30, estimated: false });
  assert.deepEqual(crowdShare(b, 30, 0), { share: 0, votes: 30, estimated: false });
  assert.deepEqual([0, 3, 40, 100].map(lineFrom), [3, 3, 40, 97]);
});

test('an exactly equal share is always correct', () => {
  assert.ok(isCorrect('higher', 50, 50) && isCorrect('lower', 50, 50));
  assert.ok(isCorrect('higher', 51, 50) && !isCorrect('lower', 51, 50));
  assert.ok(isCorrect('lower', 49, 50) && !isCorrect('higher', 49, 50));
});

test('place names the last town passed', () => {
  const stops = [{ name: 'Cape Town', km: 0 }, { name: 'Worcester', km: 110 }, { name: 'Musina', km: 1930 }];
  assert.deepEqual(place(stops, 0), { place: 'Cape Town', nextPlace: 'Worcester', kmToNext: 110 });
  assert.deepEqual(place(stops, 110), { place: 'Worcester', nextPlace: 'Musina', kmToNext: 1820 });
  assert.deepEqual(place(stops, 5000), { place: 'Musina', nextPlace: null, kmToNext: null });
});

test('spam needs at least 10 picks and mostly fast ones', () => {
  assert.equal(looksLikeSpam(9, 9), false);
  assert.equal(looksLikeSpam(10, 5), false);
  assert.equal(looksLikeSpam(10, 6), true);
});

const endlessPair = (id, buyer_id, share, votes = 0) => ({ id, buyer_id, share, votes });
const choose = (pairs, extra = {}, rolls = [0.1, 0.1, 0]) => {
  const queue = [...rolls];
  return chooseEndless({
    pairs, judged: new Set(), inSession: new Set(), recent: [], line: 50, crowd: (p) => p, random: () => queue.shift() ?? 0, ...extra,
  })?.id;
};
const [ABOVE, BELOW, WARM, FRESH] = [0.1, 0.9, 0.1, 0.9];

test('endless: a coin picks the side, 6 to 25 points from the line', () => {
  const pairs = [endlessPair('far', 'a', 90), endlessPair('up', 'b', 60), endlessPair('close', 'c', 53), endlessPair('down', 'd', 40)];
  assert.equal(choose(pairs, {}, [ABOVE]), 'up');
  assert.equal(choose(pairs, {}, [BELOW]), 'down');
  assert.equal(choose(pairs, { line: 97 }, [ABOVE]), 'far', 'nothing above: the other side');
  assert.equal(choose(pairs, { line: 62 }, [ABOVE]), 'far', 'further away, but still on the side of the coin');
  assert.equal(choose([pairs[2]]), 'close', 'anything is better than nothing');
  assert.equal(choose([]), undefined);
});

test('endless: some votes first, some fresh pairs, no buyer of the last 5 rounds, old pairs only at the end', () => {
  const pairs = [endlessPair('fresh', 'a', 60), endlessPair('warm', 'b', 60, 5), endlessPair('full', 'c', 60, 30)];
  assert.equal(choose(pairs, {}, [ABOVE, WARM]), 'warm');
  assert.equal(choose(pairs, {}, [ABOVE, FRESH]), 'fresh');
  assert.equal(choose(pairs, { judged: new Set(['warm', 'fresh']) }), 'full');
  assert.ok(choose(pairs, { judged: new Set(['warm', 'fresh', 'full']) }), 'judged pairs come back');
  const recent = ['b', 'c', 'x', 'y', 'z'].map((b) => endlessPair(`old-${b}`, b, 50));
  assert.equal(choose(pairs, { recent }, [ABOVE, WARM]), 'fresh');
  assert.equal(choose(pairs, { recent: [...recent, endlessPair('q', 'a', 50)] }, [ABOVE, WARM]), 'warm', 'six rounds ago is long enough');
});

/** Plays many trips and returns how often "guess back towards 50" is right. */
function backToFifty(pairs, trips = 300, rounds = 25) {
  let seed = 7;
  const random = () => { // mulberry32: the same games every time
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32;
  };
  const crowd = (p) => crowdShare(p, 0, 0);
  let right = 0;
  for (let trip = 0; trip < trips; trip++) {
    const judged = new Set();
    const recent = [];
    let line = 50;
    for (let i = 0; i < rounds; i++) {
      const next = chooseEndless({ pairs, judged, inSession: judged, recent, line, crowd, random });
      const { share } = crowd(next);
      const answer = line === 50 ? (random() < 0.5 ? 'higher' : 'lower') : line > 50 ? 'lower' : 'higher';
      right += isCorrect(answer, share, line);
      judged.add(next.id);
      recent.push(next);
      line = share;
    }
  }
  return right / (trips * rounds);
}

test('always guessing back towards 50 is right less than 58% of the time', (t) => {
  // Bell-shaped shares, like the real ones: most near 50, few at the ends.
  const made = Array.from({ length: 800 }, (_, i) => ({
    id: `p${i}`, buyer_id: `b${i % 23}`, ask: i % 2 ? 'A' : 'B', modelChanceA: ((i * 37) % 100 + (i * 61) % 97 + (i * 17) % 89) / 286,
  }));
  const rates = { made: backToFifty(made) };
  const real = new URL('../content/pairs.json', import.meta.url);
  if (existsSync(real)) rates.real = backToFifty(JSON.parse(readFileSync(real, 'utf8')).pairs.filter((p) => p.pool === 'endless'));
  t.diagnostic(JSON.stringify(rates));
  for (const [name, rate] of Object.entries(rates)) assert.ok(rate < 0.58 && rate > 0.42, `${name}: ${rate}`);
});
