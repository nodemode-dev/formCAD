const VERSION = '__VERSION__';
const FILES = __FILES__;
const PREFIX = 'formcad-';
const CACHE = PREFIX + VERSION;
const INDEX = '__files__';
const base = new URL(self.registration.scope);
const full = (path) => new URL(path, base).href;
const known = new Map(FILES.map(([path, hash]) => [full(path), hash]));

async function indexOf(cache) {
  const r = await cache.match(full(INDEX));
  return r ? r.json() : {};
}

async function fill() {
  const cache = await caches.open(CACHE);
  const olds = (await caches.keys()).filter((n) => n.startsWith(PREFIX) && n !== CACHE);
  const have = [];
  for (const n of olds) {
    const c = await caches.open(n);
    have.push([c, await indexOf(c)]);
  }
  const done = await indexOf(cache);
  for (const [path, hash] of FILES) {
    const url = full(path);
    if (done[path] === hash && await cache.match(url)) continue;
    let res = null;
    for (const [c, idx] of have) if (!res && idx[path] === hash) res = await c.match(url);
    if (!res) {
      res = await fetch(url, { cache: 'no-cache', credentials: 'same-origin' });
      if (!res.ok) throw new Error(`${path}: ${res.status}`);
      const bytes = await res.clone().arrayBuffer();
      const sum = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((b) => b.toString(16).padStart(2, '0')).join('');
      if (!sum.startsWith(hash)) throw new Error(`${path} changed while it was loading`);
    }
    await cache.put(url, res);
    done[path] = hash;
  }
  await cache.put(full(INDEX), new Response(JSON.stringify(done), { headers: { 'content-type': 'application/json' } }));
}

self.addEventListener('install', (e) => { e.waitUntil(fill()); });

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    for (const n of await caches.keys()) if (n.startsWith(PREFIX) && n !== CACHE) await caches.delete(n);
    await self.clients.claim();
  })());
});

self.addEventListener('message', (e) => { if (e.data === 'use') void self.skipWaiting(); });

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) return;
  url.search = '';
  url.hash = '';
  const page = url.href === base.href || req.mode === 'navigate' && !known.has(url.href);
  const target = page ? full('index.html') : url.href;
  if (!known.has(target)) return;
  e.respondWith((async () => {
    const hit = await (await caches.open(CACHE)).match(target);
    return hit ?? fetch(req);
  })());
});
