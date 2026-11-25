(() => {
  const N = window.Nochach;
  const M = window.NochachModem;
  const tx = new M.AcousticTransmitter();
  const $ = id => document.getElementById(id);

  let key = N.getLecturerKey();
  let currentLessonId = null;
  let lastLive = null;
  let lastQuestionsFetch = 0;
  let activeLecTab = 'attendance';
  let annotatedLessonId = null;
  let actionMsgTimer = null;

  function showActionMsg(text, kind = 'success', autoHideMs = 4500) {
    const el = $('lecturer-action-msg');
    if (!el) return;
    clearTimeout(actionMsgTimer);
    if (!text) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    const clsMap = {
      info: 'alert alert-info small',
      success: 'alert alert-success small',
      warn: 'alert alert-warn small',
      danger: 'alert alert-danger small',
    };
    el.className = clsMap[kind] || clsMap.info;
    el.textContent = text;
    if (autoHideMs > 0 && kind !== 'danger') {
      actionMsgTimer = setTimeout(() => el.classList.add('hidden'), autoHideMs);
    }
  }

  function safeStartAudio(code = '000000', band = 'high') {
    try {
      tx.start(code, band);
    } catch {
      // Never allow lack of audio hardware or browser autoplay policy to block UI actions
    }
  }

  function safeStopAudio() {
    try {
      tx.stop();
    } catch {}
  }

  // ---------- Topic Navigation ----------
  function switchLecTab(tab) {
    activeLecTab = tab;
    document.querySelectorAll('.topic-nav-btn[data-lec-tab]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.lecTab === tab);
    });
    document.querySelectorAll('.lec-topic-pane[data-lec-pane]').forEach(pane => {
      const show = tab === 'all' || pane.dataset.lecPane === tab;
      pane.classList.toggle('pane-hidden', !show);
    });
  }

  document.querySelectorAll('.topic-nav-btn[data-lec-tab]').forEach(btn => {
    btn.addEventListener('click', () => switchLecTab(btn.dataset.lecTab));
  });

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

  // ---------- One-Click Full Classroom Demo Seeder ----------
  async function triggerDemoSeed() {
    if (!key) {
      $('auth-gate').classList.remove('hidden');
      showActionMsg('יש להזין תחילה את מפתח המרצה.', 'warn');
      return;
    }
    const msg = $('demo-seed-msg');
    const b1 = $('btn-seed-demo');
    const b2 = $('btn-top-demo');
    const b1Orig = b1.textContent;
    const b2Orig = b2.textContent;
    b1.disabled = true;
    b2.disabled = true;
    b1.textContent = 'טוען נתונים...';
    b2.textContent = 'טוען...';
    msg.classList.remove('hidden');
    msg.style.color = 'var(--primary)';
    msg.textContent = 'טוען נתוני הדגמה לכיתה מלאה...';
    showActionMsg('טוען נתוני הדגמה לכיתה מלאה...', 'info', 0);
    try {
      safeStartAudio('000000', 'high');
      const res = await N.api('/api/lecturer/demo-seed', { lecturerKey: key, method: 'POST' });
      const okText = `נתוני ההדגמה נטענו בהצלחה ✓ שיעור חי עם ${res.checked_in} נוכחים מתוך ${res.roster_total}, דוח שיעור מוכן ו-${res.submissions_graded} מטלות בדוקות!`;
      msg.style.color = 'var(--success)';
      msg.textContent = okText;
      showActionMsg(okText, 'success', 7000);
      lastQuestionsFetch = 0;
      switchLecTab('attendance');
      await tick();
      const b = await N.api('/api/lecturer/broadcast', { lecturerKey: key });
      if (b.active) {
        try { tx.update(b.code, b.band); } catch {}
      }
    } catch (err) {
      safeStopAudio();
      msg.style.color = 'var(--danger)';
      msg.textContent = `שגיאה בטעינת הדגמה: ${err.message}`;
      showActionMsg(`שגיאה בטעינת הדגמה: ${err.message}`, 'danger');
    } finally {
      b1.disabled = false;
      b2.disabled = false;
      b1.textContent = b1Orig;
      b2.textContent = b2Orig;
    }
  }

  $('btn-seed-demo').addEventListener('click', triggerDemoSeed);
  $('btn-top-demo').addEventListener('click', triggerDemoSeed);

  // ---------- Start Lesson ----------
  $('start-lesson-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = $('f-title').value.trim();
    if (!title) {
      showActionMsg('נא להזין שם לשיעור.', 'warn');
      return;
    }
    const expected_count = Number($('f-expected').value) || 0;
    const duration_min = Number($('f-duration').value) || 90;
    const topics = $('f-topics').value.split('\n').map(s => s.trim()).filter(Boolean);
    const submitBtn = $('start-lesson-form').querySelector('button[type="submit"]');
    const origText = submitBtn ? submitBtn.textContent : '';
    if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = 'פותח שיעור ומפעיל שידור...'; }
    safeStartAudio('000000', 'high');
    try {
      const lesson = await N.api('/api/lecturer/lessons', {
        lecturerKey: key,
        json: { title, expected_count, duration_min, topics },
      });
      currentLessonId = lesson.id;
      $('photo-annotated-wrap').classList.add('hidden');
      annotatedLessonId = null;
      const setupRoster = $('f-roster-file').files[0];
      if (setupRoster) {
        await uploadRosterFile(lesson.id, setupRoster);
        $('f-roster-file').value = '';
      }
      const b = await N.api('/api/lecturer/broadcast', { lecturerKey: key });
      if (b.active) {
        try { tx.update(b.code, b.band); } catch {}
      }
      switchLecTab('attendance');
      showActionMsg(`השיעור "${title}" נפתח והשידור הקולי פעיל ✓`, 'success');
      await tick();
    } catch (err) {
      safeStopAudio();
      showActionMsg(`שגיאה בפתיחת שיעור: ${err.message}`, 'danger');
    } finally {
      if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = origText; }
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
      msg.textContent = 'נא לבחור קובץ CSV או אקסל (.xlsx).';
      return;
    }
    const btn = $('btn-upload-roster');
    btn.disabled = true;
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
    } finally {
      btn.disabled = false;
    }
  });

  $('btn-clear-roster').addEventListener('click', async () => {
    if (!currentLessonId) return;
    try {
      await N.api(`/api/lecturer/lessons/${currentLessonId}/roster`, { lecturerKey: key, method: 'DELETE' });
      $('roster-msg').classList.add('hidden');
      showActionMsg('רשימת התלמידים נוקתה.', 'info');
      await tick();
    } catch (err) {
      showActionMsg(`שגיאה בניקוי הרשימה: ${err.message}`, 'danger');
    }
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
      box.innerHTML = `<strong>אזהרת פער בנוכחות:</strong> ${pc.checked_in} נרשמים דיגיטלית לעומת <strong>${pc.people_count}</strong> אנשים שזוהו בתמונה (פער של ${pctText}).`;
    } else {
      box.classList.add('alert-success');
      box.innerHTML = `<strong>בדיקת תמונה תואמת ✓:</strong> זוהו <strong>${pc.people_count}</strong> אנשים בתמונה לעומת ${pc.checked_in} נרשמים דיגיטלית (פער של ${pctText}).`;
    }
  }

  $('btn-hide-photo-preview').addEventListener('click', () => {
    $('photo-annotated-wrap').classList.add('hidden');
  });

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
    btn.textContent = 'מזהה וממסגר תלמידים...';
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await N.api(`/api/lecturer/lessons/${currentLessonId}/attendance/photo-count`, {
        lecturerKey: key,
        method: 'POST',
        body: fd,
      });
      renderPhotoCheck(res);
      if (res.annotated_image) {
        $('photo-annotated-img').src = res.annotated_image;
        $('photo-annotated-wrap').classList.remove('hidden');
        annotatedLessonId = currentLessonId;
      }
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
    try {
      await tx.resume();
    } catch {}
    $('audio-unlock-banner').classList.add('hidden');
  });

  $('vol-slider').addEventListener('input', (e) => {
    try { tx.setVolume(e.target.value); } catch {}
  });

  $('btn-next-topic').addEventListener('click', async () => {
    if (!currentLessonId) return;
    $('btn-next-topic').disabled = true;
    try {
      await N.api(`/api/lecturer/lessons/${currentLessonId}/next-topic`, { lecturerKey: key, method: 'POST' });
      await tick();
      const curTopic = (lastLive?.topics || []).find(t => t.current);
      showActionMsg(`עברתם לנושא: "${curTopic ? curTopic.name : 'הבא'}" ✓`, 'success');
    } catch (err) {
      showActionMsg(`שגיאה במעבר נושא: ${err.message}`, 'danger');
    } finally {
      $('btn-next-topic').disabled = false;
    }
  });

  $('btn-toggle-qr').addEventListener('click', async () => {
    if (!lastLive || !lastLive.lesson) return;
    $('btn-toggle-qr').disabled = true;
    try {
      const nextOpen = !lastLive.lesson.qr_open;
      await N.api(`/api/lecturer/lessons/${currentLessonId}/qr`, {
        lecturerKey: key,
        json: { open: nextOpen },
      });
      await tick();
      showActionMsg(nextOpen ? 'קוד הסריקה מוצג כעת במסך המקרן ✓' : 'קוד הסריקה הוסתר ממסך המקרן.', 'info');
    } catch (err) {
      showActionMsg(`שגיאה בעדכון קוד המקרן: ${err.message}`, 'danger');
    } finally {
      $('btn-toggle-qr').disabled = false;
    }
  });

  $('btn-toggle-band').addEventListener('click', async () => {
    if (!lastLive || !lastLive.lesson) return;
    $('btn-toggle-band').disabled = true;
    try {
      const nextBand = lastLive.lesson.band === 'high' ? 'low' : 'high';
      await N.api(`/api/lecturer/lessons/${currentLessonId}/band`, {
        lecturerKey: key,
        json: { band: nextBand },
      });
      await tick();
      showActionMsg(`תדר השידור הוחלף ל-${nextBand === 'high' ? 'גבוה (18kHz)' : 'נמוך (16kHz)'} ✓`, 'info');
    } catch (err) {
      showActionMsg(`שגיאה בהחלפת תדר: ${err.message}`, 'danger');
    } finally {
      $('btn-toggle-band').disabled = false;
    }
  });

  $('btn-reopen-att').addEventListener('click', async () => {
    if (!currentLessonId) return;
    $('btn-reopen-att').disabled = true;
    try {
      safeStartAudio('000000', lastLive?.lesson?.band || 'high');
      await N.api(`/api/lecturer/lessons/${currentLessonId}/attendance/reopen`, {
        lecturerKey: key,
        json: { minutes: 5 },
      });
      await tick();
      showActionMsg('חלון הנוכחות נפתח מחדש ל-5 דקות נוספות ✓', 'success');
    } catch (err) {
      showActionMsg(`שגיאה בפתיחת חלון הנוכחות: ${err.message}`, 'danger');
    } finally {
      $('btn-reopen-att').disabled = false;
    }
  });

  $('btn-close-att').addEventListener('click', async () => {
    if (!currentLessonId) return;
    $('btn-close-att').disabled = true;
    try {
      await N.api(`/api/lecturer/lessons/${currentLessonId}/attendance/close`, { lecturerKey: key, method: 'POST' });
      await tick();
      showActionMsg('חלון רישום הנוכחות נסגר.', 'info');
    } catch (err) {
      showActionMsg(`שגיאה בסגירת חלון הנוכחות: ${err.message}`, 'danger');
    } finally {
      $('btn-close-att').disabled = false;
    }
  });

  $('btn-end-lesson').addEventListener('click', async () => {
    if (!currentLessonId) return;
    if (!confirm('לסיים את השיעור ולעבור לדוח השיעור?')) return;
    $('btn-end-lesson').disabled = true;
    try {
      const endedId = currentLessonId;
      await N.api(`/api/lecturer/lessons/${endedId}/end`, { lecturerKey: key, method: 'POST' });
      safeStopAudio();
      location.href = N.linkWithKey('/lecturer/report', { lesson: endedId });
    } catch (err) {
      $('btn-end-lesson').disabled = false;
      showActionMsg(`שגיאה בסיום השיעור: ${err.message}`, 'danger');
    }
  });

  // ---------- Polls ----------
  $('btn-open-poll').addEventListener('click', async () => {
    if (!currentLessonId) return;
    $('btn-open-poll').disabled = true;
    try {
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
      showActionMsg('הסקר נפתח ונשלח לטלפונים של התלמידים ✓', 'success');
    } catch (err) {
      showActionMsg(`שגיאה בפתיחת סקר: ${err.message}`, 'danger');
    } finally {
      $('btn-open-poll').disabled = false;
    }
  });

  $('btn-close-poll').addEventListener('click', async () => {
    const pid = lastLive?.poll?.current_id;
    if (!pid) return;
    $('btn-close-poll').disabled = true;
    try {
      await N.api(`/api/lecturer/polls/${pid}/close`, { lecturerKey: key, method: 'POST' });
      await tick();
      showActionMsg('ההצבעה בסקר נסגרה.', 'info');
    } catch (err) {
      showActionMsg(`שגיאה בסגירת סקר: ${err.message}`, 'danger');
    } finally {
      $('btn-close-poll').disabled = false;
    }
  });

  $('btn-reveal-poll').addEventListener('click', async () => {
    const rounds = lastLive?.poll?.rounds || [];
    const cur = rounds[rounds.length - 1];
    if (!cur) return;
    $('btn-reveal-poll').disabled = true;
    try {
      const nextRev = !cur.revealed;
      await N.api(`/api/lecturer/polls/${cur.id}/reveal`, {
        lecturerKey: key,
        json: { revealed: nextRev },
      });
      await tick();
      showActionMsg(nextRev ? 'תוצאות הסקר נחשפו במקרן ובטלפונים ✓' : 'תוצאות הסקר הוסתרו.', 'success');
    } catch (err) {
      showActionMsg(`שגיאה בעדכון תצוגת סקר: ${err.message}`, 'danger');
    } finally {
      $('btn-reveal-poll').disabled = false;
    }
  });

  $('btn-ask-again').addEventListener('click', async () => {
    const pid = lastLive?.poll?.current_id;
    if (!pid) return;
    $('btn-ask-again').disabled = true;
    try {
      await N.api(`/api/lecturer/polls/${pid}/again`, { lecturerKey: key, method: 'POST' });
      await tick();
      showActionMsg('נפתח סבב הצבעה חדש לאותו סקר ✓', 'success');
    } catch (err) {
      showActionMsg(`שגיאה בפתיחת סבב נוסף: ${err.message}`, 'danger');
    } finally {
      $('btn-ask-again').disabled = false;
    }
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
        safeStopAudio();
        $('setup-view').classList.remove('hidden');
        $('live-view').classList.add('hidden');
        await loadPastLessonsList();
        return;
      }

      if (annotatedLessonId && annotatedLessonId !== live.lesson.id) {
        $('photo-annotated-wrap').classList.add('hidden');
        annotatedLessonId = null;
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

      // Sync acoustic transmitter safely
      if (bcast.active) {
        try {
          if (!tx.active) tx.start(bcast.code, bcast.band);
          else tx.update(bcast.code, bcast.band);
          $('audio-unlock-banner').classList.toggle('hidden', !tx.needsGesture());
        } catch {
          $('audio-unlock-banner').classList.add('hidden');
        }
      } else {
        if (tx.active) safeStopAudio();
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
      } else if (err.isNetwork) {
        showActionMsg(err.message, 'danger');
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
    const statusHe = { none: 'טרם עובד', processing: 'בעיבוד...', done: 'מוכן ✓', partial: 'חלקי' };
    box.innerHTML = lessons.map(l => `
      <div class="topic-item">
        <div>
          <strong>${N.esc(l.title)}</strong>
          <div class="small muted">${N.fmtDateTime(l.started_at)} · ${l.checked_in} נרשמו · דוח: ${N.esc(statusHe[l.report_status] || l.report_status)}</div>
        </div>
        <div class="row">
          <a class="btn btn-sm btn-primary" href="${N.linkWithKey('/lecturer/report', { lesson: l.id })}">דוח וסיכומים</a>
          <a class="btn btn-sm" href="${N.linkWithKey(`/api/lecturer/lessons/${l.id}/attendance.csv`)}">גיליון CSV</a>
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
    $('band-label').textContent = L.band === 'high' ? 'גבוה (18kHz)' : 'נמוך (16kHz)';
    $('btn-toggle-band').textContent = L.band === 'high' ? 'עבור לתדר נמוך (16kHz)' : 'חזור לתדר גבוה (18kHz)';
    $('btn-toggle-qr').textContent = L.qr_open ? 'הסתר קוד מהמקרן' : 'הצג קוד סריקה במקרן';
    $('final-qr-badge').classList.toggle('hidden', !L.final_qr_active);

    const curTopic = live.topics.find(t => t.current);
    $('current-topic-name').textContent = curTopic ? curTopic.name : '—';

    // Topic >30% alerts
    $('topic-alerts-box').innerHTML = (live.alerts || []).map(a => `
      <div class="alert alert-danger">
        <strong>התראה כיתתית: מעל 30% מהתלמידים (${N.pctText(a.pct)}) סימנו שלא הבינו את הנושא "${N.esc(a.topic)}" — מומלץ לעצור להסבר קצר!</strong>
      </div>
    `).join('');

    // Attendance & Tab counters
    const A = live.attendance;
<<<<<<< HEAD
    $('tab-cnt-att').textContent = A.expected ? `${A.count}/${A.expected}` : String(A.count);
    $('tab-cnt-topics').textContent = (live.alerts && live.alerts.length)
      ? `⚠ ${live.alerts.length}`
      : String((live.topics || []).length);
    const pollRounds = live.poll?.rounds || [];
    const curPoll = pollRounds[pollRounds.length - 1];
    $('tab-cnt-polls').textContent = curPoll ? (curPoll.open ? `פעיל (${curPoll.total})` : `${curPoll.total}`) : '—';
    $('tab-cnt-qa').textContent = String((live.open_questions || 0) + (comments ? comments.length : 0));

    $('att-ratio').textContent = A.expected ? `${A.count} מתוך ${A.expected} נוכחים (חסרים: ${A.missing})` : `${A.count} נוכחים`;
=======
    $('att-ratio').textContent = A.expected ? `${A.count} מתוך ${A.expected} (חסרים: ${A.missing})` : `${A.count} נוכחים`;
    $('head-att').textContent = A.expected ? `${A.count}/${A.expected}` : String(A.count);
    setTabCount('tab-cnt-attendance', A.flagged ? String(A.flagged) : '');
>>>>>>> 677db8bd1188a468817fb8ad132d84b7a0bf69d2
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
      const reasonHe = { late_code: 'קוד מאוחר (חשד להעברה)', shared_device: 'אותו מכשיר לכמה תלמידים' };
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

    const methodHe = { sound: 'זיהוי קולי', QR: 'קוד סריקה', absent: 'נעדר' };
    $('att-tbody').innerHTML = (attTable.rows || []).map(r => `
      <tr>
        <td>${N.esc(r['Student ID'])}</td>
        <td><strong>${N.esc(r['Name'])}</strong></td>
        <td>${N.esc((r['Check-in time'] || '').split(' ')[1] || r['Check-in time'])}</td>
        <td>${N.esc(methodHe[r['Method']] || r['Method'])}${r._wifi ? ' <span class="badge badge-success">רשת קמפוס</span>' : ''}</td>
        <td>${r['Late'] === 'yes' ? '<span class="badge badge-warn">כן</span>' : 'לא'}</td>
        <td>${r['Flags'] ? `<span class="badge badge-danger">${N.esc(r['Flags'])}</span>` : '—'}</td>
        <td>${N.esc(r['Signal dB'])}</td>
      </tr>
    `).join('');

    // Reactions
    const R = live.reactions || {};
    const names = { confused: 'לא הבנתי', slower: 'לאט יותר', example: 'אפשר דוגמה?' };
    $('reactions-card').classList.toggle('highlight', !!(R.confused && R.confused.highlight));
    $('reactions-alert-badge').classList.toggle('hidden', !(R.confused && R.confused.highlight));
    setTabCount('tab-cnt-class', (R.confused && R.confused.highlight) || (live.alerts || []).length ? '!' : '');
    $('reactions-bars').innerHTML = ['confused', 'slower', 'example'].map(k => {
      const item = R[k] || { count: 0, pct: 0, highlight: false };
      const p = Math.round((item.pct || 0) * 100);
      return `
        <div style="margin-bottom:10px">
          <div class="between small"><strong>${names[k]}</strong><span>${item.count} תלמידים (${p}%)</span></div>
          <div class="progress ${item.highlight ? 'danger' : ''}"><div style="width:${p}%"></div></div>
        </div>`;
    }).join('');

    // Topics
    $('lecturer-topics-list').innerHTML = (live.topics || []).map(t => `
      <div class="topic-item ${t.current ? 'current' : ''}">
        <div>
          <strong>${N.esc(t.name)}</strong>
          ${t.current ? '<span class="badge badge-primary" style="margin-right:6px">נלמד כעת</span>' : ''}
        </div>
        <span class="badge ${t.alert ? 'badge-danger' : ''}">${N.pctText(t.confused_pct)} קושי (${t.confused_count})</span>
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
                בטוח: ${b.sure} · די בטוח: ${b.fairly} · מנחש: ${b.guess}${b.none ? ` · ללא סימון: ${b.none}` : ''}
              </div>
            </div>`;
        }).join('');
        return `<div style="padding:10px;border:1px solid var(--border);border-radius:10px">
          <div class="between small" style="margin-bottom:8px">
            <strong>סבב ${r.round}${r.question ? ': ' + N.esc(r.question) : ''}</strong>
            <span class="badge ${r.open ? 'badge-success' : ''}">${r.open ? 'פתוח להצבעה' : 'סגור'}${r.revealed ? ' · מוצג לכיתה' : ''}</span>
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
      ok: { text: 'מקובץ אוטומטית לפי נושאים', cls: 'badge-primary' },
      failed: { text: 'רשימה רגילה', cls: 'badge-warn' },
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
      html += `<details style="margin-top:10px" ${wasOpen ? 'open' : ''}><summary class="small muted" style="cursor:pointer">שאלות שכבר נענו בכיתה (${qs.answered.length})</summary>
        <div style="margin-top:8px">${qs.answered.map(renderQuestionItem).join('')}</div></details>`;
    }
    $('questions-box').innerHTML = html;
    $('questions-box').querySelectorAll('[data-q-answered]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const qid = Number(btn.dataset.qAnswered);
        const val = btn.dataset.nextVal === '1';
        btn.disabled = true;
        try {
          await N.api(`/api/lecturer/questions/${qid}/answered`, { lecturerKey: key, json: { answered: val } });
          lastQuestionsFetch = 0;
          await tick();
        } catch (err) {
          showActionMsg(`שגיאה בעדכון שאלה: ${err.message}`, 'danger');
        } finally {
          btn.disabled = false;
        }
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
