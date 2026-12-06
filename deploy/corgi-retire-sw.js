// Served at corgi.fnoufnou.com/sw.js only. Replaces the old service worker on the former domain:
// it clears its caches, unregisters itself and sends open tabs to loafing.fnoufnou.com.
self.addEventListener("install",()=>self.skipWaiting());
self.addEventListener("activate",e=>{e.waitUntil((async()=>{
  for(const k of await caches.keys())await caches.delete(k);
  await self.registration.unregister();
  for(const c of await self.clients.matchAll({type:"window"})){
    const u=new URL(c.url);c.navigate("https://loafing.fnoufnou.com"+u.pathname+u.search+u.hash).catch(()=>{});
  }
})())});
