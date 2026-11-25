/* Shared helpers for Nochach plain-JS pages (Hebrew RTL). */
window.Nochach = (() => {
  const LS_PROFILE = 'nochach_student_profile';
  const LS_DEVICE = 'nochach_device_id';
  const LS_TOKENS = 'nochach_lesson_tokens';
  const LS_RECEIPTS = 'nochach_hw_receipts';
  const SS_LKEY = 'nochach_lecturer_key';

  // Ensure any previously installed Service Worker refreshes immediately so cached scripts never go stale
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.getRegistrations().then((regs) => {
      regs.forEach((r) => r.update().catch(() => {}));
    }).catch(() => {});
  }

  function esc(v) {
    return String(v ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function validateIsraeliId(raw) {
    const trimmed = String(raw || '').trim();
    const digits = trimmed.replace(/\D/g, '');
    if (digits.length < 5 || digits.length > 9 || trimmed.length !== digits.length) {
      return null;
    }
    const s = digits.padStart(9, '0');
    let sum = 0;
    for (let i = 0; i < 9; i++) {
      let d = Number(s[i]) * (i % 2 === 0 ? 1 : 2);
      if (d > 9) d -= 9;
      sum += d;
    }
    return sum % 10 === 0 ? s : null;
  }

  function getDeviceId() {
    let id = localStorage.getItem(LS_DEVICE);
    if (!id || !/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
      const bytes = new Uint8Array(18);
      crypto.getRandomValues(bytes);
      id = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
      localStorage.setItem(LS_DEVICE, id);
    }
    return id;
  }

  function getProfile() {
    try {
      const p = JSON.parse(localStorage.getItem(LS_PROFILE) || 'null');
      return p && p.student_id && p.name ? p : null;
    } catch { return null; }
  }

  function setProfile(student_id, name) {
    localStorage.setItem(LS_PROFILE, JSON.stringify({ student_id, name }));
  }

  function clearProfile() {
    localStorage.removeItem(LS_PROFILE);
  }

  function _readMap(key) {
    try { return JSON.parse(localStorage.getItem(key) || '{}') || {}; }
    catch { return {}; }
  }

  function getToken(lessonId) {
    return _readMap(LS_TOKENS)[String(lessonId)] || '';
  }

  function setToken(lessonId, token) {
    const map = _readMap(LS_TOKENS);
    map[String(lessonId)] = token;
    localStorage.setItem(LS_TOKENS, JSON.stringify(map));
  }

  function clearTokens() {
    localStorage.removeItem(LS_TOKENS);
  }

  function getReceipt(exerciseId) {
    return _readMap(LS_RECEIPTS)[String(exerciseId)] || '';
  }

  function setReceipt(exerciseId, receipt) {
    const map = _readMap(LS_RECEIPTS);
    map[String(exerciseId)] = receipt;
    localStorage.setItem(LS_RECEIPTS, JSON.stringify(map));
  }

  function getLecturerKey() {
    const qs = new URLSearchParams(location.search);
    const fromUrl = (qs.get('key') || '').trim();
    if (fromUrl) {
      sessionStorage.setItem(SS_LKEY, fromUrl);
      return fromUrl;
    }
    return sessionStorage.getItem(SS_LKEY) || '';
  }

  function setLecturerKey(k) {
    if (k) sessionStorage.setItem(SS_LKEY, k.trim());
  }

  function linkWithKey(path, extra = {}) {
    const qs = new URLSearchParams();
    const k = getLecturerKey();
    if (k) qs.set('key', k);
    for (const [a, b] of Object.entries(extra)) {
      if (b !== undefined && b !== null && b !== '') qs.set(a, String(b));
    }
    const q = qs.toString();
    return q ? `${path}?${q}` : path;
  }

  function translateError(raw) {
    const msg = String(raw || '').trim();
    if (msg.includes('NOCHACH_LLM_API_KEY') || msg.includes('LLM not configured')) {
      return 'טרם הוגדר מפתח בינה מלאכותית — פתחו את חלונית הגדרת המפתחות בראש העמוד, הדביקו מפתח ולחצו שמור (NOCHACH_LLM_API_KEY)';
    }
    if (msg.includes('NOCHACH_STT_API_KEY') || msg.includes('Transcription not configured')) {
      return 'טרם הוגדר מפתח לתמלול הקלטות — הגדירו מפתח תמלול בחלונית ההגדרות בראש העמוד';
    }
    if (msg === 'end the lesson first') {
      return 'יש לסיים תחילה את השיעור הפעיל לפני העלאת הקלטת וידאו';
    }
    if (msg === 'upload slides with readable text first') {
      return 'לא נמצא טקסט שמור במצגת — בחרו קובץ מצגת (PDF או PPTX) ולחצו תחילה על "העלה שקפים" או בחרו קובץ ולחצו "סכם מצגת"';
    }
    if (msg === 'lecturer key required') {
      return 'מפתח המרצה חסר או שגוי — היכנסו דרך הקישור הפרטי של המרצה';
    }
    if (msg === 'slides file must be a PDF or PPTX') {
      return 'קובץ המצגת חייב להיות בפורמט PDF או PowerPoint (PPTX)';
    }
    return msg;
  }

  async function api(url, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (opts.lecturerKey) headers['X-Lecturer-Key'] = opts.lecturerKey;
    if (opts.lessonToken) headers['X-Lesson-Token'] = opts.lessonToken;
    let body = opts.body;
    if (opts.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(opts.json);
    }
    let res;
    try {
      res = await fetch(url, {
        method: opts.method || (body ? 'POST' : 'GET'),
        headers,
        body,
        cache: 'no-store',
      });
    } catch (netErr) {
      const err = new Error('אין תקשורת עם השרת — ודאו שהשרת פועל ברקע ונסו שוב');
      err.isNetwork = true;
      throw err;
    }
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!res.ok) {
      const rawDetail = (data && data.detail) || `שגיאת שרת (${res.status})`;
      const err = new Error(translateError(rawDetail));
      err.rawDetail = rawDetail;
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function fmtTime(unixSec) {
    if (!unixSec && unixSec !== 0) return '—';
    return new Date(unixSec * 1000).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function fmtDateTime(unixSec) {
    if (!unixSec && unixSec !== 0) return '—';
    return new Date(unixSec * 1000).toLocaleString('he-IL', {
      day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'
    });
  }

  function fmtOffset(sec) {
    if (sec === null || sec === undefined) return '—';
    const s = Math.max(0, Math.round(sec));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    return (h ? `${h}:` : '') + `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  }

  function toLocalInput(unixSec) {
    const d = new Date(unixSec * 1000);
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function fromLocalInput(val) {
    if (!val) return null;
    const ms = new Date(val).getTime();
    return Number.isFinite(ms) ? ms / 1000 : null;
  }

  function pctText(ratio) {
    return `${Math.round((ratio || 0) * 100)}%`;
  }

  return {
    esc, validateIsraeliId, getDeviceId, getProfile, setProfile, clearProfile,
    getToken, setToken, clearTokens, getReceipt, setReceipt,
    getLecturerKey, setLecturerKey, linkWithKey,
    api, fmtTime, fmtDateTime, fmtOffset, toLocalInput, fromLocalInput, pctText,
  };
})();
