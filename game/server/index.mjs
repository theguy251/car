// Starts Padkos. Settings (environment): PORT, HOST, DB_PATH, PUBLIC_URL, HTTPS=1, OWNER_NAME, OWNER_EMAIL and TRUST_PROXY:
// 1 behind exactly one proxy, or the header in which the host puts the visitor's address, such as fly-client-ip.
import { mkdirSync, readFileSync, watchFile } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createApp } from './app.mjs';

const file = (path) => fileURLToPath(new URL(path, import.meta.url));
const readJson = (path) => JSON.parse(readFileSync(path, 'utf8'));
const { env } = process;

const port = Number(env.PORT || 4173);
const dbPath = resolve(env.DB_PATH || file('./data/padkos.sqlite'));
const pairsPath = file('../content/pairs.json');

function publicUrl() {
  if (!env.PUBLIC_URL) return `http://localhost:${port}`;
  const url = URL.parse(env.PUBLIC_URL);
  if (!url || !/^https?:$/.test(url.protocol) || url.username || url.search || url.hash) {
    console.error(`PUBLIC_URL must be an http(s) address, for example https://padkos.example. Got: ${env.PUBLIC_URL}`);
    process.exit(1);
  }
  return url.href.replace(/\/+$/, '');
}

let content = { version: 'none', pairs: [] };
try {
  content = readJson(pairsPath);
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
  console.warn('content/pairs.json is missing: run tools/build_content.py. The game starts as soon as it is there.');
}

const siteUrl = publicUrl();
const trustProxy = env.TRUST_PROXY === '1' || (env.TRUST_PROXY !== '0' && env.TRUST_PROXY?.toLowerCase());
const owner = { name: env.OWNER_NAME?.trim(), email: env.OWNER_EMAIL?.trim() };
if (siteUrl.startsWith('https:')) {
  if (!trustProxy) console.warn('PUBLIC_URL is https but TRUST_PROXY is not set. Behind a proxy all visitors would share one rate limit.');
  if (!owner.name || !owner.email?.includes('@')) {
    console.error('Set OWNER_NAME and OWNER_EMAIL: a public site has to say on /privacy.html who keeps the picks and how to reach them.');
    process.exit(1);
  }
}
mkdirSync(dirname(dbPath), { recursive: true });
const app = createApp({
  dbPath, content, route: readJson(file('../content/route.json')), publicUrl: siteUrl,
  https: env.HTTPS === '1', trustProxy, owner,
});

// New content goes live without a restart. A file that can't be read is ignored until it is fixed.
watchFile(pairsPath, { interval: 3000 }, (info) => {
  if (!info.size) return;
  try {
    const next = readJson(pairsPath);
    app.setContent(next);
    console.log(`Content ${next.version}: ${next.pairs.length} pairs`);
  } catch (error) {
    console.error(`Kept the old content: ${error.message}`);
  }
});

app.server.listen(port, env.HOST, () => {
  console.log(`Padkos is on ${siteUrl} (port ${port}, ${content.pairs.length} pairs, journal ${app.db.journal})`);
});
app.server.on('error', (error) => {
  console.error(error.message);
  process.exit(1);
});
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => app.close().then(() => process.exit(0)));
