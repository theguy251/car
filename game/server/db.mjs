import { DatabaseSync } from 'node:sqlite';
import { FAST_MS, MIN_PICKS } from './game.mjs';

const BUSY_MS = 500; // waiting blocks the whole server, so not for long

const SCHEMA = `
CREATE TABLE IF NOT EXISTS players (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  picks INTEGER NOT NULL DEFAULT 0,
  fast_picks INTEGER NOT NULL DEFAULT 0,
  choices INTEGER NOT NULL DEFAULT 0,   -- picks that were not "can't decide"
  spam INTEGER NOT NULL DEFAULT 0
) STRICT;

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  player_id TEXT NOT NULL REFERENCES players(id),
  mode TEXT NOT NULL CHECK (mode IN ('daily', 'endless')),
  day INTEGER,                          -- daily only
  date TEXT NOT NULL,                   -- South African date the game started
  started_at TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 1,
  phase TEXT NOT NULL DEFAULT 'pick' CHECK (phase IN ('pick', 'guess', 'finished', 'abandoned')),
  km INTEGER NOT NULL DEFAULT 0,
  streak INTEGER NOT NULL DEFAULT 0,
  flats INTEGER NOT NULL DEFAULT 0
) STRICT;

-- Which pair is on the table in each round, and which car is shown first.
CREATE TABLE IF NOT EXISTS rounds (
  session_id TEXT NOT NULL REFERENCES sessions(id),
  round INTEGER NOT NULL,
  pair_id TEXT NOT NULL,
  first_shown TEXT NOT NULL CHECK (first_shown IN ('A', 'B')),
  shown_at INTEGER,                     -- ms since 1970; null until the round starts
  choice TEXT CHECK (choice IN ('A', 'B', 'skip')),
  PRIMARY KEY (session_id, round)
) STRICT, WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS picks (
  id INTEGER PRIMARY KEY,
  time TEXT NOT NULL,
  player_id TEXT NOT NULL REFERENCES players(id),
  session_id TEXT NOT NULL REFERENCES sessions(id),
  mode TEXT NOT NULL,
  day INTEGER,
  round INTEGER NOT NULL,
  pair_id TEXT NOT NULL,
  buyer_id TEXT NOT NULL,
  car_a TEXT NOT NULL,
  car_b TEXT NOT NULL,
  choice TEXT NOT NULL CHECK (choice IN ('A', 'B', 'skip')),
  first_shown TEXT NOT NULL,
  ms INTEGER NOT NULL,
  content_version TEXT NOT NULL,
  screen TEXT NOT NULL DEFAULT 'game',
  is_first INTEGER NOT NULL,            -- 1 = this player's first pick on this pair; only these are votes
  UNIQUE (session_id, round, pair_id)
) STRICT;

CREATE TABLE IF NOT EXISTS guesses (
  session_id TEXT NOT NULL REFERENCES sessions(id),
  round INTEGER NOT NULL,
  time TEXT NOT NULL,
  pair_id TEXT NOT NULL,
  ask_key TEXT NOT NULL,
  ask_name TEXT NOT NULL,
  line INTEGER NOT NULL,
  share INTEGER NOT NULL,
  votes INTEGER NOT NULL,
  guess TEXT NOT NULL CHECK (guess IN ('higher', 'lower')),
  correct INTEGER NOT NULL,
  km_gained INTEGER NOT NULL,
  km INTEGER NOT NULL,
  streak INTEGER NOT NULL,
  my_pick TEXT NOT NULL,
  PRIMARY KEY (session_id, round)
) STRICT, WITHOUT ROWID;

-- The pairs of a day, fixed the first time somebody plays it.
CREATE TABLE IF NOT EXISTS daily_pairs (
  day INTEGER NOT NULL,
  position INTEGER NOT NULL,
  pair_id TEXT NOT NULL,
  PRIMARY KEY (day, position)
) STRICT, WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS health (id INTEGER PRIMARY KEY CHECK (id = 1), checked_at INTEGER NOT NULL) STRICT;
`;

const INDEXES = `
CREATE UNIQUE INDEX IF NOT EXISTS one_daily_a_day ON sessions(player_id, day) WHERE mode = 'daily';
CREATE UNIQUE INDEX IF NOT EXISTS one_open_endless ON sessions(player_id)
  WHERE mode = 'endless' AND phase IN ('pick', 'guess');
CREATE UNIQUE INDEX IF NOT EXISTS one_first_pick ON picks(player_id, pair_id) WHERE is_first = 1;
CREATE INDEX IF NOT EXISTS votes_by_pair_ms ON picks(pair_id, choice, player_id, ms) WHERE is_first = 1;
DROP INDEX IF EXISTS votes_by_pair;
`;

/** Columns that databases from an earlier version may lack, and how to fill them in for the rows already there. */
const ADDED_COLUMNS = [
  ['players', 'choices', 'INTEGER NOT NULL DEFAULT 0',
    "UPDATE players SET choices = (SELECT COUNT(*) FROM picks WHERE player_id = players.id AND choice <> 'skip')"],
  ['picks', 'round', 'INTEGER NOT NULL DEFAULT 0',
    `UPDATE picks SET round = COALESCE(
      (SELECT MIN(round) FROM rounds r WHERE r.session_id = picks.session_id AND r.pair_id = picks.pair_id), 0)`],
];

/** Creates or upgrades the tables: all of it, or nothing. */
function migrate(raw) {
  raw.exec('BEGIN IMMEDIATE');
  try {
    raw.exec(SCHEMA);
    for (const [table, column, type, fill] of ADDED_COLUMNS) {
      if (raw.prepare(`PRAGMA table_info(${table})`).all().some((c) => c.name === column)) continue;
      raw.exec(`ALTER TABLE ${table} ADD COLUMN ${column} ${type}; ${fill};`);
    }
    raw.exec(INDEXES);
    raw.exec('COMMIT');
  } catch (error) {
    if (raw.isTransaction) raw.exec('ROLLBACK');
    throw error;
  }
}

// Which picks count as votes: see "The share" in SPEC.md. CROSS JOIN pins the order: picks first, then their player.
const VOTES = `FROM picks k CROSS JOIN players p ON p.id = k.player_id
  WHERE k.is_first = 1 AND k.choice IN ('A', 'B') AND k.ms >= ${FAST_MS} AND p.spam = 0 AND p.choices >= ${MIN_PICKS}`;

const SQL = {
  getPlayer: 'SELECT * FROM players WHERE id = ?',
  addPlayer: 'INSERT INTO players (id, created_at) VALUES (?, ?)',
  updatePlayer: 'UPDATE players SET picks = ?, fast_picks = ?, choices = ?, spam = ? WHERE id = ?',

  getSession: 'SELECT * FROM sessions WHERE id = ? AND player_id = ?',
  getDaily: "SELECT * FROM sessions WHERE player_id = ? AND day = ? AND mode = 'daily'",
  // Yesterday's daily, if it was really begun.
  getStartedDaily: `SELECT * FROM sessions s WHERE player_id = ? AND day = ? AND mode = 'daily' AND phase IN ('pick', 'guess')
    AND EXISTS (SELECT 1 FROM picks WHERE session_id = s.id)`,
  getOpenEndless: "SELECT * FROM sessions WHERE player_id = ? AND mode = 'endless' AND phase IN ('pick', 'guess')",
  addSession: 'INSERT INTO sessions (id, player_id, mode, day, date, started_at) VALUES (?, ?, ?, ?, ?, ?)',
  updateSession: 'UPDATE sessions SET round = ?, phase = ?, km = ?, streak = ?, flats = ? WHERE id = ?',

  getRounds: 'SELECT * FROM rounds WHERE session_id = ? ORDER BY round',
  putRound: 'INSERT OR REPLACE INTO rounds (session_id, round, pair_id, first_shown, shown_at) VALUES (?, ?, ?, ?, ?)',
  startRound: 'UPDATE rounds SET shown_at = ? WHERE session_id = ? AND round = ?',
  setChoice: 'UPDATE rounds SET choice = ? WHERE session_id = ? AND round = ?',

  getDailyPairs: 'SELECT pair_id FROM daily_pairs WHERE day = ? ORDER BY position',
  putDailyPair: 'INSERT OR REPLACE INTO daily_pairs (day, position, pair_id) VALUES (?, ?, ?)',

  hasPicked: 'SELECT 1 FROM picks WHERE player_id = ? AND pair_id = ? AND is_first = 1',
  judgedPairs: 'SELECT pair_id FROM picks WHERE player_id = ? AND is_first = 1',
  pickedInSession: 'SELECT pair_id FROM picks WHERE session_id = ?',
  addPick: `INSERT INTO picks (time, player_id, session_id, mode, day, round, pair_id, buyer_id, car_a, car_b, choice,
    first_shown, ms, content_version, is_first) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING`,
  votes: `SELECT k.choice, COUNT(*) AS n ${VOTES} AND k.pair_id = ? AND k.player_id <> ? GROUP BY k.choice`,
  allVotes: `SELECT k.pair_id, k.choice, COUNT(*) AS n ${VOTES} GROUP BY k.pair_id, k.choice`,

  getGuesses: 'SELECT * FROM guesses WHERE session_id = ? ORDER BY round',
  addGuess: `INSERT INTO guesses (session_id, round, time, pair_id, ask_key, ask_name, line, share, votes, guess, correct,
    km_gained, km, streak, my_pick) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,

  stats: "SELECT COUNT(*) AS picks, COUNT(DISTINCT player_id) AS players FROM picks WHERE choice <> 'skip'",
  checkWrite: 'INSERT OR REPLACE INTO health (id, checked_at) VALUES (1, ?)',
};

/** WAL needs shared memory, which some mounted filesystems lack; then a plain rollback journal is used. */
function open(path) {
  for (const mode of ['WAL', 'DELETE']) {
    let raw;
    try {
      raw = new DatabaseSync(path, { timeout: 5000 });
      const { journal_mode: journal } = raw.prepare(`PRAGMA journal_mode = ${mode}`).get();
      raw.exec(`PRAGMA synchronous = ${journal === 'wal' ? 'NORMAL' : 'FULL'}; PRAGMA foreign_keys = ON;`);
      migrate(raw);
      raw.exec(`PRAGMA busy_timeout = ${BUSY_MS}`);
      return { raw, journal };
    } catch (error) {
      raw?.close();
      if (mode === 'DELETE') throw error;
    }
  }
}

/** Another program holds the database, or the disk is slow: worth trying again. */
export const isBusy = (error) => error.code === 'ERR_SQLITE_ERROR' && [5, 6].includes(error.errcode & 0xff);

export function openDb(path) {
  const { raw, journal } = open(path);
  const q = Object.fromEntries(Object.entries(SQL).map(([name, sql]) => [name, raw.prepare(sql)]));

  /** Runs fn as one all-or-nothing change. fn must not be async. */
  function transaction(fn) {
    raw.exec('BEGIN IMMEDIATE');
    try {
      const result = fn();
      raw.exec('COMMIT');
      return result;
    } catch (error) {
      if (raw.isTransaction) raw.exec('ROLLBACK');
      throw error;
    }
  }
  return { q, transaction, journal, raw, close: () => raw.close() };
}
