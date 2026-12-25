// HTTP: routes, cookies, limits and security headers. The game itself is in play.mjs.
import { createServer } from 'node:http';
import { isIPv6 } from 'node:net';
import { fileURLToPath } from 'node:url';
import { isBusy, openDb } from './db.mjs';
import { GameError, createPlay } from './play.mjs';
import { createStatic } from './static.mjs';

const PUBLIC_DIR = fileURLToPath(new URL('../public', import.meta.url));
const COOKIE = 'padkos';
const COOKIE_AGE = 400 * 86_400; // the longest browsers allow
const MAX_BODY = 4096;
export const LIMITS = { // max at once; it fills up again evenly over the window
  player: { max: 120, windowMs: 60_000 },
  ip: { max: 6000, windowMs: 60_000 }, // mobile networks put hundreds of phones behind one address
  newPlayers: { max: 600, windowMs: 600_000 }, // per IP
};

const CSP = [
  "default-src 'self'", "script-src 'self'", "style-src 'self'", "style-src-attr 'unsafe-inline'", "img-src 'self' data: blob:",
  "object-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
].join('; ');

/** A bucket per key that refills steadily, so nobody has to wait for a whole window. Kept in memory only. */
function createLimiter({ max, windowMs }, now) {
  const perMs = max / windowMs;
  const buckets = new Map();
  let cleanAt = now() + windowMs;
  return (key) => {
    const time = now();
    if (time >= cleanAt) {
      for (const [k, b] of buckets) if (time - b.time >= windowMs) buckets.delete(k); // full again
      cleanAt = time + windowMs;
    }
    const bucket = buckets.get(key) ?? { left: max, time };
    const left = Math.min(max, bucket.left + Math.max(0, time - bucket.time) * perMs);
    buckets.set(key, { left: left >= 1 ? left - 1 : left, time });
    if (left < 1) {
      throw Object.assign(new GameError(429, 'rate_limited', 'Slow down a little and try again in a moment.'), {
        retryAfter: Math.min(60, Math.ceil((1 - left) / perMs / 1000)),
      });
    }
  };
}

/** One home or phone owns a whole IPv6 /64, so that is what counts as one address. */
function addressKey(ip) {
  if (!isIPv6(ip)) return ip;
  if (ip.startsWith('::ffff:') && ip.includes('.')) return ip.slice(7);
  const [head, tail] = ip.split('%')[0].split('::');
  const start = head ? head.split(':') : [];
  const end = tail ? tail.split(':') : [];
  const full = tail === undefined ? start : [...start, ...Array(Math.max(0, 8 - start.length - end.length)).fill('0'), ...end];
  return full.slice(0, 4).map((part) => parseInt(part, 16).toString(16)).join(':');
}

function clientAddress(req, trustProxy) {
  // Some hosts put the visitor's address in a header of their own. Otherwise the proxy adds the address it saw at
  // the end of X-Forwarded-For; anything before that can be made up by the visitor.
  const header = trustProxy === true ? 'x-forwarded-for' : trustProxy;
  const forwarded = header && req.headers[header]?.split(',').at(-1).trim();
  return addressKey(forwarded || req.socket.remoteAddress || 'unknown');
}

function readCookie(req) {
  for (const part of (req.headers.cookie ?? '').split(';')) {
    const [name, value] = part.trim().split('=');
    if (name === COOKIE && /^[0-9a-f]{32}$/.test(value ?? '')) return value;
  }
  return null;
}

async function readJson(req) {
  if (!/^application\/json\s*(;|$)/i.test(req.headers['content-type'] ?? '')) {
    throw new GameError(415, 'not_json', 'Send JSON.');
  }
  const tooLarge = () => new GameError(413, 'too_large', 'That request is too large.');
  if (Number(req.headers['content-length']) > MAX_BODY) throw tooLarge();
  const chunks = [];
  let size = 0;
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    size += chunk.length;
    if (size > MAX_BODY) throw tooLarge();
    chunks.push(chunk);
  }
  let body;
  try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { /* handled below */ }
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new GameError(400, 'bad_json', "We couldn't read that request.");
  return body;
}

function check(ok, what) {
  if (!ok) throw new GameError(400, 'bad_request', `Something is wrong with "${what}".`);
}
const isId = (value) => typeof value === 'string' && value.length > 0 && value.length <= 64;

/**
 * Builds the server without starting it. `now` and `random` can be replaced in tests.
 * publicUrl: the site's own address, without a slash at the end.
 * trustProxy: true if there is exactly one proxy in front, or the name of the header (in lower case) in which the host
 * puts the visitor's address. Only for a host that always sets that header itself, or visitors could make one up.
 * owner: {name, email} of who is responsible for the players' data, for privacy.html.
 */
export function createApp({
  dbPath, content, route, now = Date.now, random = Math.random, publicDir = PUBLIC_DIR, publicUrl = 'http://localhost:4173',
  owner, https = false, trustProxy = false, limits = {},
}) {
  const db = openDb(dbPath);
  const play = createPlay({ db, content, route, now, random });
  const serveStatic = createStatic(publicDir, { publicUrl, owner });
  const siteOrigin = new URL(publicUrl).origin;
  const limit = Object.fromEntries(Object.entries({ ...LIMITS, ...limits }).map(([name, l]) => [name, createLimiter(l, now)]));

  function sendJson(res, status, body) {
    const text = JSON.stringify(body);
    res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'Content-Length': Buffer.byteLength(text) });
    res.end(res.req.method === 'HEAD' ? undefined : text);
  }

  /** Other sites may not play on a visitor's behalf. Tools without an Origin header carry nobody's cookie. */
  function checkOrigin(req) {
    const { origin, host } = req.headers;
    const same = origin === undefined
      ? ['same-origin', 'none', undefined].includes(req.headers['sec-fetch-site'])
      : origin === siteOrigin || origin === `http://${host}` || origin === `https://${host}`;
    if (!same) throw new GameError(403, 'bad_origin', 'That request came from another site.');
  }

  function knownPlayer(req) {
    const id = readCookie(req);
    if (!id || !play.hasPlayer(id)) return null;
    limit.player(id);
    return id;
  }

  function requirePlayer(req) {
    const id = knownPlayer(req);
    if (!id) throw new GameError(401, 'no_player', 'Start a trip first.');
    return id;
  }

  const api = {
    'GET /api/health': () => {
      if (!play.canWrite()) throw new GameError(503, 'unhealthy', "The game can't save picks right now.");
      return { ok: true };
    },
    'GET /api/stats': () => play.stats(),

    'POST /api/session': (req, res, { mode, fresh }, ip) => {
      check(mode === 'daily' || mode === 'endless', 'mode');
      check(fresh === undefined || typeof fresh === 'boolean', 'fresh');
      let player = knownPlayer(req);
      if (!player) {
        limit.newPlayers(ip);
        player = play.addPlayer();
      }
      res.setHeader('Set-Cookie', `${COOKIE}=${player}; Path=/; Max-Age=${COOKIE_AGE}; HttpOnly; SameSite=Lax${https ? '; Secure' : ''}`);
      return play.start(player, mode, fresh);
    },

    'POST /api/pick': (req, res, body) => {
      const player = requirePlayer(req);
      check(isId(body.sessionId), 'sessionId');
      check(isId(body.pairId), 'pairId');
      check(['A', 'B', 'skip'].includes(body.choice), 'choice');
      return play.pick(player, body);
    },

    'POST /api/guess': (req, res, body) => {
      const player = requirePlayer(req);
      check(isId(body.sessionId), 'sessionId');
      check(isId(body.pairId), 'pairId');
      check(['higher', 'lower'].includes(body.guess), 'guess');
      return play.guess(player, body);
    },
  };
  const apiPaths = new Set(Object.keys(api).map((key) => key.split(' ')[1]));

  async function dispatch(req, res) {
    let path;
    try {
      path = decodeURIComponent(req.url.split('?')[0]);
    } catch {
      throw new GameError(400, 'bad_request', "We can't read that address.");
    }
    const method = req.method === 'HEAD' ? 'GET' : req.method;

    if (path === '/api' || path.startsWith('/api/')) {
      const ip = clientAddress(req, trustProxy);
      limit.ip(ip);
      if (!apiPaths.has(path)) throw new GameError(404, 'not_found', 'There is nothing here.');
      const handler = api[`${method} ${path}`];
      if (!handler) throw new GameError(405, 'wrong_method', 'That is not how this address works.');
      if (method !== 'POST') return sendJson(res, 200, handler(req, res));
      checkOrigin(req);
      return sendJson(res, 200, handler(req, res, await readJson(req), ip));
    }
    if (method !== 'GET') throw new GameError(405, 'wrong_method', 'That is not how this address works.');
    if (!await serveStatic(req, res, path)) throw new GameError(404, 'not_found', 'There is nothing here.');
  }

  async function handle(req, res) {
    res.setHeader('Content-Security-Policy', CSP);
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
    res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=()');
    if (https) res.setHeader('Strict-Transport-Security', 'max-age=31536000');
    try {
      await dispatch(req, res);
    } catch (cause) {
      const error = isBusy(cause)
        ? Object.assign(new GameError(503, 'busy', 'The road is busy. Your trip is safe, so try again in a moment.'), { retryAfter: 1 })
        : cause;
      if (req.socket.destroyed) return; // the visitor left halfway
      const known = error instanceof GameError;
      if (!known) console.error(error);
      if (res.headersSent) return res.destroy();
      if (error.retryAfter) res.setHeader('Retry-After', error.retryAfter);
      if (!req.complete) res.setHeader('Connection', 'close'); // don't read the rest of a refused body
      sendJson(res, known ? error.status : 500, known
        ? { error: error.code, message: error.message }
        : { error: 'server_error', message: 'Something broke on our side. Try again.' });
    }
  }

  const server = createServer({ requestTimeout: 15_000, headersTimeout: 10_000 }, handle);
  let closing;
  return {
    server, db,
    setContent: play.setContent,
    /** Lets running requests finish, then closes the database. */
    close: () => closing ??= new Promise((resolve) => {
      server.close(() => { db.close(); resolve(); });
      server.closeIdleConnections();
      setTimeout(() => server.closeAllConnections(), 5000).unref();
    }),
  };
}
