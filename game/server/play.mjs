// Sessions, picks and guesses: applies the rules in game.mjs to the database. All calls are synchronous.
import { randomBytes } from 'node:crypto';
import {
  DAILY_ROUNDS, FAST_MS, FIRST_LINE, MAX_FLATS, chooseEndless, crowdShare, dailySet, dateOfDay, dayNumber, indexContent,
  ENOUGH_VOTES, isCorrect, kmForStreak, lineFrom, looksLikeSpam, nextDailyAt, place,
} from './game.mjs';

export class GameError extends Error {
  constructor(status, code, message) {
    super(message);
    Object.assign(this, { status, code });
  }
}

const MAX_MS = 3_600_000;
const VOTES_AGE = 30_000;
const STATS_AGE = 60_000;
const HEALTH_AGE = 10_000;
const newId = () => randomBytes(16).toString('hex');
const iso = (now) => new Date(now).toISOString();
const other = (key) => (key === 'A' ? 'B' : 'A');

export function createPlay({ db, content: rawContent, route, now, random }) {
  const { q, transaction } = db;
  let content = indexContent(rawContent);

  /** Keeps the answer of fn for a while, so that it can't be used to keep the database busy. */
  function cached(maxAge, fn) {
    let value;
    let until = -Infinity;
    return () => {
      if (now() >= until) {
        value = fn();
        until = now() + maxAge;
      }
      return value;
    };
  }

  // Slightly old votes: they only steer which endless pairs come up. A revealed share is always counted afresh.
  const recentVotes = cached(VOTES_AGE, () => {
    const votes = new Map();
    for (const { pair_id: id, choice, n } of q.allVotes.all()) votes.set(id, { A: 0, B: 0, ...votes.get(id), [choice]: n });
    return votes;
  });
  const recentCrowd = (pair) => {
    const { A = 0, B = 0 } = recentVotes().get(pair.id) ?? {};
    return crowdShare(pair, A, B);
  };

  const judgedBy = (playerId) => new Set(q.judgedPairs.all(playerId).map((r) => r.pair_id));
  const noContent = () => new GameError(503, 'no_content', 'There are no cars on the road yet. Try again in a minute.');

  function putRound(sessionId, round, pair, shownAt) {
    q.putRound.run(sessionId, round, pair.id, random() < 0.5 ? 'A' : 'B', shownAt);
  }

  /** Pairs that were on the table in this trip, also those that new content pushed off it after the pick. */
  const usedIn = (session, rounds) => new Set([...rounds.map((r) => r.pair_id), ...q.pickedInSession.all(session.id).map((r) => r.pair_id)]);

  function nextEndless(session, rounds, line) {
    const pair = chooseEndless({
      pairs: content.endless.length ? content.endless : content.daily,
      judged: judgedBy(session.player_id),
      inSession: usedIn(session, rounds),
      recent: rounds.map((r) => content.byId.get(r.pair_id)).filter(Boolean),
      line,
      crowd: recentCrowd,
      random,
    });
    if (!pair) throw noContent();
    return pair;
  }

  /**
   * The pairs of a day, the same for everyone. They are fixed on first use, so new content doesn't change a day
   * that has begun; only a pair that no longer exists is replaced, once and for everyone.
   */
  function dailyPairs(day) {
    const planned = dailySet(content.daily, day);
    const ids = q.getDailyPairs.all(day).map((r) => r.pair_id);
    if (!ids.length) {
      planned.forEach((pair, i) => q.putDailyPair.run(day, i, pair.id));
      return planned;
    }
    return ids.map((id, i) => {
      if (content.byId.has(id)) return content.byId.get(id);
      const pair = [...planned, ...content.daily, ...content.endless].find((p) => !ids.includes(p.id));
      if (!pair) throw noContent();
      ids[i] = pair.id;
      q.putDailyPair.run(day, i, pair.id);
      return pair;
    });
  }

  function replacementDaily(session, rounds) {
    const used = usedIn(session, rounds);
    const today = dailyPairs(session.day);
    const pair = [today[session.round - 1], ...today, ...content.daily, ...content.endless].find((p) => p && !used.has(p.id));
    if (!pair) throw noContent();
    return pair;
  }

  /**
   * Loads a session with its current round. If new content dropped the pair on the table, another pair takes
   * its place and the round starts over; a pick already made on the old pair stays saved.
   */
  function load(session) {
    let rounds = q.getRounds.all(session.id);
    const guesses = q.getGuesses.all(session.id);
    const open = session.phase === 'pick' || session.phase === 'guess';
    if (open && !content.byId.has(rounds[session.round - 1].pair_id)) {
      const earlier = rounds.slice(0, session.round - 1);
      const pair = session.mode === 'daily' ? replacementDaily(session, rounds) : nextEndless(session, earlier, currentLine(guesses));
      putRound(session.id, session.round, pair, now());
      session = save({ ...session, phase: 'pick' });
      rounds = q.getRounds.all(session.id);
    }
    const current = rounds[session.round - 1];
    return { session, rounds, current, pair: content.byId.get(current.pair_id), guesses };
  }

  function save(session) {
    q.updateSession.run(session.round, session.phase, session.km, session.streak, session.flats, session.id);
    return session;
  }

  const currentLine = (guesses) => lineFrom(guesses.at(-1)?.share ?? FIRST_LINE);

  const toReveal = (g, i, guesses) => ({
    round: g.round, pairId: g.pair_id, askKey: g.ask_key, askName: g.ask_name, line: g.line, share: g.share, votes: g.votes,
    estimated: g.votes < ENOUGH_VOTES, guess: g.guess, correct: g.correct === 1, kmGained: g.km_gained, km: g.km,
    streak: g.streak, lostStreak: g.correct ? 0 : guesses[i - 1]?.streak ?? 0, myPick: g.my_pick,
  });

  const lastReveal = (guesses) => guesses.map(toReveal).at(-1);

  /** What the browser may see. The asked car appears only after the pick; shares only in past rounds. */
  function toState({ session, current, pair, guesses }) {
    const finished = session.phase === 'finished';
    const guessing = session.phase === 'guess';
    const car = (key) => ({ key, ...pair.cars[key] });
    return {
      sessionId: session.id,
      mode: session.mode,
      day: session.day,
      date: session.date,
      round: session.round,
      totalRounds: session.mode === 'daily' ? DAILY_ROUNDS : null,
      phase: session.phase,
      km: session.km,
      streak: session.streak,
      nextKm: finished ? null : kmForStreak(session.streak + 1),
      flats: session.flats,
      maxFlats: session.mode === 'endless' ? MAX_FLATS : null,
      line: finished ? null : currentLine(guesses),
      history: guesses.map(toReveal),
      pair: finished ? null : {
        id: pair.id, buyer_id: pair.buyer_id, buyer: pair.buyer,
        cars: [car(current.first_shown), car(other(current.first_shown))],
      },
      ask: guessing ? { key: pair.ask, name: pair.cars[pair.ask].name } : null,
      myPick: guessing ? current.choice : null,
      result: finished ? {
        km: session.km,
        correct: guesses.filter((g) => g.correct).length,
        rounds: guesses.length,
        bestStreak: Math.max(0, ...guesses.map((g) => g.streak)),
        ...place(route.stops, session.km),
      } : null,
      nextDailyAt: nextDailyAt(now()),
    };
  }

  function createSession(playerId, mode) {
    const time = now();
    const day = dayNumber(time);
    const session = { id: newId(), player_id: playerId, mode, day: mode === 'daily' ? day : null };
    // Pick the pairs first: with no content this throws before anything is written.
    const pairs = mode === 'daily' ? dailyPairs(day) : [nextEndless(session, [], FIRST_LINE)];
    if (!pairs.length) throw noContent();
    q.addSession.run(session.id, playerId, mode, session.day, dateOfDay(day), iso(time));
    pairs.forEach((pair, i) => putRound(session.id, i + 1, pair, i === 0 ? time : null));
    return q.getSession.get(session.id, playerId);
  }

  function ownSession(playerId, sessionId) {
    const session = q.getSession.get(sessionId, playerId);
    if (!session) throw new GameError(404, 'no_session', "We can't find that trip.");
    return session;
  }

  function requireOpen(session, phase) {
    if (session.phase === 'abandoned') throw new GameError(409, 'session_closed', 'You started a new trip, so this one is closed.');
    if (session.phase === 'finished') throw new GameError(409, 'finished', 'This trip is already finished.');
    if (session.phase !== phase) throw new GameError(409, 'wrong_phase', phase === 'guess' ? 'Pick a car first.' : 'You already picked. Now guess.');
  }

  function requirePair(current, pairId) {
    if (current.pair_id !== pairId) throw new GameError(409, 'wrong_pair', 'That pair is no longer on the table.');
  }

  function start(playerId, mode, fresh = false) {
    return transaction(() => {
      const today = dayNumber(now());
      let session = mode === 'endless' ? q.getOpenEndless.get(playerId)
        : q.getDaily.get(playerId, today) ?? q.getStartedDaily.get(playerId, today - 1);
      const untouched = session?.round === 1 && session.phase === 'pick';
      if (session && fresh && mode === 'endless' && !untouched) {
        save({ ...session, phase: 'abandoned' });
        session = null;
      }
      return toState(load(session ?? createSession(playerId, mode)));
    });
  }

  function savePick({ session, current, pair }, choice, ms) {
    const time = now();
    // The browser's own time is only believed up to the time that really passed here.
    const elapsed = Math.max(0, time - current.shown_at);
    const safeMs = Math.round(Math.min(Math.max(0, Number.isFinite(ms) ? ms : 0), elapsed, MAX_MS));
    const first = !q.hasPicked.get(session.player_id, pair.id);
    const { changes } = q.addPick.run(iso(time), session.player_id, session.id, session.mode, session.day, session.round, pair.id, pair.buyer_id,
      pair.cars.A.id, pair.cars.B.id, choice, current.first_shown, safeMs, content.version, first ? 1 : 0);
    q.setChoice.run(choice, session.id, session.round);
    if (!changes) return; // content went away and came back: the pick saved the first time stands

    const player = q.getPlayer.get(session.player_id);
    const picks = player.picks + 1;
    const fast = player.fast_picks + (safeMs < FAST_MS ? 1 : 0);
    const choices = player.choices + (choice === 'skip' ? 0 : 1);
    q.updatePlayer.run(picks, fast, choices, looksLikeSpam(picks, fast) ? 1 : 0, player.id);
  }

  function pick(playerId, { sessionId, pairId, choice, ms }) {
    return transaction(() => {
      const game = load(ownSession(playerId, sessionId));
      if (game.session.phase === 'guess' && game.current.pair_id === pairId) {
        if (game.current.choice === choice) return toState(game); // a double click
        throw new GameError(409, 'already_picked', "Your pick is saved and can't be changed.");
      }
      requireOpen(game.session, 'pick');
      requirePair(game.current, pairId);
      savePick(game, choice, ms);
      save({ ...game.session, phase: 'guess' });
      return toState(load(ownSession(playerId, sessionId)));
    });
  }

  function guess(playerId, { sessionId, pairId, guess: answer }) {
    return transaction(() => {
      const game = load(ownSession(playerId, sessionId));
      const { session, rounds, current, pair, guesses } = game;
      const last = guesses.at(-1);
      if (last?.pair_id === pairId && !(session.phase === 'guess' && current.pair_id === pairId)) {
        if (last.guess === answer) return { reveal: lastReveal(guesses), state: toState(game) }; // a double click
        throw new GameError(409, 'already_guessed', "Your guess is in and can't be changed.");
      }
      requireOpen(session, 'guess');
      requirePair(current, pairId);

      const time = now();
      const counted = Object.fromEntries(q.votes.all(pair.id, playerId).map((r) => [r.choice, r.n]));
      const { share, votes } = crowdShare(pair, counted.A ?? 0, counted.B ?? 0);
      const line = currentLine(guesses);
      const correct = isCorrect(answer, share, line);
      const streak = correct ? session.streak + 1 : 0;
      const gained = correct ? kmForStreak(streak) : 0;
      const km = session.km + gained;
      const flats = session.flats + (correct ? 0 : 1);
      q.addGuess.run(session.id, session.round, iso(time), pair.id, pair.ask, pair.cars[pair.ask].name, line, share, votes,
        answer, correct ? 1 : 0, gained, km, streak, current.choice);

      const done = session.mode === 'daily' ? session.round === DAILY_ROUNDS : flats >= MAX_FLATS;
      if (!done) {
        const round = session.round + 1;
        if (session.mode === 'daily') q.startRound.run(time, session.id, round);
        else putRound(session.id, round, nextEndless(session, rounds, lineFrom(share)), time);
      }
      save({ ...session, km, streak, flats, round: session.round + (done ? 0 : 1), phase: done ? 'finished' : 'pick' });
      const after = load(ownSession(playerId, sessionId));
      return { reveal: lastReveal(after.guesses), state: toState(after) };
    });
  }

  return {
    start, pick, guess,
    stats: cached(STATS_AGE, () => ({ ...q.stats.get() })),
    /** Proves that picks can be saved. A failure is remembered as long as a success. */
    canWrite: cached(HEALTH_AGE, () => {
      try {
        q.checkWrite.run(now());
        return true;
      } catch (error) {
        console.error(`Health check: ${error.message}`);
        return false;
      }
    }),
    hasPlayer: (id) => Boolean(q.getPlayer.get(id)),
    addPlayer() {
      const id = newId();
      q.addPlayer.run(id, iso(now()));
      return id;
    },
    setContent(raw) { content = indexContent(raw); },
  };
}
