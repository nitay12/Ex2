(() => {
  const N = window.Nochach;
  const M = window.NochachModem;
  const receiver = new M.AcousticReceiver();

  let activeTab = 'live';
  let liveState = null;
  let pendingQr = null; // { ticket, expiresAt, title }
  let checkinSubState = 'idle'; // idle | listening | mic_blocked | couldnt_hear | closed | already | error
  let editingProfile = false;
  let myChoice = null;
  let myConfidence = null;
  let lastPollId = null;

  const $ = id => document.getElementById(id);

  // ---------- Tabs ----------
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });
  $('btn-go-lessons').addEventListener('click', () => switchTab('lessons'));
  $('btn-go-homework').addEventListener('click', () => switchTab('homework'));

  function switchTab(tab) {
    activeTab = tab;
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    $('tab-live').classList.toggle('hidden', tab !== 'live');
    $('tab-lessons').classList.toggle('hidden', tab !== 'lessons');
    $('tab-homework').classList.toggle('hidden', tab !== 'homework');
    if (tab === 'lessons') loadPastLessons();
    if (tab === 'homework') loadHomework();
  }

  // ---------- Profile Setup ----------
  function renderChip() {
    const p = N.getProfile();
    $('student-chip').innerHTML = p
      ? `<span>${N.esc(p.name)}</span><button type="button" id="chip-edit" class="btn btn-sm">החלף משתמש</button>`
      : `<span class="muted">לא מוגדר</span>`;
    const btn = $('chip-edit');
    if (btn) btn.addEventListener('click', () => {
      editingProfile = true;
      renderLiveSection();
    });
  }

  $('setup-id').addEventListener('input', () => {
    const raw = $('setup-id').value.trim();
    if (!raw) { $('setup-id-err').textContent = ''; return; }
    $('setup-id-err').textContent = N.validateIsraeliId(raw) ? '' : 'מספר ת״ז אינו תקין (יש לבדוק ספרת ביקורת)';
  });

  $('setup-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const sid = N.validateIsraeliId($('setup-id').value);
    if (!sid) {
      $('setup-id-err').textContent = 'מספר תעודת הזהות אינו תקין — יש להזין 5–9 ספרות כולל ספרת ביקורת';
      return;
    }
    const name = $('setup-name').value.trim().replace(/\s+/g, ' ');
    if (name.length < 2 || name.length > 60) {
      $('setup-id-err').textContent = 'יש להזין שם מלא (2–60 תווים)';
      return;
    }
    const prev = N.getProfile();
    if (prev && prev.student_id !== sid) {
      N.clearTokens();
      if (liveState) liveState.checked_in = false;
    }
    N.setProfile(sid, name);
    editingProfile = false;
    checkinSubState = 'idle';
    $('checkin-success-banner').classList.add('hidden');
    renderChip();
    if (pendingQr && Date.now() < pendingQr.expiresAt) {
      await submitCheckin({ method: 'qr', qr_ticket: pendingQr.ticket });
    } else {
      await pollStudentLive();
    }
  });

  $('setup-cancel').addEventListener('click', () => {
    editingProfile = false;
    renderLiveSection();
  });

  $('btn-not-you').addEventListener('click', () => {
    receiver.stop();
    const p = N.getProfile();
    if (p) {
      $('setup-id').value = p.student_id;
      $('setup-name').value = p.name;
    }
    editingProfile = true;
    renderLiveSection();
  });

  // ---------- QR URL handling ----------
  async function handleQrQuery() {
    const qs = new URLSearchParams(location.search);
    const code = (qs.get('qr') || '').trim();
    if (!code) return;
    history.replaceState({}, '', location.pathname);
    try {
      const res = await N.api('/api/qr/redeem', { json: { code } });
      if (res.status === 'ok') {
        pendingQr = {
          ticket: res.ticket,
          expiresAt: Date.now() + res.expires_in * 1000,
          title: res.lesson.title,
        };
        const banner = $('qr-banner');
        banner.classList.remove('hidden', 'alert-danger');
        banner.classList.add('alert-info');
        banner.textContent = `קוד QR נקלט לשיעור "${res.lesson.title}".`;
        const p = N.getProfile();
        if (p) {
          await submitCheckin({ method: 'qr', qr_ticket: pendingQr.ticket });
        }
      } else {
        showQrBanner('קוד ה־QR פג תוקף — סרקו שוב את הקוד שעל המקרן.', true);
      }
    } catch (err) {
      showQrBanner(`שגיאה בקליטת QR: ${err.message}`, true);
    }
  }

  function showQrBanner(msg, isError) {
    const banner = $('qr-banner');
    banner.classList.remove('hidden', 'alert-info', 'alert-danger');
    banner.classList.add(isError ? 'alert-danger' : 'alert-info');
    banner.textContent = msg;
  }

  // ---------- Check-in flow ----------
  async function submitCheckin(payload) {
    const p = N.getProfile();
    if (!p) return;
    const body = Object.assign({
      student_id: p.student_id,
      name: p.name,
      device_id: N.getDeviceId(),
    }, payload);
    const res = await N.api('/api/checkin', { json: body });
    if (res.status === 'ok') {
      pendingQr = null;
      $('qr-banner').classList.add('hidden');
      N.setToken(res.lesson.id, res.token);
      checkinSubState = 'idle';
      $('checkin-success-banner').classList.remove('hidden');
      $('checkin-success-note').textContent = res.late ? ' (נרשם באיחור)' : '';
      await pollStudentLive();
    } else if (res.status === 'already') {
      pendingQr = null;
      checkinSubState = 'already';
      $('ci-already-time').textContent = `זמן רישום מקורי: ${N.fmtTime(res.at)}`;
      renderLiveSection();
    } else if (res.status === 'closed') {
      checkinSubState = 'closed';
      renderLiveSection();
    } else if (res.status === 'qr_expired') {
      pendingQr = null;
      checkinSubState = 'error';
      $('ci-error-msg').textContent = 'קוד ה־QR פג תוקף — סרקו קוד חדש מהמקרן.';
      renderLiveSection();
    } else if (res.status === 'invalid_code') {
      checkinSubState = 'error';
      $('ci-error-msg').textContent = 'הקוד שנקלט אינו תקין או שפג תוקפו — נסו שוב.';
      renderLiveSection();
    } else {
      checkinSubState = 'idle';
      renderLiveSection();
    }
  }

  async function startSoundCheckin() {
    if (pendingQr && Date.now() < pendingQr.expiresAt) {
      await submitCheckin({ method: 'qr', qr_ticket: pendingQr.ticket });
      return;
    }
    checkinSubState = 'listening';
    $('listen-bar').style.width = '0%';
    $('listen-sec').textContent = '25';
    renderLiveSection();

    try {
      const result = await receiver.listen({
        timeoutMs: 25000,
        onProgress: (ratio, secLeft) => {
          $('listen-bar').style.width = `${Math.round(ratio * 100)}%`;
          $('listen-sec').textContent = String(secLeft);
        },
      });
      if (result.status === 'decoded') {
        await submitCheckin({ method: 'sound', code: result.code, signal_db: result.signalDb });
      } else if (result.status === 'timeout') {
        N.api('/api/checkin/failure', {
          json: { device_id: N.getDeviceId(), reason: 'timeout' },
        }).catch(() => {});
        checkinSubState = 'couldnt_hear';
        $('qr-hint').classList.add('hidden');
        renderLiveSection();
      } else {
        checkinSubState = 'idle';
        renderLiveSection();
      }
    } catch (err) {
      if (err.kind === 'mic_blocked') {
        checkinSubState = 'mic_blocked';
      } else if (err.kind === 'no_https') {
        checkinSubState = 'error';
        $('ci-error-msg').textContent = 'הגישה למיקרופון דורשת חיבור HTTPS מאובטח.';
      } else if (err.kind === 'no_mic') {
        checkinSubState = 'error';
        $('ci-error-msg').textContent = 'לא זוהה מיקרופון במכשיר.';
      } else {
        checkinSubState = 'error';
        $('ci-error-msg').textContent = `שגיאה בהפעלת המיקרופון: ${err.message}`;
      }
      renderLiveSection();
    }
  }

  $('btn-im-here').addEventListener('click', startSoundCheckin);
  $('btn-retry-mic').addEventListener('click', startSoundCheckin);
  $('btn-try-again').addEventListener('click', startSoundCheckin);
  $('btn-err-retry').addEventListener('click', startSoundCheckin);
  $('btn-cancel-listen').addEventListener('click', () => {
    receiver.stop();
    checkinSubState = 'idle';
    renderLiveSection();
  });
  $('btn-ask-qr').addEventListener('click', () => {
    $('qr-hint').classList.remove('hidden');
  });

  // ---------- Polling live state ----------
  async function pollStudentLive() {
    try {
      const currentId = liveState && liveState.lesson ? liveState.lesson.id : null;
      const token = currentId ? N.getToken(currentId) : '';
      let data = await N.api('/api/student/live', { lessonToken: token });
      // If a lesson just appeared or changed, re-fetch with that lesson's saved token
      if (data.lesson && !data.checked_in) {
        const saved = N.getToken(data.lesson.id);
        if (saved && saved !== token) {
          data = await N.api('/api/student/live', { lessonToken: saved });
        }
      }
      liveState = data;
      renderLiveSection();
    } catch { /* retry on next tick */ }
  }

  function renderLiveSection() {
    const profile = N.getProfile();
    const setupCard = $('setup-card');
    const checkinCard = $('checkin-card');
    const noLessonCard = $('no-lesson-card');
    const livePanel = $('live-panel');

    setupCard.classList.add('hidden');
    checkinCard.classList.add('hidden');
    noLessonCard.classList.add('hidden');
    livePanel.classList.add('hidden');

    if (!profile || editingProfile) {
      setupCard.classList.remove('hidden');
      $('setup-cancel').classList.toggle('hidden', !profile);
      return;
    }

    if (!liveState || !liveState.lesson) {
      noLessonCard.classList.remove('hidden');
      return;
    }

    if (liveState.checked_in) {
      livePanel.classList.remove('hidden');
      renderParticipation(liveState);
      return;
    }

    // Not checked in yet -> show check-in card
    checkinCard.classList.remove('hidden');
    const L = liveState.lesson;
    $('ci-lesson-title').textContent = L.title;
    $('ci-who').textContent = `${profile.name} (${profile.student_id})`;
    $('ci-band-badge').textContent = L.band === 'low' ? 'תדר נמוך (16kHz)' : 'אולטרסוני (18kHz)';

    const hasPendingQr = pendingQr && Date.now() < pendingQr.expiresAt;
    let state = checkinSubState;
    if (!L.attendance_open && !hasPendingQr && state === 'idle') {
      state = 'closed';
    }
    $('ci-closed-msg').textContent = L.qr_visible
      ? 'חלון הצליל נסגר, אך קוד QR מוצג כעת על המקרן — סרקו אותו עם מצלמת הטלפון.'
      : 'חלון הנוכחות נסגר — יש לפנות למרצה.';

    for (const key of ['idle', 'listening', 'mic-blocked', 'couldnt-hear', 'closed', 'already', 'error']) {
      $(`ci-state-${key}`).classList.toggle('hidden', state.replace('_', '-') !== key);
    }
  }

  // ---------- Live Participation Rendering ----------
  function renderParticipation(data) {
    $('live-lesson-title').textContent = data.lesson.title;

    // Poll
    const pollCard = $('poll-card');
    if (data.poll) {
      pollCard.classList.remove('hidden');
      if (data.poll.id !== lastPollId) {
        lastPollId = data.poll.id;
        myChoice = data.poll.my_choice || null;
        myConfidence = data.poll.my_confidence || null;
        $('poll-saved-msg').textContent = '';
      } else {
        if (data.poll.my_choice) myChoice = data.poll.my_choice;
        if (data.poll.my_confidence) myConfidence = data.poll.my_confidence;
      }
      $('poll-round-badge').textContent = `סבב ${data.poll.round}`;
      $('poll-question').textContent = data.poll.question || 'בחרו תשובה בהתאם לשאלת המרצה';
      document.querySelectorAll('#poll-choices .choice-btn').forEach(b => {
        b.classList.toggle('selected', b.dataset.choice === myChoice);
      });
      document.querySelectorAll('#conf-pills .conf-btn').forEach(b => {
        b.classList.toggle('selected', b.dataset.conf === myConfidence);
      });
    } else {
      pollCard.classList.add('hidden');
      lastPollId = null;
    }

    // Revealed poll
    const revCard = $('revealed-poll-card');
    if (data.revealed && data.revealed.rounds && data.revealed.rounds.length) {
      revCard.classList.remove('hidden');
      $('revealed-poll-body').innerHTML = renderPollRoundsHtml(data.revealed.rounds);
    } else {
      revCard.classList.add('hidden');
    }

    // Topics
    const topicsCard = $('topics-card');
    if (data.topics && data.topics.length) {
      topicsCard.classList.remove('hidden');
      $('student-topics-list').innerHTML = data.topics.map(t => `
        <div class="topic-item ${t.current ? 'current' : ''}">
          <div>
            <strong>${N.esc(t.name)}</strong>
            ${t.current ? '<span class="badge badge-primary" style="margin-right:6px">כעת</span>' : ''}
          </div>
          <button type="button" class="btn btn-sm ${t.i_marked ? 'btn-warn' : ''}" data-topic-toggle="${t.id}" data-marked="${t.i_marked ? '1' : '0'}">
            ${t.i_marked ? 'לא הבנתי ✓ (בטל)' : 'לא הבנתי נושא זה'}
          </button>
        </div>
      `).join('');
      document.querySelectorAll('[data-topic-toggle]').forEach(btn => {
        btn.addEventListener('click', () => toggleTopicConfusion(Number(btn.dataset.topicToggle), btn.dataset.marked !== '1'));
      });
    } else {
      topicsCard.classList.add('hidden');
    }
  }

  function renderPollRoundsHtml(rounds) {
    return `<div class="grid-${rounds.length > 1 ? '2' : '1'}">` + rounds.map(r => {
      const total = r.total || 0;
      const bars = ['A', 'B', 'C', 'D'].map(ch => {
        const c = r.counts[ch].count;
        const pct = total ? Math.round((c / total) * 100) : 0;
        return `
          <div class="bar-row">
            <strong>${ch}</strong>
            <div class="progress"><div style="width:${pct}%"></div></div>
            <span class="small muted">${c} (${pct}%)</span>
          </div>`;
      }).join('');
      return `<div style="padding:8px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px">
        <div class="between small" style="margin-bottom:6px">
          <strong>סבב ${r.round}${r.question ? ': ' + N.esc(r.question) : ''}</strong>
          <span class="muted">${total} משיבים</span>
        </div>${bars}</div>`;
    }).join('') + `</div>`;
  }

  async function sendPollAnswer() {
    if (!liveState || !liveState.poll || !myChoice) return;
    const token = N.getToken(liveState.lesson.id);
    try {
      await N.api(`/api/polls/${liveState.poll.id}/answer`, {
        lessonToken: token,
        json: { choice: myChoice, confidence: myConfidence },
      });
      $('poll-saved-msg').textContent = `תשובה ${myChoice} נשמרה (ניתן לשנות עד סגירת הסקר)`;
      await pollStudentLive();
    } catch (err) {
      $('poll-saved-msg').textContent = `לא ניתן לשמור: ${err.message}`;
    }
  }

  document.querySelectorAll('#poll-choices .choice-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      myChoice = btn.dataset.choice;
      sendPollAnswer();
    });
  });

  document.querySelectorAll('#conf-pills .conf-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      myConfidence = myConfidence === btn.dataset.conf ? null : btn.dataset.conf;
      if (myChoice) sendPollAnswer();
      else renderLiveSection();
    });
  });

  document.querySelectorAll('.reaction-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (!liveState || !liveState.lesson) return;
      const token = N.getToken(liveState.lesson.id);
      const kind = btn.dataset.react;
      try {
        const res = await N.api('/api/reactions', { lessonToken: token, json: { kind } });
        btn.classList.add('sent');
        setTimeout(() => btn.classList.remove('sent'), 900);
        $('reaction-ack').textContent = res.counted
          ? 'הסימון התקבל ונרשם למרצה ✓'
          : 'הסימון התקבל ✓ (נמדד פעם בדקה לכל סטודנט)';
      } catch (err) {
        $('reaction-ack').textContent = err.message;
      }
    });
  });

  async function toggleTopicConfusion(topicId, confused) {
    if (!liveState || !liveState.lesson) return;
    const token = N.getToken(liveState.lesson.id);
    await N.api(`/api/topics/${topicId}/confused`, { lessonToken: token, json: { confused } });
    await pollStudentLive();
  }

  $('question-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!liveState || !liveState.lesson) return;
    const text = $('question-text').value.trim();
    if (!text) return;
    const token = N.getToken(liveState.lesson.id);
    $('question-clarification').classList.add('hidden');
    try {
      const res = await N.api('/api/questions', { lessonToken: token, json: { text } });
      $('question-text').value = '';
      $('question-notice').textContent = res.notice;
      $('question-notice').classList.remove('hidden');
      if (res.clarification) {
        $('question-clarification-text').textContent = res.clarification;
        $('question-clarification').classList.remove('hidden');
      }
    } catch (err) {
      $('question-notice').textContent = err.message;
      $('question-notice').classList.remove('hidden');
    }
  });

  $('live-comment-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!liveState || !liveState.lesson) return;
    const text = $('live-comment-text').value.trim();
    if (!text) return;
    const token = N.getToken(liveState.lesson.id);
    try {
      await N.api(`/api/lessons/${liveState.lesson.id}/comments`, { lessonToken: token, json: { text } });
      $('live-comment-text').value = '';
      $('live-comment-ack').textContent = 'ההערה נשמרה בעילום שם ✓';
    } catch (err) {
      $('live-comment-ack').textContent = err.message;
    }
  });

  // ---------- Past Lessons Tab ----------
  async function loadPastLessons() {
    const lessons = await N.api('/api/student/lessons');
    const sel = $('past-lesson-select');
    if (!lessons.length) {
      sel.innerHTML = '';
      $('past-lesson-detail').innerHTML = '<div class="card muted">עדיין אין שיעורים במערכת.</div>';
      return;
    }
    const prev = sel.value;
    sel.innerHTML = lessons.map(l =>
      `<option value="${l.id}">${N.esc(l.title)} (${N.fmtDateTime(l.started_at)})${l.live ? ' • חי' : ''}</option>`
    ).join('');
    if (prev && lessons.some(l => String(l.id) === prev)) sel.value = prev;
    await renderPastLessonDetail(Number(sel.value));
  }

  $('past-lesson-select').addEventListener('change', (e) => {
    if (e.target.value) renderPastLessonDetail(Number(e.target.value));
  });

  async function renderPastLessonDetail(lessonId) {
    const data = await N.api(`/api/student/lessons/${lessonId}`);
    const token = N.getToken(lessonId);
    let html = '';

    html += `<div class="card"><h3>סיכומים ממוקדים לנושאים מורכבים</h3>`;
    if (data.summaries.length) {
      html += data.summaries.map(s => `
        <div style="padding:10px;background:var(--surface-2);border-radius:10px;margin-bottom:8px">
          <strong>${N.esc(s.topic)}</strong>
          <div style="white-space:pre-wrap;margin-top:4px">${N.esc(s.summary)}</div>
        </div>`).join('');
    } else {
      html += `<p class="muted small">אין סיכומים ממוקדים שפורסמו לשיעור זה.</p>`;
    }
    html += `</div>`;

    html += `<div class="card"><h3>תשובות מאושרות מהמרצה</h3>`;
    if (data.answers.length) {
      html += data.answers.map(a => `
        <div style="padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px">
          <div class="small muted">שאלה: ${N.esc(a.question)}</div>
          <div style="white-space:pre-wrap;margin-top:4px"><strong>תשובה:</strong> ${N.esc(a.answer)}</div>
        </div>`).join('');
    } else {
      html += `<p class="muted small">אין עדיין תשובות שפורסמו לשיעור זה.</p>`;
    }
    if (data.next_lesson_count) {
      html += `<div class="alert alert-info small" style="margin-bottom:0">${data.next_lesson_count} שאלות סומנו למענה בשיעור הבא.</div>`;
    }
    html += `</div>`;

    html += `<div class="card"><h3>הערות על השיעור</h3>`;
    if (!data.comments_open) {
      html += `<p class="muted small">אפשרות ההערות לשיעור זה נסגרה עם תחילת השיעור הבא.</p>`;
    } else if (!token) {
      html += `<p class="muted small">רק סטודנטים שנרשמו לשיעור זה ממכשיר זה יכולים להשאיר הערה אנונימית.</p>`;
    } else {
      html += `
        <form id="past-comment-form">
          <textarea id="past-comment-text" maxlength="1000" placeholder="השאירו הערה אנונימית (פתוח עד תחילת השיעור הבא)..."></textarea>
          <button type="submit" class="btn btn-primary" style="margin-top:8px;width:100%">שלח הערה</button>
        </form>
        <div id="past-comment-ack" class="small muted" style="margin-top:6px"></div>`;
    }
    html += `</div>`;
    $('past-lesson-detail').innerHTML = html;

    const form = $('past-comment-form');
    if (form) {
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const text = $('past-comment-text').value.trim();
        if (!text) return;
        try {
          await N.api(`/api/lessons/${lessonId}/comments`, { lessonToken: token, json: { text } });
          $('past-comment-text').value = '';
          $('past-comment-ack').textContent = 'ההערה נשמרה בהצלחה ✓';
        } catch (err) {
          $('past-comment-ack').textContent = err.message;
        }
      });
    }
  }

  // ---------- Homework Tab ----------
  const STATUS_HE = {
    met: { text: 'עמד/ה בדרישה', cls: 'badge-success' },
    partial: { text: 'חלקי', cls: 'badge-warn' },
    missing: { text: 'חסר', cls: 'badge-danger' },
  };

  async function loadHomework() {
    const exercises = await N.api('/api/exercises');
    const wrap = $('homework-list');
    if (!exercises.length) {
      wrap.innerHTML = '<div class="card muted">אין עדיין תרגילים פתוחים.</div>';
      return;
    }
    const profile = N.getProfile();
    const parts = [];
    for (const ex of exercises) {
      const receipt = N.getReceipt(ex.id);
      let mine = null;
      if (receipt) {
        try { mine = await N.api(`/api/exercises/${ex.id}/mine?receipt=${encodeURIComponent(receipt)}`); }
        catch { /* receipt unknown */ }
      }
      parts.push(renderExerciseCard(ex, mine, profile));
    }
    wrap.innerHTML = parts.join('');
    exercises.forEach(ex => {
      const form = document.getElementById(`hw-form-${ex.id}`);
      if (form) {
        form.addEventListener('submit', (e) => submitHomework(e, ex.id));
      }
    });
  }

  function renderExerciseCard(ex, mine, profile) {
    const criteriaHtml = ex.criteria.map(c => `<li>${N.esc(c)}</li>`).join('');
    let uploadHtml = '';
    if (ex.open) {
      uploadHtml = `
        <form id="hw-form-${ex.id}" style="margin-top:12px;padding-top:12px;border-top:1px solid var(--border)">
          <div class="grid-2">
            <div>
              <label>תעודת זהות</label>
              <input type="text" name="student_id" inputmode="numeric" maxlength="9" value="${N.esc(profile ? profile.student_id : '')}" required>
            </div>
            <div>
              <label>שם מלא</label>
              <input type="text" name="name" maxlength="60" value="${N.esc(profile ? profile.name : '')}" required>
            </div>
          </div>
          <label>קובץ PDF להגשה ${mine ? '(העלאה מחדש תחליף את הקובץ הקיים)' : ''}</label>
          <input type="file" name="file" accept="application/pdf,.pdf" required>
          <button type="submit" class="btn btn-primary" style="margin-top:10px;width:100%">
            ${mine ? 'החלף הגשה (PDF)' : 'הגש עבודה (PDF)'}
          </button>
          <div id="hw-msg-${ex.id}" class="small" style="margin-top:6px"></div>
        </form>`;
    } else if (!mine) {
      uploadHtml = `<p class="muted small" style="margin-top:8px">המועד האחרון להגשה עבר.</p>`;
    }

    let feedbackHtml = '';
    if (mine) {
      feedbackHtml += `<div class="alert alert-info small" style="margin-top:12px">הגשה שמורה מתאריך ${N.fmtDateTime(mine.uploaded_at)}.</div>`;
      if (!mine.released) {
        feedbackHtml += `<p class="muted small">המשוב הייעוצי טרם פורסם על ידי המרצה.</p>`;
      } else {
        feedbackHtml += `<div class="alert alert-success small"><strong>משוב ייעוצי (לא ציון וללא דירוג):</strong> נועד לעזור לך ללמוד מטעויות ולהשתפר.</div>`;
        if (mine.review) {
          feedbackHtml += `<p><strong>סיכום:</strong> ${N.esc(mine.review.summary)}</p>`;
          feedbackHtml += mine.review.criteria.map(c => {
            const st = STATUS_HE[c.status] || STATUS_HE.partial;
            return `<div style="padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px">
              <div class="between"><strong>${N.esc(c.criterion)}</strong><span class="badge ${st.cls}">${st.text}</span></div>
              <div class="small" style="margin-top:6px">${N.esc(c.comment)}</div>
              <div class="small" style="margin-top:6px;color:var(--primary-hover)"><strong>הצעה לשיפור:</strong> ${N.esc(c.suggestion)}</div>
            </div>`;
          }).join('');
        } else {
          feedbackHtml += `<p class="muted small">המשוב האישי הוסתר או לא זמין, אך דפוסי הכיתה זמינים מטה.</p>`;
        }
        if (mine.patterns && mine.patterns.length) {
          feedbackHtml += `<h4 style="margin:12px 0 6px">דפוסי הכיתה לפי קריטריונים</h4>` + mine.patterns.map(p => `
            <div style="padding:8px 10px;background:var(--surface-2);border-radius:8px;margin-bottom:6px" class="small">
              <strong>${N.esc(p.criterion)}:</strong> ${N.esc(p.headline)}
              ${p.pattern ? `<div class="muted" style="margin-top:2px">${N.esc(p.pattern)}</div>` : ''}
            </div>`).join('');
        }
      }
    }

    return `<div class="card">
      <div class="between">
        <h3 style="margin:0">${N.esc(ex.title)}</h3>
        <span class="badge ${ex.open ? 'badge-success' : 'badge-warn'}">${ex.open ? 'פתוח להגשה' : 'הדדליין עבר'}</span>
      </div>
      <div class="small muted" style="margin-top:4px">מועד הגשה: ${N.fmtDateTime(ex.deadline)}</div>
      ${ex.requirements ? `<p style="white-space:pre-wrap;margin:8px 0">${N.esc(ex.requirements)}</p>` : ''}
      <div class="small"><strong>קריטריונים לבדיקה:</strong><ul style="margin:4px 0 0;padding-right:18px">${criteriaHtml}</ul></div>
      ${uploadHtml}
      ${feedbackHtml}
    </div>`;
  }

  async function submitHomework(e, exId) {
    e.preventDefault();
    const form = e.target;
    const msg = $(`hw-msg-${exId}`);
    const sid = N.validateIsraeliId(form.student_id.value);
    if (!sid) {
      msg.style.color = 'var(--danger)';
      msg.textContent = 'מספר תעודת הזהות אינו תקין.';
      return;
    }
    const name = form.name.value.trim().replace(/\s+/g, ' ');
    if (name.length < 2) {
      msg.style.color = 'var(--danger)';
      msg.textContent = 'יש להזין שם מלא.';
      return;
    }
    const file = form.file.files[0];
    if (!file) return;
    N.setProfile(sid, name);
    renderChip();
    const fd = new FormData();
    fd.append('student_id', sid);
    fd.append('name', name);
    fd.append('receipt', N.getReceipt(exId));
    fd.append('file', file);
    msg.style.color = 'var(--muted)';
    msg.textContent = 'מעלה קובץ...';
    try {
      const res = await N.api(`/api/exercises/${exId}/submission`, { method: 'POST', body: fd });
      N.setReceipt(exId, res.receipt);
      await loadHomework();
    } catch (err) {
      msg.style.color = 'var(--danger)';
      msg.textContent = `שגיאה בהגשה: ${err.message}`;
    }
  }

  // ---------- Init ----------
  async function init() {
    renderChip();
    await handleQrQuery();
    await pollStudentLive();
    setInterval(() => {
      if (activeTab === 'live') pollStudentLive();
    }, 1500);
  }

  init();
})();
