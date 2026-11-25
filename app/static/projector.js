(() => {
  const N = window.Nochach;
  const $ = id => document.getElementById(id);
  let lastQrUrl = '';

  function renderAuthError() {
    $('proj-title').textContent = 'נוכח – מקרן';
    $('proj-body').innerHTML = `
      <p style="color:#cbd5e1">נדרש מפתח מרצה (?key=) כדי להציג את מסך המקרן.</p>
      <div style="max-width:340px;margin:16px auto" class="row">
        <input id="proj-key-in" type="text" placeholder="הדבק מפתח מרצה">
        <button id="proj-key-btn" class="btn btn-primary" type="button">כניסה</button>
      </div>`;
    $('proj-key-btn').addEventListener('click', () => {
      const k = $('proj-key-in').value.trim();
      if (k) { N.setLecturerKey(k); poll(); }
    });
  }

  function renderPollRounds(rounds) {
    return `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px;text-align:right;margin-top:20px">` +
      rounds.map(r => {
        const total = r.total || 0;
        const bars = ['A', 'B', 'C', 'D'].map(ch => {
          const c = r.counts[ch].count;
          const pct = total ? Math.round((c / total) * 100) : 0;
          const optText = r.options && r.options[ch] ? ` · ${N.esc(r.options[ch])}` : '';
          return `
            <div style="margin-bottom:10px">
              <div style="font-size:1.1rem;margin-bottom:4px"><strong>${ch}</strong><span style="color:#cbd5e1">${optText}</span></div>
              <div style="display:grid;grid-template-columns:1fr 90px;gap:10px;align-items:center">
                <div style="height:22px;background:#0f172a;border-radius:999px;overflow:hidden;border:1px solid #334155">
                  <div style="height:100%;width:${pct}%;background:#38bdf8"></div>
                </div>
                <span style="font-size:1.05rem">${c} (${pct}%)</span>
              </div>
            </div>`;
        }).join('');
        return `<div style="background:#0f172a;padding:18px;border-radius:16px;border:1px solid #334155">
          <div style="display:flex;justify-content:space-between;margin-bottom:12px;color:#94a3b8">
            <strong>סבב ${r.round}</strong>
            <span>${total} משיבים</span>
          </div>
          ${bars}
        </div>`;
      }).join('') + `</div>`;
  }

  async function poll() {
    const key = N.getLecturerKey();
    if (!key) { renderAuthError(); return; }
    try {
      const state = await N.api('/api/projector/state', { lecturerKey: key });
      $('proj-title').textContent = state.title ? state.title : 'נוכח – ממתין לתחילת שיעור';

      if (state.mode === 'qr') {
        const src = `/api/projector/qr.svg?key=${encodeURIComponent(key)}&t=${encodeURIComponent(state.qr.url)}`;
        if (lastQrUrl !== state.qr.url) {
          lastQrUrl = state.qr.url;
          $('proj-body').innerHTML = `
            ${state.qr.final ? '<div class="badge badge-warn" style="font-size:1rem;padding:6px 14px;margin-bottom:8px">QR סופי – הזדמנות אחרונה לרישום נוכחות</div>' : ''}
            <p style="font-size:1.25rem;margin:6px 0;color:#e2e8f0">סרקו באמצעות מצלמת הטלפון לרישום נוכחות</p>
            <div class="qr-frame"><img id="qr-img" alt="QR Code" src="${src}"></div>
            <div style="color:#94a3b8;font-size:1rem">הקוד מתעדכן אוטומטית כל כמה שניות (<span id="qr-sec">${Math.ceil(state.qr.expires_in)}</span> שנ')</div>`;
        } else {
          const sec = $('qr-sec');
          if (sec) sec.textContent = String(Math.max(1, Math.ceil(state.qr.expires_in)));
        }
      } else if (state.mode === 'poll') {
        lastQrUrl = '';
        $('proj-body').innerHTML = `
          <div class="badge badge-primary" style="font-size:1rem;padding:6px 14px">תוצאות סקר</div>
          ${state.poll.question ? `<h2 style="font-size:1.7rem;margin:14px 0 0">${N.esc(state.poll.question)}</h2>` : ''}
          ${renderPollRounds(state.poll.rounds)}`;
      } else {
        lastQrUrl = '';
        const idleText = state.title ? 'השיעור מתנהל כעת' : 'המסך יתעדכן כשהמרצה יתחיל שיעור';
        $('proj-body').innerHTML = `<p style="font-size:1.2rem;color:#94a3b8;margin:12px 0 0">${idleText}</p>`;
      }
    } catch (err) {
      if (err.status === 401) renderAuthError();
    }
  }

  poll();
  setInterval(poll, 1500);
})();
