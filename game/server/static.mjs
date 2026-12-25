// Serves the files in one folder: MIME types, ETag, brotli or gzip, and nothing outside the folder.
import { createHash } from 'node:crypto';
import { readFile, realpath, stat } from 'node:fs/promises';
import { extname, join, sep } from 'node:path';
import { promisify } from 'node:util';
import { brotliCompress, constants, gzip } from 'node:zlib';

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.webmanifest': 'application/manifest+json',
  '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8',
  '.xml': 'application/xml; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};
const BINARY = new Set(['.png', '.jpg', '.webp', '.ico', '.woff2']);
const brotli = promisify(brotliCompress);
const encoders = {
  br: (body) => brotli(body, { params: { [constants.BROTLI_PARAM_QUALITY]: 6 } }),
  gzip: promisify(gzip),
};
const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function pickEncoding(header = '') {
  const accepted = header.split(',').map((part) => part.trim().split(';'))
    .filter(([, weight]) => !/q=0(\.0*)?$/.test(weight?.trim() ?? '')).map(([name]) => name.trim());
  return ['br', 'gzip'].find((name) => accepted.includes(name)) ?? null;
}

export function createStatic(folder, { publicUrl, owner = {} }) {
  const cache = new Map(); // real path -> {stamp, body, etag, br, gzip}
  // What the server fills in, per page.
  const blanks = {
    'index.html': { __ORIGIN__: publicUrl },
    'privacy.html': { __OWNER__: owner.name || 'the makers of Padkos', __EMAIL__: owner.email || 'not-filled-in@localhost' },
  };

  /** The real path of a file inside the folder, or null. Also stops symlinks that lead out of it. */
  async function locate(urlPath) {
    const parts = urlPath.split(/[/\\]/);
    if (urlPath.includes('\0') || parts.some((p) => p.startsWith('.'))) return null;
    try {
      const root = await realpath(folder);
      const file = await realpath(join(root, urlPath.endsWith('/') ? `${urlPath}index.html` : urlPath));
      return file.startsWith(root + sep) ? { file, blanks: blanks[file.slice(root.length + 1)] } : null;
    } catch {
      return null;
    }
  }

  async function read({ file, blanks: fill }) {
    const info = await stat(file);
    if (!info.isFile() || !TYPES[extname(file)]) return null;
    const stamp = `${info.mtimeMs}-${info.size}`;
    if (cache.get(file)?.stamp !== stamp) {
      let body = await readFile(file);
      if (fill) body = Buffer.from(body.toString('utf8').replace(/__[A-Z]+__/g, (name) => (fill[name] === undefined ? name : escapeHtml(fill[name]))));
      cache.set(file, { stamp, body, etag: createHash('sha256').update(body).digest('base64url').slice(0, 22) });
    }
    return cache.get(file);
  }

  /** Answers the request, or returns false when there is no such file. */
  return async function serve(req, res, urlPath) {
    const found = await locate(urlPath);
    const entry = found && await read(found);
    if (!entry) return false;

    const ext = extname(found.file);
    const encoding = BINARY.has(ext) ? null : pickEncoding(req.headers['accept-encoding']);
    if (encoding) entry[encoding] ??= await encoders[encoding](entry.body);
    const body = encoding ? entry[encoding] : entry.body;
    const etag = `"${entry.etag}${encoding ? `-${encoding}` : ''}"`;

    res.setHeader('ETag', etag);
    // A car's picture and the fonts hardly ever change. The rest: always ask; unchanged files cost only a 304
    res.setHeader('Cache-Control', /^\/(cars|fonts)\//.test(urlPath) ? 'public, max-age=86400' : 'no-cache');
    if (!BINARY.has(ext)) res.setHeader('Vary', 'Accept-Encoding');
    const known = (req.headers['if-none-match'] ?? '').split(',').map((t) => t.trim().replace(/^W\//, ''));
    if (known.includes(etag) || known.includes('*')) {
      res.writeHead(304).end();
      return true;
    }
    if (encoding) res.setHeader('Content-Encoding', encoding);
    res.writeHead(200, { 'Content-Type': TYPES[ext], 'Content-Length': body.length });
    res.end(req.method === 'HEAD' ? undefined : body);
    return true;
  };
}
