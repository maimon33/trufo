// Pages are network-first (cache only when offline), so a deploy is picked up on the
// next load. Hashed assets never change, so they can be served from cache.
const CACHE = 'trufo-pwa-v2'
const SHELL = '/app/index.html'

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.add(SHELL)))
  self.skipWaiting()
})

self.addEventListener('activate', e => {
  // Delete all old caches from previous versions
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))
    )
  )
  self.clients.claim()
})

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url)
  // Never cache API calls
  if (e.request.method !== 'GET' || url.pathname.startsWith('/api/')) return

  if (e.request.mode === 'navigate') {
    e.respondWith(
      fetch(e.request)
        .then(res => {
          const copy = res.clone()
          caches.open(CACHE).then(c => c.put(SHELL, copy))
          return res
        })
        .catch(() => caches.match(SHELL))
    )
    return
  }

  e.respondWith(
    caches.match(e.request).then(r => r || fetch(e.request))
  )
})
