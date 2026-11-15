(() => {
  const N = window.Nochach;
  const $ = id => document.getElementById(id);

  let key = N.getLecturerKey();
  let lessonId = Number(new URLSearchParams(location.search).get('lesson')) || null;
  let lastReport = null;
  let pollTimer = null;

  function updateNav() {
    $('nav-live').href = N.linkWithKey('/lecturer');
    $('nav-hw').href = N.linkWithKey('/lecturer/homework');
    if (lessonId) {
      $('nav-csv').href = N.linkWithKey(`/api/lecturer/lessons/${lessonId}/attendance.csv`);
      $('nav-csv').classList.remove('hidden');
    }
  }

  $('gate-key-btn').addEventListener('click', () => {
    const k = $('gate-key-in').value.trim();
    if (k) { N.setLecturerKey(k); key = k; $('auth-gate').classList.add('hidden'); init(); }
  });

  function seekTo(offset) {
    const player = $('rec-player');
    if (!lastReport || !lastReport.has_recording || offset === null || offset === undefined) return;
    player.currentTime = Math.max(0, Number(offset));
    player.play().catch(() => {});
    $('player-card').scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  async function init() {
    if (!key) { $('auth-gate').classList.remove('hidden'); return; }
    try {
      const lessons = await N.api('/api/lecturer/lessons', { lecturerKey: key });
      $('report-shell').classList.remove('hidden');
      if (!lessons.length) {
        $('rep-title').textContent = 'אין שיעורים עדיין';
        return;
      }
      if (!lessonId || !lessons.some(l => l.id === lessonId)) {
        lessonId = lessons[0].id;
      }
      $('lesson-picker').innerHTML = lessons.map(l =>
        `<option value="${l.id}" ${l.id === lessonId ? 'selected' : ''}>${N.esc(l.title)} (${N.fmtDateTime(l.started_at)})</option>`
      ).join('');
      updateNav();
      await loadReport();
    } catch (err) {
      if (err.status === 401) $('auth-gate').classList.remove('hidden');
    }
  }

  $('lesson-picker').addEventListener('change', (e) => {
    lessonId = Number(e.target.value);
    updateNav();
    loadReport();
  });

  async function loadReport() {
    if (!lessonId) return;
    const rep = await N.api(`/api/lecturer/lessons/${lessonId}/report`, { lecturerKey: key });
    lastReport = rep;
    renderReport(rep);
    if (rep.status === 'processing') {
      clearTimeout(pollTimer);
      pollTimer = setTimeout(loadReport, 2000);
    }
  }

  function renderReport(rep) {
    $('rep-title').textContent = `דוח שיעור: ${rep.lesson.title}`;
    $('rep-meta').textContent = `${N.fmtDateTime(rep.lesson.started_at)} · ${rep.checked_in} נרשמו נוכחות`;

    const statusBadge = $('rep-status-badge');
    const statusMap = {
      none: ['טרם עובד', 'badge'],
      processing: ['מעבד ברקע...', 'badge badge-primary'],
      done: ['דוח מוכן', 'badge badge-success'],
      partial: ['חלקי (שגיאה בחלק מהשלבים)', 'badge badge-warn'],
    };
    const [stText, stCls] = statusMap[rep.status] || statusMap.none;
    statusBadge.textContent = stText;
    statusBadge.className = stCls;

    $('rep-err').classList.toggle('hidden', !rep.error);
    if (rep.error) $('rep-err').textContent = `פרטי שגיאה: ${rep.error}`;

    if (!$('rec-start').value) {
      $('rec-start').value = N.toLocalInput(rep.recording_started_at || rep.lesson.started_at);
    }

    // Player
    const playerCard = $('player-card');
    if (rep.has_recording) {
      playerCard.classList.remove('hidden');
      const expectedSrc = `/api/lecturer/lessons/${lessonId}/recording?key=${encodeURIComponent(key)}`;
      const player = $('rec-player');
      if (player.getAttribute('data-loaded-src') !== expectedSrc) {
        player.setAttribute('data-loaded-src', expectedSrc);
        player.src = expectedSrc;
      }
    } else {
      playerCard.classList.add('hidden');
    }

    // Summary
    $('rep-summary').textContent = rep.summary || (rep.has_transcript ? 'הסיכום אינו זמין.' : 'העלו הקלטה כדי לקבל תמלול וסיכום אוטומטי.');

    // Topics + focused summaries
    $('topics-suggested-badge').classList.toggle('hidden', !rep.topics_suggested);
    const topicNameById = {};
    (rep.topics || []).forEach(t => { topicNameById[t.id] = t.name; });
    (rep.lecturer_topics || []).forEach(t => { if (!topicNameById[t.id]) topicNameById[t.id] = t.name; });

    const renderTopicBlock = (t, extraLabel = '') => {
      const jumpBtn = (rep.has_recording && t.offset !== null)
        ? `<button type="button" class="btn btn-sm" data-seek="${t.offset}">קפוץ (${N.fmtOffset(t.offset)})</button>`
        : '';
      let summaryHtml = '';
      if (t.over_threshold || t.summary) {
        summaryHtml = `
          <div style="margin-top:8px;padding-top:8px;border-top:1px dashed var(--border)">
            <label class="small" style="margin-top:0">סיכום ממוקד לסטודנטים (חצה 30% אי־הבנה):</label>
            <textarea id="tsum-${t.id}" style="min-height:70px">${N.esc(t.summary || '')}</textarea>
            <div class="row" style="margin-top:6px">
              <button type="button" class="btn btn-sm btn-primary" data-pub-topic="${t.id}" data-pub-val="1">
                ${t.summary_published ? 'עדכן ופרסם ✓' : 'אשר ופרסם לסטודנטים'}
              </button>
              ${t.summary_published ? `<button type="button" class="btn btn-sm" data-pub-topic="${t.id}" data-pub-val="0">הסתר פרסום</button>` : ''}
            </div>
          </div>`;
      }
      return `<div style="padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px">
        <div class="between">
          <div>
            <strong>${N.esc(t.name)}</strong>
            ${extraLabel ? `<span class="badge" style="margin-right:6px">${N.esc(extraLabel)}</span>` : ''}
            ${t.over_threshold ? '<span class="badge badge-danger" style="margin-right:6px">מעל 30%</span>' : ''}
            <span class="small muted">(${N.pctText(t.confused_pct)})</span>
          </div>
          ${jumpBtn}
        </div>
        ${summaryHtml}
      </div>`;
    };

    const extraRealTopics = (rep.lecturer_topics || []).filter(t => t.over_threshold || t.summary);
    $('rep-topics').innerHTML =
      (rep.topics || []).map(t => renderTopicBlock(t)).join('') +
      extraRealTopics.map(t => renderTopicBlock(t, 'נושא מקורי')).join('');

    // Timeline & Peaks
    const tl = rep.timeline || [];
    $('timeline-bars').innerHTML = tl.map(p => {
      const h = Math.max(4, Math.round((p.any_pct || 0) * 130));
      const tName = topicNameById[p.topic_id] || '';
      const title = `דקה ${p.minute}: ${N.pctText(p.any_pct)} (${tName})`;
      return `<div class="tl-bar ${p.peak ? 'peak' : ''}" style="height:${h}px" title="${N.esc(title)}" ${p.offset !== null ? `data-seek="${p.offset}"` : ''}></div>`;
    }).join('');

    $('peaks-list').innerHTML = (rep.peaks || []).length
      ? rep.peaks.map(p => `
          <button type="button" class="btn btn-sm ${p.offset !== null && rep.has_recording ? 'btn-danger' : ''}" ${p.offset !== null ? `data-seek="${p.offset}"` : ''}>
            שיא בדקה ${p.minute} (${N.pctText(p.any_pct)}) · ${N.esc(topicNameById[p.topic_id] || '')}
            ${p.offset !== null && rep.has_recording ? `· ▶ ${N.fmtOffset(p.offset)}` : ''}
          </button>`).join('')
      : '<span class="small muted">לא זוהו רגעי שיא משמעותיים (≥ 15%).</span>';

    // Questions
    const qs = rep.questions || [];
    $('rep-questions').innerHTML = qs.length ? qs.map(q => {
      const tBadge = q.topic_id && topicNameById[q.topic_id]
        ? `<span class="badge" style="margin-right:6px">${N.esc(topicNameById[q.topic_id])}</span>`
        : '';
      if (q.answered_in_class) {
        return `<div style="padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px;background:var(--surface-2)">
          <div class="between"><div><strong>${N.esc(q.text)}</strong>${tBadge}</div><span class="badge badge-success">נענה בכיתה</span></div>
        </div>`;
      }
      const stLabels = { open: 'פתוח', draft: 'טיוטת AI', approved: 'אושר ופורסם', rejected: 'נדחה', next_lesson: 'לשיעור הבא' };
      const draftText = q.answer || q.draft || '';
      return `<div style="padding:12px;border:1px solid var(--border);border-radius:10px;margin-bottom:10px">
        <div class="between">
          <div>
            <strong>${N.esc(q.text)}</strong>
            ${tBadge}
            <span class="badge" style="margin-right:6px">${stLabels[q.status] || q.status}</span>
          </div>
          ${rep.has_recording && q.offset !== null ? `<button type="button" class="btn btn-sm" data-seek="${q.offset}">▶ ${N.fmtOffset(q.offset)}</button>` : ''}
        </div>
        <textarea id="qans-${q.id}" style="margin-top:8px" placeholder="כתבו או ערכו תשובה לפרסום...">${N.esc(draftText)}</textarea>
        <div class="row" style="margin-top:8px">
          <button type="button" class="btn btn-sm btn-success" data-q-act="approve" data-qid="${q.id}">אשר ופרסם</button>
          <button type="button" class="btn btn-sm btn-warn" data-q-act="next_lesson" data-qid="${q.id}">ענה בשיעור הבא</button>
          <button type="button" class="btn btn-sm btn-danger" data-q-act="reject" data-qid="${q.id}">דחה</button>
          <button type="button" class="btn btn-sm" data-q-act="reopen" data-qid="${q.id}">איפוס</button>
        </div>
      </div>`;
    }).join('') : '<p class="small muted">לא נשאלו שאלות בשיעור זה.</p>';

    // Polls & Comments
    const polls = rep.polls || [];
    $('rep-polls').innerHTML = polls.length ? polls.map(p => `
      <div style="padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px">
        <strong>${N.esc(p.question || 'סקר ללא כותרת')}</strong>
        ${p.rounds.map(r => `<div class="small muted" style="margin-top:4px">
          סבב ${r.round} (${r.total} משיבים):
          ${['A', 'B', 'C', 'D'].map(c => `${c}: ${r.counts[c].count}`).join(' · ')}
        </div>`).join('')}
      </div>`).join('') : '<p class="small muted">לא התקיימו סקרים.</p>';

    const comments = rep.comments || [];
    $('rep-comments').innerHTML = comments.length ? comments.map(c => `
      <div style="padding:8px 10px;border:1px solid var(--border);border-radius:8px;margin-bottom:6px">
        <div>${N.esc(c.text)}</div>
        <div class="small muted">${N.fmtTime(c.at)}</div>
      </div>`).join('') : '<p class="small muted">אין הערות.</p>';

    // Bind handlers
    document.querySelectorAll('[data-seek]').forEach(el => {
      el.addEventListener('click', () => seekTo(el.dataset.seek));
    });

    document.querySelectorAll('[data-pub-topic]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const tid = Number(btn.dataset.pubTopic);
        const pub = btn.dataset.pubVal === '1';
        const txt = $(`tsum-${tid}`).value;
        try {
          await N.api(`/api/lecturer/topics/${tid}/summary`, {
            lecturerKey: key,
            json: { published: pub, summary: txt },
          });
          await loadReport();
        } catch (err) { alert(err.message); }
      });
    });

    document.querySelectorAll('[data-q-act]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const qid = Number(btn.dataset.qid);
        const action = btn.dataset.qAct;
        const answer = $(`qans-${qid}`).value;
        try {
          await N.api(`/api/lecturer/questions/${qid}/review`, {
            lecturerKey: key,
            json: { action, answer: action === 'approve' ? answer : null },
          });
          await loadReport();
        } catch (err) { alert(err.message); }
      });
    });
  }

  $('rec-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!lessonId) return;
    const file = $('rec-file').files[0];
    const startSec = N.fromLocalInput($('rec-start').value);
    if (!file || !startSec) return;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('recording_started_at', String(startSec));
    $('rec-msg').textContent = 'מעלה קובץ...';
    try {
      await N.api(`/api/lecturer/lessons/${lessonId}/recording`, { lecturerKey: key, method: 'POST', body: fd });
      $('rec-msg').textContent = 'הועלה. המעבד רץ ברקע...';
      await loadReport();
    } catch (err) {
      $('rec-msg').textContent = `שגיאה: ${err.message}`;
    }
  });

  $('slides-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!lessonId) return;
    const file = $('slides-file').files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    $('slides-msg').textContent = 'מעלה מצגת...';
    try {
      const res = await N.api(`/api/lecturer/lessons/${lessonId}/slides`, { lecturerKey: key, method: 'POST', body: fd });
      $('slides-msg').textContent = `השקפים נשמרו (${res.text_chars} תווים חולצו).`;
      await loadReport();
    } catch (err) {
      $('slides-msg').textContent = `שגיאה: ${err.message}`;
    }
  });

  $('btn-reprocess').addEventListener('click', async () => {
    if (!lessonId) return;
    await N.api(`/api/lecturer/lessons/${lessonId}/report/process`, { lecturerKey: key, method: 'POST' });
    await loadReport();
  });

  init();
})();
