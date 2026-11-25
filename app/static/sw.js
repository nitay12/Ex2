/* Service Worker: caches student app shell + past lessons for offline use,
 * purges old caches automatically, and never caches lecturer pages. */
const CACHE_NAME = 'nochach-shell-v3';
const DB_NAME = 'nochach_offline';
const STORE_NAME = 'comment_queue';
const SHELL_ASSETS = [
  '/',
  '/static/app.css',
  '/static/common.js',
  '/static/modem.js',
  '/static/offline.js',
  '/static/student.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.all(
        SHELL_ASSETS.map((url) =>
          fetch(url, { cache: 'no-cache' })
            .then((res) => (res.ok ? cache.put(url, res) : null))
            .catch(() => null)
        )
      )
    )
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never intercept lecturer/projector pages or non-student API calls
  if (
    url.pathname.startsWith('/lecturer') ||
    url.pathname.startsWith('/projector') ||
    (url.pathname.startsWith('/api/') && !url.pathname.startsWith('/api/student/lessons'))
  ) {
    return;
  }

  if (url.pathname.startsWith('/api/student/lessons')) {
    event.respondWith(
      fetch(req, { cache: 'no-store' }).then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy));
        }
        return res;
      }).catch(() => caches.match(req))
    );
    return;
  }

  if (url.pathname === '/' || url.pathname.startsWith('/static/')) {
    event.respondWith(
      fetch(req, { cache: 'no-cache' }).then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy));
        }
        return res;
      }).catch(() => caches.match(req, { ignoreSearch: true }))
    );
  }
});

function openOfflineDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: 'client_id' });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function getAllQueueItems(db) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readonly');
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

function deleteQueueItem(db, key) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    const req = tx.objectStore(STORE_NAME).delete(key);
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
  });
}

async function syncQueuedCommentsFromSW() {
  const db = await openOfflineDb();
  const items = (await getAllQueueItems(db)).sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
  for (const item of items) {
    const headers = { 'Content-Type': 'application/json' };
    if (item.token) headers['X-Lesson-Token'] = item.token;
    const res = await fetch(`/api/lessons/${item.lesson_id}/comments`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        text: item.text,
        student_id: item.student_id || null,
        client_id: item.client_id,
      }),
    });
    if (res.ok || (res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429)) {
      await deleteQueueItem(db, item.client_id);
    } else {
      throw new Error(`HTTP ${res.status}`);
    }
  }
  const clients = await self.clients.matchAll({ includeUncontrolled: true });
  for (const c of clients) c.postMessage({ type: 'nochach-synced' });
}

self.addEventListener('sync', (event) => {
  if (event.tag === 'nochach-sync-comments') {
    event.waitUntil(syncQueuedCommentsFromSW());
  }
});
