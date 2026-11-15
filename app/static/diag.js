(() => {
  const N = window.Nochach;
  const M = window.NochachModem;
  const receiver = new M.AcousticReceiver();
  const $ = id => document.getElementById(id);

  let hitCount = 0;
  let hits = [];

  function symLabel(s) {
    if (s === null || s === undefined) return '—';
    if (s === M.MARK) return 'MARK';
    if (s === M.REPEAT) return 'REPEAT';
    return String(s);
  }

  function updateBand(prefix, info) {
    const snr = Math.max(0, info.snr || 0);
    $(`${prefix}-snr`).textContent = Number.isFinite(info.snr) ? info.snr.toFixed(1) : '—';
    $(`${prefix}-db`).textContent = Number.isFinite(info.db) ? `${info.db.toFixed(1)} dB` : '—';
    $(`${prefix}-floor`).textContent = Number.isFinite(info.floor) ? `${info.floor.toFixed(1)} dB` : '—';
    $(`${prefix}-sym`).textContent = symLabel(info.sym);
    $(`${prefix}-digits`).textContent = String(info.digits.length);

    const bar = $(`${prefix}-bar`);
    const pct = Math.min(100, Math.round((snr / 25) * 100));
    bar.style.width = `${pct}%`;
    bar.parentElement.classList.remove('success', 'warn', 'danger');
    bar.parentElement.classList.add(snr >= 8 ? 'success' : snr >= 4.5 ? 'warn' : 'danger');
  }

  $('btn-start').addEventListener('click', async () => {
    $('btn-start').classList.add('hidden');
    $('btn-stop').classList.remove('hidden');
    $('diag-status').textContent = 'מפעיל מיקרופון...';
    try {
      const live = await N.api('/api/student/live').catch(() => null);
      const activeBand = live && live.lesson ? ` (שידור נוכחי בשיעור: ${live.lesson.band})` : '';
      await receiver.monitor({
        onSample: (sample) => {
          const warnSr = sample.sampleRate < 44100 ? ' ⚠ תדר דגימה נמוך מדי לאולטרסוני' : '';
          $('diag-status').textContent = `תדר דגימה: ${sample.sampleRate} Hz${activeBand}${warnSr}`;
          updateBand('high', sample.high);
          updateBand('low', sample.low);
          if (sample.hits.length) {
            for (const h of sample.hits) {
              hitCount += 1;
              hits.unshift(`#${hitCount} · בנד ${h.band} · SNR ${h.snr} dB (${new Date().toLocaleTimeString('he-IL')})`);
            }
            hits = hits.slice(0, 8);
            $('hits-log').innerHTML = hits.map(x => `<div>✓ ${N.esc(x)}</div>`).join('');
          }
        },
      });
    } catch (err) {
      $('diag-status').textContent = `שגיאה: ${err.message}`;
      $('btn-start').classList.remove('hidden');
      $('btn-stop').classList.add('hidden');
    }
  });

  $('btn-stop').addEventListener('click', () => {
    receiver.stop();
    $('btn-start').classList.remove('hidden');
    $('btn-stop').classList.add('hidden');
    $('diag-status').textContent = 'המדידה נעצרה.';
  });
})();
