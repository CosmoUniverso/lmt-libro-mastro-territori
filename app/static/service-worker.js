const CACHE = 'lmt-v0.16.0rc8.post1';
const FILES = [
  '/static/app.css', '/static/app.js', '/static/secret-fields.js', '/static/secret-fields.css',
  '/static/manifest.webmanifest', '/static/app-icon.svg', '/static/osm-card-editor.js',
  '/static/sync.js', '/static/sync-receipt.js', '/static/install.js', '/static/offline.html', '/static/lmt-192.png', '/static/lmt-512.png'
];
self.addEventListener('install', event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES))));
self.addEventListener('message', event => {
  if (event.data?.type === 'activate') self.skipWaiting();
});
self.addEventListener('activate', event => event.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('lmt-v') && key !== CACHE)
    .map(key => caches.delete(key)))).then(() => self.clients.claim())
));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).catch(() => caches.match('/static/offline.html')));
  } else if (FILES.includes(url.pathname)) {
    event.respondWith(fetch(event.request).catch(() => caches.match(url.pathname)));
  }
});
