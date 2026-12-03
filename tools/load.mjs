// Load test against the API directly: N parallel clients, mixed reads and Aww toggles.
// Usage: node load.mjs http://127.0.0.1:8790 500 20
const [base, n = '500', secs = '20'] = process.argv.slice(2);
const feed = await (await fetch(base + '/api/feed?limit=50')).json();
const ids = feed.poses.map((p) => p.id);
const end = Date.now() + Number(secs) * 1000;
const lat = []; let ok = 0, bad = 0;
async function client() {
  const dev = crypto.randomUUID();
  while (Date.now() < end) {
    const t = performance.now(), r = Math.random();
    let res;
    if (r < 0.5) res = await fetch(`${base}/api/feed?limit=20&device=${dev}`);
    else if (r < 0.6) res = await fetch(`${base}/api/best?range=week&device=${dev}`);
    else if (r < 0.7) res = await fetch(`${base}/api/now`);
    else res = await fetch(base + '/api/aww', { method: 'POST', headers: { 'content-type': 'application/json', 'x-real-ip': dev },
      body: JSON.stringify({ pose: ids[Math.floor(Math.random() * ids.length)], device: dev, on: Math.random() < 0.7 }) });
    await res.arrayBuffer(); lat.push(performance.now() - t); res.ok ? ok++ : bad++;
  }
}
const t0 = Date.now();
await Promise.all(Array.from({ length: Number(n) }, client));
lat.sort((a, b) => a - b);
const q = (p) => lat[Math.floor(lat.length * p)].toFixed(1);
console.log(JSON.stringify({ clients: Number(n), requests: lat.length, rps: Math.round(lat.length / ((Date.now() - t0) / 1000)), ok, bad, p50: q(0.5), p95: q(0.95), p99: q(0.99) }));
