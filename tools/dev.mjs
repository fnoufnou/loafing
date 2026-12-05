// Local preview: static site + /media + proxy /api to the API on :8799.
import http from 'node:http';import fs from 'node:fs';import path from 'node:path';
const [site,media]=process.argv.slice(2);
const T={'.html':'text/html','.js':'text/javascript','.json':'application/json','.css':'text/css','.webp':'image/webp','.mp4':'video/mp4','.png':'image/png','.woff2':'font/woff2','.svg':'image/svg+xml','.webmanifest':'application/manifest+json'};
http.createServer((q,r)=>{const u=new URL(q.url,'http://x');
 if(u.pathname.startsWith('/api/')){const p=http.request({port:8799,path:q.url,method:q.method,headers:q.headers},pr=>{r.writeHead(pr.statusCode,pr.headers);pr.pipe(r)});q.pipe(p);return}
 const f=u.pathname.startsWith('/media/')?path.join(media,u.pathname.slice(7)):path.join(site,u.pathname==='/'?'index.html':u.pathname);
 fs.readFile(f,(e,b)=>{if(e){r.writeHead(404);r.end();return}r.writeHead(200,{'content-type':T[path.extname(f)]||'application/octet-stream'});r.end(b)})}).listen(8800);
