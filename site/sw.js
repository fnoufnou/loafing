// Loafing service worker: instant start from cache, media cached, API always live.
const V='loafing-v2',SHELL=['/','/logo.svg','/quotes.json','/fonts/fonts.css','/fonts/Fredoka-500.woff2','/fonts/PlusJakartaSans-400.woff2','/manifest.webmanifest','/icon-192.png'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(V).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==V&&k!=='loafing-media').map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=='GET'||u.origin!==location.origin||u.pathname.startsWith('/api/'))return;
  if(u.pathname.startsWith('/media/s/')||u.pathname.startsWith('/media/e/')){
    e.respondWith(caches.open('loafing-media').then(async c=>{const hit=await c.match(e.request);if(hit)return hit;
      const r=await fetch(e.request);if(r.ok){c.put(e.request,r.clone());trim(c)}return r}));return}
  if(u.pathname.startsWith('/media/'))return; // loops stream with range requests
  e.respondWith(caches.open(V).then(async c=>{const hit=await c.match(e.request,{ignoreSearch:true});
    const net=fetch(e.request).then(r=>{if(r.ok)c.put(e.request,r.clone());return r}).catch(()=>hit);
    return hit||net}));
});
async function trim(c){const ks=await c.keys();for(const k of ks.slice(0,Math.max(0,ks.length-300)))await c.delete(k)}
