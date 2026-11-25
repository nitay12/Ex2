(() => {
  const N = window.Nochach;
  const $ = id => document.getElementById(id);

  let key = N.getLecturerKey();
  let lessonId = Number(new URLSearchParams(location.search).get('lesson')) || null;
  let lastReport = null;
  let pollTimer = null;
  let aiPanelAutoOpened = false;

  function showMsg(el, text, kind = 'info') {
    if (!el) return;
    if (!text) {
      el.className = 'small muted hidden';
      el.textContent = '';
      return;
    }
    const map = {
      info: 'alert alert-info small',
      success: 'alert alert-success small',
      warn: 'alert alert-warn small',
      danger: 'alert alert-danger small',
    };
    el.className = map[kind] || 'small muted';
    el.textContent = text;
  }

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

  function renderAIConfig(cfg) {
    const badges = [];
    badges.push(cfg.llm_configured
      ? `<span class="badge badge-success">LLM: פעיל ✓ (${N.esc(cfg.llm_model)})</span>`
      : `<span class="badge badge-danger">LLM: חסר מפתח API</span>`);
    badges.push(cfg.stt_configured
      ? `<span class="badge badge-success">תמלול: פעיל ✓</span>`
      : `<span class="badge badge-warn">תמלול: חסר מפתח</span>`);
    badges.push(cfg.ffmpeg_installed
      ? `<span class="badge badge-success">FFmpeg: מותקן ✓</span>`
      : `<span class="badge badge-warn" title="הריצו setup_windows_env.ps1 להתקנת FFmpeg להקלטות">FFmpeg: חסר להקלטות</span>`);
    $('ai-status-badges').innerHTML = badges.join('');

    $('ai-llm-hint').textContent = cfg.llm_key_hint ? `(שמור: ${cfg.llm_key_hint})` : '(לא הוגדר)';
    $('ai-stt-hint').textContent = cfg.stt_key_hint ? `(שמור: ${cfg.stt_key_hint})` : '(לא הוגדר)';
    if (!$('ai-llm-url').value) $('ai-llm-url').value = cfg.llm_base_url || '';
    if (!$('ai-llm-model').value) $('ai-llm-model').value = cfg.llm_model || '';
    if (!$('ai-stt-url').value) $('ai-stt-url').value = cfg.stt_base_url || '';
    if (!$('ai-stt-model').value) $('ai-stt-model').value = cfg.stt_model || '';

    if (!cfg.llm_configured && !aiPanelAutoOpened) {
      $('ai-config-card').open = true;
      aiPanelAutoOpened = true;
    }
  }

  async function loadAIConfig() {
    try {
      const cfg = await N.api('/api/lecturer/ai-config', { lecturerKey: key });
      renderAIConfig(cfg);
    } catch {
      // ignore if unauthorized before gate
    }
  }

  $('btn-preset-gemini').addEventListener('click', () => {
    $('ai-llm-url').value = 'https://generativelanguage.googleapis.com/v1beta/openai';
    $('ai-llm-model').value = 'gemini-2.5-flash';
    showMsg($('ai-config-msg'), 'הוגדרה תבנית Gemini — הדביקו את המפתח בשדה הראשון ולחצו שמור.', 'info');
  });

  $('btn-preset-openai').addEventListener('click', () => {
    $('ai-llm-url').value = 'https://api.openai.com/v1';
    $('ai-llm-model').value = 'gpt-4o-mini';
    $('ai-stt-url').value = 'https://api.openai.com/v1';
    $('ai-stt-model').value = 'whisper-1';
    if ($('ai-llm-key').value.trim() && !$('ai-stt-key').value.trim()) {
      $('ai-stt-key').value = $('ai-llm-key').value.trim();
    }
    showMsg($('ai-config-msg'), 'הוגדרה תבנית OpenAI — ניתן להשתמש באותו מפתח גם לסיכום וגם לתמלול.', 'info');
  });

  $('ai-config-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    showMsg($('ai-config-msg'), 'שומר ומפעיל מפתחות...', 'info');
    try {
      const cfg = await N.api('/api/lecturer/ai-config', {
        lecturerKey: key,
        json: {
          llm_api_key: $('ai-llm-key').value.trim() || null,
          llm_base_url: $('ai-llm-url').value.trim() || null,
          llm_model: $('ai-llm-model').value.trim() || null,
          stt_api_key: $('ai-stt-key').value.trim() || null,
          stt_base_url: $('ai-stt-url').value.trim() || null,
          stt_model: $('ai-stt-model').value.trim() || null,
        },
      });
      $('ai-llm-key').value = '';
      $('ai-stt-key').value = '';
      renderAIConfig(cfg);
      showMsg($('ai-config-msg'), 'המפתחות נשמרו והופעלו בהצלחה ✓ כעת ניתן לסכם מצגת או לעבד דוח!', 'success');
    } catch (err) {
      showMsg($('ai-config-msg'), `שגיאה: ${err.message}`, 'danger');
    }
  });

  async function refreshLessonPicker(preferredId = null) {
    const lessons = await N.api('/api/lecturer/lessons', { lecturerKey: key });
    if (!lessons.length) {
      lessonId = null;
      $('lesson-picker').innerHTML = '<option value="">אין שיעורים עדיין (ייווצר אוטומטית בהעלאה)</option>';
      $('rep-title').textContent = 'אין שיעורים עדיין — העלו מצגת כדי להתחיל';
      return [];
    }
    if (preferredId && lessons.some(l => l.id === preferredId)) {
      lessonId = preferredId;
    } else if (!lessonId || !lessons.some(l => l.id === lessonId)) {
      lessonId = lessons[0].id;
    }
    $('lesson-picker').innerHTML = lessons.map(l =>
      `<option value="${l.id}" ${l.id === lessonId ? 'selected' : ''}>${N.esc(l.title)} (${N.fmtDateTime(l.started_at)})</option>`
    ).join('');
    updateNav();
    return lessons;
  }

  async function ensureLessonId(fallbackTitle = 'שיעור חדש') {
    if (lessonId) return lessonId;
    const cleanTitle = String(fallbackTitle || 'שיעור חדש')
      .replace(/\.(pdf|pptx)$/i, '')
      .trim()
      .slice(0, 110) || 'שיעור חדש';
    const created = await N.api('/api/lecturer/lessons', {
      lecturerKey: key,
      json: { title: cleanTitle, expected_count: 35, duration_min: 90, topics: [] },
    });
    await N.api(`/api/lecturer/lessons/${created.id}/end`, { lecturerKey: key, method: 'POST' });
    await refreshLessonPicker(created.id);
    return created.id;
  }

  async function init() {
    if (!key) { $('auth-gate').classList.remove('hidden'); return; }
    try {
      $('report-shell').classList.remove('hidden');
      await loadAIConfig();
      const lessons = await refreshLessonPicker(lessonId);
      if (lessons.length) {
        await loadReport();
      }
    } catch (err) {
      if (err.status === 401) {
        $('auth-gate').classList.remove('hidden');
      } else {
        $('rep-err').classList.remove('hidden');
        $('rep-err').textContent = `שגיאה בטעינת הדף: ${err.message}`;
      }
    }
  }

  $('lesson-picker').addEventListener('change', (e) => {
    if (!e.target.value) return;
    lessonId = Number(e.target.value);
    showMsg($('slides-sum-msg'), '');
    showMsg($('slides-msg'), '');
    updateNav();
    loadReport();
  });

  async function loadReport() {
    if (!lessonId) return null;
    const rep = await N.api(`/api/lecturer/lessons/${lessonId}/report`, { lecturerKey: key });
    lastReport = rep;
    renderReport(rep);
    if (rep.status === 'processing') {
      clearTimeout(pollTimer);
      pollTimer = setTimeout(loadReport, 1500);
    }
    return rep;
  }

  function renderReport(rep) {
    $('rep-title').textContent = `דוח שיעור: ${rep.lesson.title}`;
    $('rep-meta').textContent = `${N.fmtDateTime(rep.lesson.started_at)} · ${rep.checked_in} נרשמו נוכחות`;

    const statusBadge = $('rep-status-badge');
    const statusMap = {
      none: ['טרם עובד', 'badge'],
      processing: ['מעבד ברקע...', 'badge badge-primary'],
      done: ['דוח מוכן ✓', 'badge badge-success'],
      partial: ['חלקי (ראו פירוט למטה)', 'badge badge-warn'],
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

    // Slides Summary
    const slidesBadge = $('slides-sum-badge');
    if (rep.has_slides) {
      slidesBadge.classList.remove('hidden');
      slidesBadge.textContent = rep.slides_summary_published
        ? `פורסם לסטודנטים ✓ (${rep.slides_chars} תווים בשקפים)`
        : `מצגת שמורה (${rep.slides_chars} תווים)`;
      slidesBadge.className = `badge ${rep.slides_summary_published ? 'badge-success' : 'badge-primary'}`;
    } else {
      slidesBadge.classList.add('hidden');
    }
    if (document.activeElement !== $('slides-summary-text')) {
      $('slides-summary-text').value = rep.slides_summary || '';
    }
    $('btn-pub-slides-sum').textContent = rep.slides_summary_published ? 'עדכן ופרסם ✓' : 'אשר ופרסם לסטודנטים';
    $('btn-unpub-slides-sum').classList.toggle('hidden', !rep.slides_summary_published);

    // Recording Summary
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
        btn.disabled = true;
        try {
          await N.api(`/api/lecturer/topics/${tid}/summary`, {
            lecturerKey: key,
            json: { published: pub, summary: txt },
          });
          await loadReport();
        } catch (err) {
          alert(err.message);
        } finally {
          btn.disabled = false;
        }
      });
    });

    document.querySelectorAll('[data-q-act]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const qid = Number(btn.dataset.qid);
        const action = btn.dataset.qAct;
        const answer = $(`qans-${qid}`).value;
        btn.disabled = true;
        try {
          await N.api(`/api/lecturer/questions/${qid}/review`, {
            lecturerKey: key,
            json: { action, answer: action === 'approve' ? answer : null },
          });
          await loadReport();
        } catch (err) {
          alert(err.message);
        } finally {
          btn.disabled = false;
        }
      });
    });
  }

  $('rec-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const file = $('rec-file').files[0];
    const startSec = N.fromLocalInput($('rec-start').value);
    if (!file || !startSec) {
      showMsg($('rec-msg'), 'נא לבחור קובץ הקלטה ומועד התחלה.', 'warn');
      return;
    }
    showMsg($('rec-msg'), 'מעלה קובץ הקלטה לשרת...', 'info');
    try {
      const lid = await ensureLessonId(file.name);
      const fd = new FormData();
      fd.append('file', file);
      fd.append('recording_started_at', String(startSec));
      await N.api(`/api/lecturer/lessons/${lid}/recording`, { lecturerKey: key, method: 'POST', body: fd });
      showMsg($('rec-msg'), 'ההקלטה הועלתה בהצלחה ✓ המעבד רץ כעת ברקע...', 'success');
      await loadReport();
    } catch (err) {
      showMsg($('rec-msg'), `שגיאה: ${err.message}`, 'danger');
    }
  });

  async function uploadSlidesIfSelected() {
    const file = $('slides-file').files[0];
    if (!file) return null;
    const lid = await ensureLessonId(file.name);
    const fd = new FormData();
    fd.append('file', file);
    showMsg($('slides-msg'), `מעלה את "${file.name}" ומחלץ טקסט מהשקפים...`, 'info');
    const res = await N.api(`/api/lecturer/lessons/${lid}/slides`, { lecturerKey: key, method: 'POST', body: fd });
    $('slides-file').value = '';
    return res;
  }

  $('slides-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!$('slides-file').files[0]) {
      showMsg($('slides-msg'), 'נא לבחור קודם קובץ מצגת (PDF או PPTX) להעלאה.', 'warn');
      return;
    }
    const submitBtn = $('slides-form').querySelector('button[type="submit"]');
    const origText = submitBtn ? submitBtn.textContent : '';
    if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = 'מעלה שקפים...'; }
    try {
      const res = await uploadSlidesIfSelected();
      showMsg(
        $('slides-msg'),
        `השקפים נשמרו בהצלחה (${res.text_chars} תווים חולצו) ✓ לחצו על "סכם מצגת ב-AI" להפקת סיכום אוטומטי.`,
        'success'
      );
      await loadReport();
    } catch (err) {
      showMsg($('slides-msg'), `שגיאה בהעלאת השקפים: ${err.message}`, 'danger');
    } finally {
      if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = origText; }
    }
  });

  $('btn-summarize-slides').addEventListener('click', async () => {
    const btn = $('btn-summarize-slides');
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'מסכם מצגת...';
    try {
      const selectedFile = $('slides-file').files[0];
      if (selectedFile) {
        await uploadSlidesIfSelected();
      } else if (!lessonId) {
        showMsg($('slides-msg'), 'נא לבחור תחילה קובץ מצגת (PDF או PPTX) ואז ללחוץ על "סכם מצגת ב-AI".', 'warn');
        return;
      }
      showMsg($('slides-msg'), 'מפיק סיכום מובנה של המצגת באמצעות בינה מלאכותית...', 'info');
      const res = await N.api(`/api/lecturer/lessons/${lessonId}/slides/summarize`, { lecturerKey: key, method: 'POST' });
      $('slides-summary-text').value = res.slides_summary || '';
      showMsg($('slides-msg'), 'סיכום המצגת הופק בהצלחה ✓ גללו למטה לקריאה, עריכה ופרסום לסטודנטים.', 'success');
      await loadReport();
      $('slides-summary-text').scrollIntoView({ behavior: 'smooth', block: 'center' });
    } catch (err) {
      showMsg($('slides-msg'), `שגיאה בסיכום המצגת: ${err.message}`, 'danger');
      if (String(err.message).includes('מפתח') || String(err.rawDetail || '').includes('NOCHACH_LLM_API_KEY')) {
        $('ai-config-card').open = true;
        $('ai-config-card').scrollIntoView({ behavior: 'smooth', block: 'center' });
        setTimeout(() => $('ai-llm-key').focus(), 250);
      }
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  });

  async function saveSlidesSummary(published) {
    if (!lessonId) {
      showMsg($('slides-sum-msg'), 'אין שיעור נבחר.', 'warn');
      return;
    }
    const summary = $('slides-summary-text').value;
    try {
      await N.api(`/api/lecturer/lessons/${lessonId}/slides/summary`, {
        lecturerKey: key,
        json: { published, summary },
      });
      showMsg($('slides-sum-msg'), published ? 'סיכום המצגת אושר ופורסם לסטודנטים ✓' : 'הפרסום הוסתר מהסטודנטים.', 'success');
      await loadReport();
    } catch (err) {
      showMsg($('slides-sum-msg'), `שגיאה: ${err.message}`, 'danger');
    }
  }

  $('btn-pub-slides-sum').addEventListener('click', () => saveSlidesSummary(true));
  $('btn-unpub-slides-sum').addEventListener('click', () => saveSlidesSummary(false));

  $('btn-reprocess').addEventListener('click', async () => {
    const btn = $('btn-reprocess');
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'מעבד דוח...';
    try {
      if ($('slides-file').files[0]) {
        await uploadSlidesIfSelected();
      } else if (!lessonId) {
        showMsg($('slides-msg'), 'אין עדיין שיעור לעיבוד — בחרו קובץ מצגת או הקלטה תחילה.', 'warn');
        return;
      }
      showMsg($('slides-msg'), 'מפעיל עיבוד דוח וסיכומים ברקע...', 'info');
      await N.api(`/api/lecturer/lessons/${lessonId}/report/process`, { lecturerKey: key, method: 'POST' });
      const rep = await loadReport();
      if (rep && rep.status === 'done') {
        showMsg($('slides-msg'), 'עיבוד הדוח הושלם בהצלחה ✓', 'success');
      } else if (rep && rep.status === 'partial') {
        showMsg($('slides-msg'), `הדוח עובד חלקית — ראו פירוט בהודעה הצהובה בראש העמוד.`, 'warn');
      } else {
        showMsg($('slides-msg'), 'הדוח מעובד כעת ברקע ויתעדכן אוטומטית בעוד מספר שניות...', 'info');
      }
    } catch (err) {
      showMsg($('slides-msg'), `שגיאה בעיבוד הדוח: ${err.message}`, 'danger');
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  });

  init();
})();
