// The rules of Padkos as pure functions: no clock, no database, no HTTP.

export const DAILY_ROUNDS = 7;
export const MAX_FLATS = 3;
export const FIRST_LINE = 50;
export const PRIOR_VOTES = 12; // K: how many votes the model's estimate is worth
export const ENOUGH_VOTES = 30; // from here on the share is the plain votes, and endless stops favouring the pair
export const FAST_MS = 1500; // quicker picks are saved but are not votes
export const MIN_PICKS = 4; // a player's votes count once they have picked a car this often
const BUYER_GAP = 5; // endless: rounds before a buyer may come back
const STEP = { min: 6, max: 25 }; // endless: how far the next share should be from the line

const KM = [160, 200, 240, 280, 320, 350, 380];
const DAY_MS = 86_400_000;
const SA_OFFSET_MS = 2 * 3_600_000; // UTC+2, no daylight saving
const DAY_ONE = Date.UTC(2026, 11, 24) / DAY_MS;

/** Kilometres for the n-th correct guess in a row (n starts at 1). */
export const kmForStreak = (n) => KM[Math.min(n, KM.length) - 1];

export const dayNumber = (now) => Math.floor((now + SA_OFFSET_MS) / DAY_MS) - DAY_ONE + 1;
export const dateOfDay = (day) => new Date((DAY_ONE + day - 1) * DAY_MS).toISOString().slice(0, 10);
export const nextDailyAt = (now) => new Date((DAY_ONE + dayNumber(now)) * DAY_MS - SA_OFFSET_MS).toISOString();

/** The seven pairs of a day: blocks of 7 in file order, wrapping around. */
export function dailySet(dailyPairs, day) {
  const n = dailyPairs.length;
  if (n < DAILY_ROUNDS) return [];
  return Array.from({ length: DAILY_ROUNDS }, (_, i) => {
    const index = (day - 1) * DAILY_ROUNDS + i;
    return dailyPairs[((index % n) + n) % n];
  });
}

/**
 * The share of players who chose the asked car, in whole percent. With few votes it is an estimate: the model's
 * chance, moved by the votes so far (3..97). With enough votes it is what the players did, and nothing else.
 */
export function crowdShare(pair, votesA, votesB) {
  const votes = votesA + votesB;
  const [asked, chance] = pair.ask === 'A' ? [votesA, pair.modelChanceA] : [votesB, 1 - pair.modelChanceA];
  if (votes >= ENOUGH_VOTES) return { share: Math.round((100 * asked) / votes), votes, estimated: false };
  return { share: lineFrom(Math.round((100 * (asked + PRIOR_VOTES * chance)) / (votes + PRIOR_VOTES))), votes, estimated: true };
}

/** The next line is the last share, but never 0 or 100: nobody could be on the other side of that. */
export const lineFrom = (share) => Math.min(97, Math.max(3, share));

export const isCorrect = (guess, share, line) =>
  share === line || (guess === 'higher' ? share > line : share < line);

export function place(stops, km) {
  const next = stops.findIndex((s) => s.km > km);
  const here = next === -1 ? stops.at(-1) : stops[Math.max(0, next - 1)];
  return {
    place: here.name,
    nextPlace: next === -1 ? null : stops[next].name,
    kmToNext: next === -1 ? null : stops[next].km - km,
  };
}

/** Too many picks that were faster than anyone can read the card. */
export const looksLikeSpam = (picks, fastPicks) => picks >= 10 && fastPicks / picks > 0.5;

const sample = (list, random) => list[Math.floor(random() * list.length)];

/**
 * The next endless pair. A fair coin decides first whether its share lies above or below the line, so "guess back
 * towards 50" is no better than the coin. Then pairs with some votes but not yet enough are preferred (7 in 10 times).
 * When everything has been judged, old pairs come back (their picks don't count twice).
 *
 * crowd(pair) -> { share, votes }; recent = the pairs of the last rounds, newest last.
 */
export function chooseEndless({ pairs, judged, inSession, recent, line, crowd, random }) {
  const last = recent.at(-1);
  const recentBuyers = new Set(recent.slice(-BUYER_GAP).map((p) => p.buyer_id));
  const unseen = pairs.filter((p) => !judged.has(p.id) && !inSession.has(p.id));
  const notInSession = pairs.filter((p) => !inSession.has(p.id));
  const newBuyer = (p) => !recentBuyers.has(p.buyer_id);
  const otherBuyer = (p) => p.buyer_id !== last?.buyer_id;
  const pool = [
    unseen.filter(newBuyer), unseen.filter(otherBuyer), notInSession.filter(newBuyer), notInSession.filter(otherBuyer),
    pairs.filter(newBuyer), pairs.filter(otherBuyer), pairs.filter((p) => p.id !== last?.id), pairs,
  ].find((list) => list.length);
  if (!pool) return null;

  const side = random() < 0.5 ? 1 : -1;
  const rated = pool.map((pair) => {
    const { share, votes } = crowd(pair);
    return { pair, votes, step: (share - line) * side }; // step > 0: on the side the coin chose
  });
  const near = (step) => step >= STEP.min && step <= STEP.max;
  const fits = [(r) => near(r.step), (r) => r.step >= STEP.min, (r) => near(-r.step), (r) => -r.step >= STEP.min, () => true]
    .map((test) => rated.filter(test)).find((list) => list.length);

  const warm = fits.filter((r) => r.votes > 0 && r.votes < ENOUGH_VOTES);
  const fresh = fits.filter((r) => r.votes === 0);
  const order = random() < 0.7 ? [warm, fresh, fits] : [fresh, warm, fits];
  return sample(order.find((list) => list.length), random).pair;
}

/** Checks the content file, so a bad build fails on load and not in the middle of a game. */
export function indexContent({ version, pairs }) {
  if (typeof version !== 'string' || !Array.isArray(pairs)) throw new Error('content needs a version and pairs');
  const byId = new Map();
  for (const p of pairs) {
    const ok = p.id && p.buyer_id && p.buyer && p.cars?.A?.name && p.cars?.B?.name && ['A', 'B'].includes(p.ask)
      && ['daily', 'endless'].includes(p.pool) && p.modelChanceA >= 0 && p.modelChanceA <= 1;
    if (!ok) throw new Error(`content has a bad pair: ${p.id}`);
    if (byId.has(p.id)) throw new Error(`content has a repeated pair: ${p.id}`);
    byId.set(p.id, p);
  }
  return { version, byId, daily: pairs.filter((p) => p.pool === 'daily'), endless: pairs.filter((p) => p.pool === 'endless') };
}
