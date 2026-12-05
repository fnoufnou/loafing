// Loafing API. Node 22 (type stripping), no dependencies.
// Reads the pose data the home worker syncs, keeps Aww votes in SQLite.
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { readFileSync, statSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';

const PORT = Number(process.env.LOAFING_PORT ?? 8790);
const DATA = process.env.LOAFING_DATA ?? '/srv/loafing/data';
const DB = process.env.LOAFING_DB ?? join(process.env.STATE_DIRECTORY ?? '.', 'votes.db');
const SALT = process.env.LOAFING_SALT ?? 'loafing';
const TZ = 'Europe/Amsterdam';

type Pose = {
  id: string; start: string; end: string; mins: number; name: string; group: string;
  night: number; img: string; loop: string; live: boolean;
};

// ---------- votes ----------
const db = new DatabaseSync(DB);
db.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=3000;
CREATE TABLE IF NOT EXISTS aww (pose TEXT NOT NULL, device TEXT NOT NULL, ts INTEGER NOT NULL,
  PRIMARY KEY (pose, device)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS aww_device ON aww(device);`);
const qAdd = db.prepare('INSERT OR IGNORE INTO aww (pose, device, ts) VALUES (?, ?, ?)');
const qDel = db.prepare('DELETE FROM aww WHERE pose = ? AND device = ?');
const qMine = db.prepare('SELECT pose FROM aww WHERE device = ?');
const qMineList = db.prepare('SELECT pose FROM aww WHERE device = ? ORDER BY ts DESC LIMIT 1000');
const counts = new Map<string, number>();
for (const r of db.prepare('SELECT pose, COUNT(*) AS n FROM aww GROUP BY pose').all() as { pose: string; n: number }[]) {
  counts.set(r.pose, r.n);
}

// ---------- synced files, reloaded when they change ----------
const cache = new Map<string, { mtime: number; size: number; value: unknown }>();
function load<T>(rel: string, fallback: T): T {
  const p = join(DATA, rel);
  try {
    const s = statSync(p);
    const c = cache.get(p);
    if (c && c.mtime === s.mtimeMs && c.size === s.size) return c.value as T;
    const value = JSON.parse(readFileSync(p, 'utf8'));
    cache.set(p, { mtime: s.mtimeMs, size: s.size, value });
    return value as T;
  } catch {
    return (cache.get(p)?.value as T) ?? fallback;
  }
}
let posesRef: Pose[] | null = null;
let newest: Pose[] = [];
let byId = new Map<string, Pose>();
function poses(): Pose[] {
  const all = load<Pose[]>('poses.json', []);
  if (all !== posesRef) {
    posesRef = all;
    newest = all.slice().sort((a, b) => (a.start < b.start ? 1 : -1));
    byId = new Map(newest.map((p) => [p.id, p]));
  }
  return newest;
}

// ---------- helpers ----------
const DEV = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const localDate = (d: Date) => d.toLocaleDateString('sv-SE', { timeZone: TZ });
function mineSet(device: string | null): Set<string> {
  if (!device || !DEV.test(device)) return new Set();
  return new Set((qMine.all(device) as { pose: string }[]).map((r) => r.pose));
}
// Evidence ZIPs are kept for a year; after that the pose no longer offers one.
const YEAR = 365 * 864e5;
const out = (p: Pose & { proof?: unknown; seg?: string; namer?: string }, mine: Set<string>) => {
  const { seg: _seg, namer: _namer, ...rest } = p;
  const proof = p.proof && Date.now() - Date.parse(p.start) < YEAR ? p.proof : null;
  return { ...rest, proof, n: counts.get(p.id) ?? 0, mine: mine.has(p.id) };
};
function send(res: ServerResponse, code: number, body: unknown, cache = 'no-store') {
  const s = JSON.stringify(body);
  res.writeHead(code, { 'content-type': 'application/json; charset=utf-8', 'cache-control': cache,
    'content-length': Buffer.byteLength(s) });
  res.end(s);
}

// Flood guard per client (not a vote limit): 120 vote requests per minute.
const buckets = new Map<string, { t: number; n: number }>();
function flood(ip: string): boolean {
  const k = createHash('sha256').update(SALT + ip).digest('base64url').slice(0, 16);
  const now = Date.now();
  const b = buckets.get(k);
  if (!b || now - b.t > 60_000) { buckets.set(k, { t: now, n: 1 }); return false; }
  return ++b.n > 120;
}
setInterval(() => { const now = Date.now(); for (const [k, b] of buckets) if (now - b.t > 60_000) buckets.delete(k); }, 60_000).unref();

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    let s = '';
    req.setEncoding('utf8');
    req.on('data', (c: string) => { s += c; if (s.length > 1024) { reject(new Error('too large')); req.destroy(); } });
    req.on('end', () => resolve(s));
    req.on('error', reject);
  });
}

// ---------- routes ----------
async function handle(req: IncomingMessage, res: ServerResponse) {
  const url = new URL(req.url ?? '/', 'http://x');
  const path = url.pathname;
  const device = url.searchParams.get('device');

  if (req.method === 'GET' && path === '/api/feed') {
    const all = poses();
    const before = url.searchParams.get('before');
    const limit = Math.min(50, Math.max(1, Number(url.searchParams.get('limit')) || 20));
    let i = 0;
    if (before) { const j = all.findIndex((p) => p.id === before); i = j < 0 ? all.length : j + 1; }
    const mine = mineSet(device);
    const page = all.slice(i, i + limit).map((p) => out(p, mine));
    return send(res, 200, { poses: page, more: i + limit < all.length });
  }

  if (req.method === 'GET' && path === '/api/mine') {
    // This device's Awws, most recent Aww first.
    if (!device || !DEV.test(device)) return send(res, 400, { error: 'bad device' });
    poses();
    const rows = qMineList.all(device) as { pose: string }[];
    const mine = new Set(rows.map((r) => r.pose));
    const list = rows.map((r) => byId.get(r.pose)).filter((p): p is Pose => !!p).map((p) => out(p, mine));
    return send(res, 200, { poses: list });
  }

  if (req.method === 'GET' && path === '/api/now') {
    poses();
    const now = load<Record<string, unknown>>('now.json', {});
    const last = typeof now.last === 'string' ? byId.get(now.last) : undefined;
    return send(res, 200, { ...now, lastPose: last ?? newest.find((p) => !p.live) ?? null });
  }

  let m = path.match(/^\/api\/day\/(\d{4}-\d{2}-\d{2})$/);
  if (req.method === 'GET' && m) {
    const day = load<{ date: string; m: string } | null>(`days/${m[1]}.json`, null);
    const list = poses().filter((p) => p.start.slice(0, 10) === m![1])
      .map((p) => ({ id: p.id, start: p.start, mins: p.mins, name: p.name, n: counts.get(p.id) ?? 0 }))
      .reverse();
    return send(res, 200, { date: m[1], minutes: day?.m ?? '-'.repeat(1440), poses: list });
  }

  m = path.match(/^\/api\/pose\/([0-9]{8}-[0-9]{4}b*)$/);
  if (req.method === 'GET' && m) {
    poses();
    const p = byId.get(m[1]);
    return p ? send(res, 200, out(p, mineSet(device))) : send(res, 404, { error: 'not found' });
  }

  if (req.method === 'POST' && path === '/api/aww') {
    if (flood(String(req.headers['x-real-ip'] ?? req.socket.remoteAddress ?? ''))) return send(res, 429, { error: 'slow down' });
    if (!String(req.headers['content-type'] ?? '').startsWith('application/json')) return send(res, 415, { error: 'json only' });
    let b: { pose?: unknown; device?: unknown; on?: unknown };
    try { b = JSON.parse(await readBody(req)); } catch { return send(res, 400, { error: 'bad body' }); }
    const pose = String(b.pose ?? ''), dev = String(b.device ?? '');
    poses();
    if (!DEV.test(dev) || !byId.has(pose) || typeof b.on !== 'boolean') return send(res, 400, { error: 'bad vote' });
    const r = b.on ? qAdd.run(pose, dev, Date.now()) : qDel.run(pose, dev);
    if (Number(r.changes)) counts.set(pose, Math.max(0, (counts.get(pose) ?? 0) + (b.on ? 1 : -1)));
    return send(res, 200, { pose, n: counts.get(pose) ?? 0, on: b.on });
  }

  if (path === '/api/health') return send(res, 200, { ok: true, poses: poses().length });
  return send(res, 404, { error: 'not found' });
}

const server = createServer((req, res) => {
  handle(req, res).catch((e) => { console.error(e); if (!res.headersSent) send(res, 500, { error: 'oops' }); });
});
server.keepAliveTimeout = 65_000;
server.listen(PORT, '127.0.0.1', () => console.log(`loafing api on 127.0.0.1:${PORT}, data ${DATA}, db ${DB}`));
for (const s of ['SIGTERM', 'SIGINT']) process.on(s, () => server.close(() => { db.close(); process.exit(0); }));
