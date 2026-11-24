(() => {
  const N = window.Nochach;
  const M = window.NochachModem;
  const tx = new M.AcousticTransmitter();
  const $ = id => document.getElementById(id);

  let key = N.getLecturerKey();
  let currentLessonId = null;
  let lastLive = null;
  let lastQuestionsFetch = 0;

  function updateNavLinks() {
    $('nav-live').href = N.linkWithKey('/lecturer');
    $('nav-hw').href = N.linkWithKey('/lecturer/homework');
    $('nav-proj').href = N.linkWithKey('/projector');
    $('nav-xlsx').href = N.linkWithKey('/api/lecturer/attendance.xlsx');
    if (currentLessonId) {
      $('btn-export-csv').href = N.linkWithKey(`/api/lecturer/lessons/${currentLessonId}/attendance.csv`);
      $('btn-export-xlsx').href = N.linkWithKey('/api/lecturer/attendance.xlsx');
    }
  }

  // ---------- Tabs (live dashboard) ----------
  const TABS = ['class', 'attendance', 'poll', 'questions'];
  function showTab(tab) {
    if (!TABS.includes(tab)) tab = 'class';
    document.querySelectorAll('#live-view .tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    document.querySelectorAll('#live-view .tab-panel').forEach(p => p.classList.toggle('hidden', p.dataset.panel !== tab));
    if (location.hash !== `#${tab}`) history.replaceState(null, '', `${location.pathname}${location.search}#${tab}`);
  }
  document.querySelectorAll('#live-view .tab-btn').forEach(btn => {
    btn.addEventListener('click', () => showTab(btn.dataset.tab));
  });
  showTab(location.hash.slice(1));

  function setTabCount(id, text) {
    const el = $(id);
    el.classList.toggle('hidden', !text);
    if (text) el.textContent = text;
  }

  $('gate-key-btn').addEventListener('click', () => {
    const k = $('gate-key-in').value.trim();
    if (k) {
      N.setLecturerKey(k);
      key = k;
      $('auth-gate').classList.add('hidden');
      updateNavLinks();
      tick();
    }
  });

  // ---------- Start Lesson ----------
  $('start-lesson-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = $('f-title').value.trim();
    const expected_count = Number($('f-expected').value) || 0;
    const duration_min = Number($('f-duration').value) || 90;
    const topics = $('f-topics').value.split('\n').map(s => s.trim()).filter(Boolean);
    // Unlock AudioContext right inside the user click gesture!
    tx.start('000000', 'high');
    try {
      const lesson = await N.api('/api/lecturer/lessons', {
        lecturerKey: key,
        json: { title, expected_count, duration_min, topics },
      });
      currentLessonId = lesson.id;
      const setupRoster = $('f-roster-file').files[0];
      if (setupRoster) {
        await uploadRosterFile(lesson.id, setupRoster);
        $('f-roster-file').value = '';
      }
      const b = await N.api('/api/lecturer/broadcast', { lecturerKey: key });
      if (b.active) tx.update(b.code, b.band);
      await tick();
    } catch (err) {
      tx.stop();
      alert(err.message);
    }
  });

  async function uploadRosterFile(lessonId, file) {
    const fd = new FormData();
    fd.append('file', file);
    return N.api(`/api/lecturer/lessons/${lessonId}/roster`, {
      lecturerKey: key,
      method: 'POST',
      body: fd,
    });
  }

  function renderRoster(A) {
    const panel = $('roster-panel');
    if (!A || !A.roster_total) {
      panel.classList.add('hidden');
      return;
    }
    panel.classList.remove('hidden');
    const missing = A.roster_missing || [];
    $('roster-summary').innerHTML = `ברשימה: <strong>${A.roster_total}</strong> · נוכחים: <strong>${A.roster_present}</strong> · חסרים: <strong>${missing.length}</strong>`;
    $('roster-missing-list').innerHTML = missing.length
      ? `<strong>טרם סימנו נוכחות (${missing.length}):</strong> ${missing.map(m => N.esc(m.student_id ? `${m.name} (${m.student_id})` : m.name)).join(' · ')}`
      : '<span style="color:var(--success)">כל התלמידים ברשימה סימנו נוכחות ✓</span>';
  }

  $('btn-upload-roster').addEventListener('click', async () => {
    if (!currentLessonId) return;
    const file = $('roster-file').files[0];
    const msg = $('roster-msg');
    msg.classList.remove('hidden');
    if (!file) {
      msg.style.color = 'var(--danger)';
      msg.textContent = 'נא לבחור קובץ CSV או Excel (.xlsx).';
      return;
    }
    msg.style.color = 'var(--muted)';
    msg.textContent = 'מעלה ומעדכן רשימת תלמידים...';
    try {
      const res = await uploadRosterFile(currentLessonId, file);
      msg.style.color = 'var(--success)';
      msg.textContent = `הרשימה עודכנה (${res.count} תלמידים) ✓`;
      $('roster-file').value = '';
      await tick();
    } catch (err) {
      msg.style.color = 'var(--danger)';
      msg.textContent = `שגיאה בקליטת הקובץ: ${err.message}`;
    }
  });

  $('btn-clear-roster').addEventListener('click', async () => {
    if (!currentLessonId) return;
    await N.api(`/api/lecturer/lessons/${currentLessonId}/roster`, { lecturerKey: key, method: 'DELETE' });
    $('roster-msg').classList.add('hidden');
    await tick();
  });

  function renderPhotoCheck(pc) {
    const box = $('photo-count-box');
    if (!pc) {
      box.classList.add('hidden');
      box.textContent = '';
      return;
    }
    const pctText = `${Math.round((pc.diff_pct || 0) * 100)}%`;
    box.classList.remove('hidden', 'alert-danger', 'alert-success', 'alert-warn');
    if (pc.discrepancy) {
      box.classList.add('alert-danger');
      box.innerHTML = `<strong>אזהרת פער בנוכחות (YOLO):</strong> ${pc.checked_in} נרשמים דיגיטלית לעומת ${pc.people_count} אנשים שזוהו בתמונה (פער של ${pctText}).`;
    } else {
      box.classList.add('alert-success');
      box.innerHTML = `<strong>בדיקת תמונה (YOLO) תואמת:</strong> זוהו ${pc.people_count} אנשים בתמונה לעומת ${pc.checked_in} נרשמים דיגיטלית (פער של ${pctText}).`;
    }
  }

  $('btn-photo-count').addEventListener('click', async () => {
    if (!currentLessonId) return;
    const file = $('photo-count-file').files[0];
    const box = $('photo-count-box');
    if (!file) {
      box.className = 'alert alert-warn small';
      box.textContent = 'נא לבחור תמונת כיתה לפני הלחיצה.';
      return;
    }
    const btn = $('btn-photo-count');
    btn.disabled = true;
    btn.textContent = 'מנתח תמונה (YOLO)...';
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await N.api(`/api/lecturer/lessons/${currentLessonId}/attendance/photo-count`, {
        lecturerKey: key,
        method: 'POST',
        body: fd,
      });
      renderPhotoCheck(res);
      await tick();
    } catch (err) {
      box.className = 'alert alert-danger small';
      box.textContent = `שגיאה בזיהוי תמונה: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = 'ספור אנשים בתמונה';
    }
  });

  // ---------- Controls ----------
  $('btn-unlock-audio').addEventListener('click', async () => {
    await tx.resume();
    $('audio-unlock-banner').classList.add('hidden');
  });

  $('vol-slider').addEventListener('input', (e) => tx.setVolume(e.target.value));

  $('btn-next-topic').addEventListener('click', async () => {
    if (!currentLessonId) return;
    await N.api(`/api/lecturer/lessons/${currentLessonId}/next-topic`, { lecturerKey: key, method: 'POST' });
    await tick();
  });

  $('btn-toggle-qr').addEventListener('click', async () => {
    if (!lastLive || !lastLive.lesson) return;
    await N.api(`/api/lecturer/lessons/${currentLessonId}/qr`, {
      lecturerKey: key,
      json: { open: !lastLive.lesson.qr_open },
    });
    await tick();
  });

  $('btn-toggle-band').addEventListener('click', async () => {
    if (!lastLive || !lastLive.lesson) return;
    const nextBand = lastLive.lesson.band === 'high' ? 'low' : 'high';
    await N.api(`/api/lecturer/lessons/${currentLessonId}/band`, {
      lecturerKey: key,
      json: { band: nextBand },
    });
    await tick();
  });

  $('btn-reopen-att').addEventListener('click', async () => {
    if (!currentLessonId) return;
    tx.start('000000', lastLive?.lesson?.band || 'high');
    await N.api(`/api/lecturer/lessons/${currentLessonId}/attendance/reopen`, {
      lecturerKey: key,
      json: { minutes: 5 },
    });
    await tick();
  });

  $('btn-close-att').addEventListener('click', async () => {
    if (!currentLessonId) return;
    await N.api(`/api/lecturer/lessons/${currentLessonId}/attendance/close`, { lecturerKey: key, method: 'POST' });
    await tick();
  });

  $('btn-end-lesson').addEventListener('click', async () => {
    if (!currentLessonId) return;
    if (!confirm('לסיים את השיעור ולעצור את השידור?')) return;
    const endedId = currentLessonId;
    await N.api(`/api/lecturer/lessons/${endedId}/end`, { lecturerKey: key, method: 'POST' });
    tx.stop();
    location.href = N.linkWithKey('/lecturer/report', { lesson: endedId });
  });

  // ---------- Polls ----------
  $('btn-open-poll').addEventListener('click', async () => {
    if (!currentLessonId) return;
    const q = $('poll-q-input').value.trim();
    const options = {};
    for (const ch of ['A', 'B', 'C', 'D']) {
      const val = $(`poll-opt-${ch}`).value.trim();
      if (val) options[ch] = val;
    }
    await N.api(`/api/lecturer/lessons/${currentLessonId}/polls`, {
      lecturerKey: key,
      json: { question: q, options },
    });
    $('poll-q-input').value = '';
    for (const ch of ['A', 'B', 'C', 'D']) $(`poll-opt-${ch}`).value = '';
    await tick();
  });

  $('btn-close-poll').addEventListener('click', async () => {
    const pid = lastLive?.poll?.current_id;
    if (!pid) return;
    await N.api(`/api/lecturer/polls/${pid}/close`, { lecturerKey: key, method: 'POST' });
    await tick();
  });

  $('btn-reveal-poll').addEventListener('click', async () => {
    const rounds = lastLive?.poll?.rounds || [];
    const cur = rounds[rounds.length - 1];
    if (!cur) return;
    await N.api(`/api/lecturer/polls/${cur.id}/reveal`, {
      lecturerKey: key,
      json: { revealed: !cur.revealed },
    });
    await tick();
  });

  $('btn-ask-again').addEventListener('click', async () => {
    const pid = lastLive?.poll?.current_id;
    if (!pid) return;
    await N.api(`/api/lecturer/polls/${pid}/again`, { lecturerKey: key, method: 'POST' });
    await tick();
  });

  // ---------- Main Poll Loop ----------
  async function tick() {
    if (!key) {
      $('auth-gate').classList.remove('hidden');
      return;
    }
    try {
      const live = await N.api('/api/lecturer/live', { lecturerKey: key });
      lastLive = live;
      if (!live.lesson) {
        currentLessonId = null;
        tx.stop();
        $('setup-view').classList.remove('hidden');
        $('live-view').classList.add('hidden');
        await loadPastLessonsList();
        return;
      }

      currentLessonId = live.lesson.id;
      updateNavLinks();
      $('setup-view').classList.add('hidden');
      $('live-view').classList.remove('hidden');

      const [bcast, attTable, comments] = await Promise.all([
        N.api('/api/lecturer/broadcast', { lecturerKey: key }),
        N.api(`/api/lecturer/lessons/${currentLessonId}/attendance`, { lecturerKey: key }),
        N.api(`/api/lecturer/lessons/${currentLessonId}/comments`, { lecturerKey: key }),
      ]);

      // Sync acoustic transmitter
      if (bcast.active) {
        if (!tx.active) tx.start(bcast.code, bcast.band);
        else tx.update(bcast.code, bcast.band);
        $('audio-unlock-banner').classList.toggle('hidden', !tx.needsGesture());
      } else {
        if (tx.active) tx.stop();
        $('audio-unlock-banner').classList.add('hidden');
      }

      renderDashboard(live, bcast, attTable, comments);

      // Questions endpoint triggers LLM grouping at most once per 60 s
      const nowMs = Date.now();
      if (nowMs - lastQuestionsFetch > 1800) {
        lastQuestionsFetch = nowMs;
        const qs = await N.api(`/api/lecturer/lessons/${currentLessonId}/questions`, { lecturerKey: key });
        renderQuestions(qs);
      }
    } catch (err) {
      if (err.status === 401) {
        $('auth-gate').classList.remove('hidden');
      }
    }
  }

  async function loadPastLessonsList() {
    const lessons = await N.api('/api/lecturer/lessons', { lecturerKey: key });
    const box = $('past-lessons-list');
    if (!lessons.length) {
      box.textContent = 'אין שיעורים קודמים עדיין.';
      return;
    }
    box.innerHTML = lessons.map(l => `
      <div class="topic-item">
        <div>
          <strong>${N.esc(l.title)}</strong>
          <div class="small muted">${N.fmtDateTime(l.started_at)} · ${l.checked_in} נרשמו · דוח: ${N.esc(l.report_status)}</div>
        </div>
        <div class="row">
          <a class="btn btn-sm" href="${N.linkWithKey('/lecturer/report', { lesson: l.id })}">דוח שיעור</a>
          <a class="btn btn-sm" href="${N.linkWithKey(`/api/lecturer/lessons/${l.id}/attendance.csv`)}">CSV</a>
        </div>
      </div>
    `).join('');
  }

  function renderDashboard(live, bcast, attTable, comments) {
    const L = live.lesson;
    $('live-title').textContent = L.title;
    $('broadcast-badge').textContent = bcast.active ? 'משדר קוד קולי' : 'השידור כבוי';
    $('broadcast-badge').className = `badge ${bcast.active ? 'badge-success' : 'badge'}`;
    $('window-badge').textContent = L.attendance_open ? 'חלון נוכחות פתוח' : 'חלון נוכחות סגור';
    $('window-badge').className = `badge ${L.attendance_open ? 'badge-primary' : 'badge-warn'}`;
    $('rotates-in').textContent = bcast.active ? String(Math.ceil(bcast.rotates_in)) : '—';
    $('band-label').textContent = L.band === 'high' ? 'high (18kHz)' : 'low (16kHz)';
    $('btn-toggle-band').textContent = L.band === 'high' ? 'עבור לתדר נמוך (16kHz)' : 'חזור לתדר גבוה (18kHz)';
    $('btn-toggle-qr').textContent = L.qr_open ? 'הסתר QR מהמקרן' : 'הצג QR במקרן';
    $('final-qr-badge').classList.toggle('hidden', !L.final_qr_active);

    const curTopic = live.topics.find(t => t.current);
    $('current-topic-name').textContent = curTopic ? curTopic.name : '—';

    // Topic >30% alerts
    $('topic-alerts-box').innerHTML = (live.alerts || []).map(a => `
      <div class="alert alert-danger">
        <strong>התראה: מעל 30% מהכיתה (${N.pctText(a.pct)}) סימנו שלא הבינו את הנושא "${N.esc(a.topic)}" — מומלץ לחזור עליו כעת!</strong>
      </div>
    `).join('');

    // Attendance
    const A = live.attendance;
    $('att-ratio').textContent = A.expected ? `${A.count} מתוך ${A.expected} (חסרים: ${A.missing})` : `${A.count} נוכחים`;
    $('head-att').textContent = A.expected ? `${A.count}/${A.expected}` : String(A.count);
    setTabCount('tab-cnt-attendance', A.flagged ? String(A.flagged) : '');
    const pct = A.expected ? Math.min(100, Math.round((A.count / A.expected) * 100)) : (A.count ? 100 : 0);
    $('att-progress').style.width = `${pct}%`;
    $('cnt-sound').textContent = A.by_sound;
    $('cnt-qr').textContent = A.by_qr;
    $('cnt-flags').textContent = A.flagged;
    $('cnt-late').textContent = A.late;
    $('cnt-wifi').textContent = A.wifi_confirmed;

    const flagsPanel = $('flags-panel');
    if (A.flags && A.flags.length) {
      flagsPanel.classList.remove('hidden');
      const reasonHe = { late_code: 'קוד מאוחר (חשד להעברה)', shared_device: 'אותו מכשיר לכמה סטודנטים' };
      $('flags-list').innerHTML = A.flags.map(f => `
        <div class="alert alert-danger small" style="margin:6px 0;padding:8px 10px">
          <strong>${N.esc(f.name)}</strong> (${N.esc(f.student_id)}) · ${N.fmtTime(f.at)} ·
          ${f.reasons.map(r => N.esc(reasonHe[r] || r)).join(', ')}
        </div>
      `).join('');
    } else {
      flagsPanel.classList.add('hidden');
    }

    renderPhotoCheck(A.photo_check);
    renderRoster(A);

    $('att-tbody').innerHTML = (attTable.rows || []).map(r => `
      <tr>
        <td>${N.esc(r['Student ID'])}</td>
        <td>${N.esc(r['Name'])}</td>
        <td>${N.esc(r['Check-in time'])}</td>
        <td>${N.esc(r['Method'])}${r._wifi ? ' <span class="badge badge-success">Wi-Fi</span>' : ''}</td>
        <td>${r['Late'] === 'yes' ? '<span class="badge badge-warn">כן</span>' : 'לא'}</td>
        <td>${r['Flags'] ? `<span class="badge badge-danger">${N.esc(r['Flags'])}</span>` : '—'}</td>
        <td>${N.esc(r['Signal dB'])}</td>
      </tr>
    `).join('');

    // Reactions
    const R = live.reactions || {};
    const names = { confused: 'לא הבנתי', slower: 'לאט יותר', example: 'דוגמה' };
    $('reactions-card').classList.toggle('highlight', !!(R.confused && R.confused.highlight));
    $('reactions-alert-badge').classList.toggle('hidden', !(R.confused && R.confused.highlight));
    setTabCount('tab-cnt-class', (R.confused && R.confused.highlight) || (live.alerts || []).length ? '!' : '');
    $('reactions-bars').innerHTML = ['confused', 'slower', 'example'].map(k => {
      const item = R[k] || { count: 0, pct: 0, highlight: false };
      const p = Math.round((item.pct || 0) * 100);
      return `
        <div style="margin-bottom:10px">
          <div class="between small"><strong>${names[k]}</strong><span>${item.count} סטודנטים (${p}%)</span></div>
          <div class="progress ${item.highlight ? 'danger' : ''}"><div style="width:${p}%"></div></div>
        </div>`;
    }).join('');

    // Topics
    $('lecturer-topics-list').innerHTML = (live.topics || []).map(t => `
      <div class="topic-item ${t.current ? 'current' : ''}">
        <div>
          <strong>${N.esc(t.name)}</strong>
          ${t.current ? '<span class="badge badge-primary" style="margin-right:6px">נוכחי</span>' : ''}
        </div>
        <span class="badge ${t.alert ? 'badge-danger' : ''}">${N.pctText(t.confused_pct)} (${t.confused_count})</span>
      </div>
    `).join('');

    // Polls
    if (live.poll && live.poll.rounds && live.poll.rounds.length) {
      $('poll-controls').classList.remove('hidden');
      const rounds = live.poll.rounds;
      const cur = rounds[rounds.length - 1];
      setTabCount('tab-cnt-poll', cur.open ? `פעיל · ${cur.total || 0}` : '');
      $('btn-close-poll').disabled = !cur.open;
      $('btn-reveal-poll').textContent = cur.revealed ? 'הסתר תוצאות' : 'חשוף תוצאות במקרן ובטלפונים';
      $('poll-results-box').innerHTML = `<div class="grid-${rounds.length > 1 ? '2' : '1'}">` + rounds.map(r => {
        const total = r.total || 0;
        const rows = ['A', 'B', 'C', 'D'].map(ch => {
          const b = r.counts[ch];
          const p = total ? Math.round((b.count / total) * 100) : 0;
          const optText = r.options && r.options[ch] ? ` · ${N.esc(r.options[ch])}` : '';
          return `
            <div style="margin-bottom:8px">
              <div class="between small" style="margin-bottom:2px">
                <span><strong>${ch}</strong>${optText}</span>
                <span>${b.count} (${p}%)</span>
              </div>
              <div class="progress"><div style="width:${p}%"></div></div>
              <div class="small muted" style="margin-top:2px">
                בטוח: ${b.sure} · די בטוח: ${b.fairly} · מנחש: ${b.guess}${b.none ? ` · ללא: ${b.none}` : ''}
              </div>
            </div>`;
        }).join('');
        return `<div style="padding:10px;border:1px solid var(--border);border-radius:10px">
          <div class="between small" style="margin-bottom:8px">
            <strong>סבב ${r.round}${r.question ? ': ' + N.esc(r.question) : ''}</strong>
            <span class="badge ${r.open ? 'badge-success' : ''}">${r.open ? 'פתוח' : 'סגור'}${r.revealed ? ' · גלוי' : ''}</span>
          </div>${rows}</div>`;
      }).join('') + `</div>`;
    } else {
      $('poll-controls').classList.add('hidden');
      setTabCount('tab-cnt-poll', '');
      $('poll-results-box').textContent = 'אין סקר פעיל כרגע.';
    }

    // Comments
    $('comments-box').innerHTML = comments.length
      ? comments.map(c => `<div style="padding:8px 10px;border:1px solid var(--border);border-radius:8px;margin-bottom:6px">
          <div>${N.esc(c.text)}</div>
          <div class="small muted">${N.fmtTime(c.at)}</div>
        </div>`).join('')
      : 'אין הערות עדיין.';
  }

  function renderQuestions(qs) {
    const statusMap = {
      ok: { text: 'מקובץ ע״י AI', cls: 'badge-primary' },
      failed: { text: 'רשימה רגילה (קיבוץ נכשל)', cls: 'badge-warn' },
      none: { text: 'רשימה רגילה', cls: 'badge' },
    };
    const st = statusMap[qs.grouping_status] || statusMap.none;
    const openCount = (qs.groups || []).reduce((n, g) => n + g.questions.length, 0) + (qs.ungrouped || []).length;
    setTabCount('tab-cnt-questions', openCount ? String(openCount) : '');
    $('q-grouping-badge').textContent = st.text;
    $('q-grouping-badge').className = `badge ${st.cls}`;

    let html = '';
    if (qs.groups && qs.groups.length) {
      html += qs.groups.map(g => `
        <div style="padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px">
          <div style="margin-bottom:6px"><strong>${N.esc(g.label)}</strong> <span class="badge">${g.questions.length}</span></div>
          ${g.questions.map(renderQuestionItem).join('')}
        </div>`).join('');
    }
    if (qs.ungrouped && qs.ungrouped.length) {
      html += qs.ungrouped.map(renderQuestionItem).join('');
    }
    if (!html) html = '<div class="muted small">אין שאלות פתוחות כרגע.</div>';
    if (qs.answered && qs.answered.length) {
      const wasOpen = Boolean($('questions-box').querySelector('details')?.open);
      html += `<details style="margin-top:10px" ${wasOpen ? 'open' : ''}><summary class="small muted">שאלות שנענו בכיתה (${qs.answered.length})</summary>
        <div style="margin-top:8px">${qs.answered.map(renderQuestionItem).join('')}</div></details>`;
    }
    $('questions-box').innerHTML = html;
    $('questions-box').querySelectorAll('[data-q-answered]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const qid = Number(btn.dataset.qAnswered);
        const val = btn.dataset.nextVal === '1';
        await N.api(`/api/lecturer/questions/${qid}/answered`, { lecturerKey: key, json: { answered: val } });
        lastQuestionsFetch = 0;
        await tick();
      });
    });
  }

  function renderQuestionItem(q) {
    return `<div class="between" style="padding:7px 9px;background:var(--surface-2);border-radius:8px;margin-bottom:6px">
      <div>
        <div>${N.esc(q.text)}</div>
        <div class="small muted">${N.fmtTime(q.at)}</div>
      </div>
      <button type="button" class="btn btn-sm ${q.answered_in_class ? '' : 'btn-success'}"
              data-q-answered="${q.id}" data-next-val="${q.answered_in_class ? '0' : '1'}">
        ${q.answered_in_class ? 'בטל סימון' : 'נענה בכיתה ✓'}
      </button>
    </div>`;
  }

  updateNavLinks();
  tick();
  setInterval(tick, 1500);
})();
