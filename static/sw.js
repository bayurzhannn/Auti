// Stores only the fixed "no connection" page. Family screens, photos and API replies are never kept here.
const CACHE = "neurostep-offline-1"
const FILES = ["/app/static/offline.html", "/app/static/mark.svg"]

self.addEventListener("install", event => {
    event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES)).then(() => self.skipWaiting()))
})

self.addEventListener("activate", event => {
    event.waitUntil(caches.keys()
        .then(names => Promise.all(names.filter(name => name !== CACHE).map(name => caches.delete(name))))
        .then(() => self.clients.claim()))
})

self.addEventListener("fetch", event => {
    const path = new URL(event.request.url).pathname
    if (event.request.mode === "navigate") {
        event.respondWith(fetch(event.request).catch(() => caches.match(FILES[0])))
    } else if (path === FILES[1]) {
        event.respondWith(fetch(event.request).catch(() => caches.match(FILES[1])))
    }
})
