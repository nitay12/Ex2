/* IndexedDB comment queue + Service Worker registration for offline student comments. */
window.NochachOffline = (() => {
  const DB_NAME = 'nochach_offline';
  const STORE_NAME = 'comment_queue';
  let flushing = false;

  function openDb() {
    return new Promise((resolve, reject) => {
      if (!('indexedDB' in window)) {
        reject(new Error('IndexedDB not supported'));
        return;
      }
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

  function makeId() {
    if (crypto && crypto.randomUUID) return crypto.randomUUID();
    return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }

  function emitChanged(detail = {}) {
    window.dispatchEvent(new CustomEvent('nochach:offline-changed', { detail }));
  }

  async function queueComment({ lesson_id, lesson_title = '', text, token = null, student_id = null }) {
    const db = await openDb();
    const item = {
      client_id: makeId(),
      lesson_id: Number(lesson_id),
      lesson_title,
      text: String(text || '').trim(),
      token: token || null,
      student_id: student_id || null,
      created_at: Date.now(),
    };
    await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      tx.objectStore(STORE_NAME).put(item);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    if ('serviceWorker' in navigator && 'SyncManager' in window) {
      try {
        const reg = await navigator.serviceWorker.ready;
        await reg.sync.register('nochach-sync-comments');
      } catch (_) {
        // Fallback auto-flush on 'online' handles browsers without Background Sync.
      }
    }
    emitChanged({ queued: true });
    return item;
  }

  async function listQueuedComments(lessonId = null) {
    try {
      const db = await openDb();
      const all = await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const req = tx.objectStore(STORE_NAME).getAll();
        req.onsuccess = () => resolve(req.result || []);
        req.onerror = () => reject(req.error);
      });
      const filtered = lessonId === null ? all : all.filter(x => Number(x.lesson_id) === Number(lessonId));
      return filtered.sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
    } catch {
      return [];
    }
  }

  async function removeQueuedComment(clientId) {
    const db = await openDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      tx.objectStore(STORE_NAME).delete(clientId);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }

  async function flushCommentQueue() {
    if (flushing || !navigator.onLine) return { synced: 0, remaining: (await listQueuedComments()).length };
    flushing = true;
    let synced = 0;
    let dropped = 0;
    try {
      const items = await listQueuedComments();
      for (const item of items) {
        const headers = { 'Content-Type': 'application/json' };
        if (item.token) headers['X-Lesson-Token'] = item.token;
        try {
          const res = await fetch(`/api/lessons/${item.lesson_id}/comments`, {
            method: 'POST',
            headers,
            body: JSON.stringify({
              text: item.text,
              student_id: item.student_id || null,
              client_id: item.client_id,
            }),
          });
          if (res.ok) {
            await removeQueuedComment(item.client_id);
            synced += 1;
          } else if (res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429) {
            await removeQueuedComment(item.client_id);
            dropped += 1;
          } else {
            break;
          }
        } catch {
          break; // still offline
        }
      }
      const remaining = (await listQueuedComments()).length;
      if (synced > 0 || dropped > 0) emitChanged({ synced, dropped, remaining });
      return { synced, dropped, remaining };
    } finally {
      flushing = false;
    }
  }

  async function init() {
    if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
      try {
        await navigator.serviceWorker.register('/sw.js', { scope: '/' });
        navigator.serviceWorker.addEventListener('message', (ev) => {
          if (ev.data && ev.data.type === 'nochach-synced') {
            emitChanged({ syncedBySw: true });
          }
        });
      } catch (_) {
        // Non-fatal in local/insecure contexts.
      }
    }
    window.addEventListener('online', () => {
      emitChanged({ online: true });
      flushCommentQueue();
    });
    window.addEventListener('offline', () => {
      emitChanged({ online: false });
    });
    if (navigator.onLine) flushCommentQueue();
  }

  return { init, queueComment, listQueuedComments, flushCommentQueue };
})();
