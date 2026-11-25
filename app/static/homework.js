(() => {
  const N = window.Nochach;
  const $ = id => document.getElementById(id);

  let key = N.getLecturerKey();
  let selectedExId = null;
  let pollTimer = null;

  function updateNav() {
    $('nav-live').href = N.linkWithKey('/lecturer');
    $('nav-hw').href = N.linkWithKey('/lecturer/homework');
  }

  $('gate-key-btn').addEventListener('click', () => {
    const k = $('gate-key-in').value.trim();
    if (k) { N.setLecturerKey(k); key = k; $('auth-gate').classList.add('hidden'); init(); }
  });

  async function init() {
    updateNav();
    if (!key) { $('auth-gate').classList.remove('hidden'); return; }
    $('ex-deadline').value = N.toLocalInput(Date.now() / 1000 + 7 * 24 * 3600);
    try {
      await loadExercises();
      $('hw-shell').classList.remove('hidden');
    } catch (err) {
      if (err.status === 401) $('auth-gate').classList.remove('hidden');
    }
  }

  async function loadExercises() {
    const list = await N.api('/api/lecturer/exercises', { lecturerKey: key });
    const box = $('exercises-list');
    if (!list.length) {
      box.textContent = 'טרם נוצרו תרגילים.';
      $('ex-detail').classList.add('hidden');
      return;
    }
    if (!selectedExId || !list.some(x => x.id === selectedExId)) {
      selectedExId = list[0].id;
    }
    box.innerHTML = list.map(ex => `
      <div class="topic-item ${ex.id === selectedExId ? 'current' : ''}">
        <div>
          <strong>${N.esc(ex.title)}</strong>
          <div class="small muted">
            דדליין: ${N.fmtDateTime(ex.deadline)} · ${ex.submissions} הגשות ·
            בדיקה: ${N.esc(ex.review_status)}${ex.released ? ' · שוחרר לסטודנטים' : ''}
          </div>
        </div>
        <button type="button" class="btn btn-sm ${ex.id === selectedExId ? 'btn-primary' : ''}" data-open-ex="${ex.id}">פתח</button>
      </div>
    `).join('');
    box.querySelectorAll('[data-open-ex]').forEach(btn => {
      btn.addEventListener('click', () => {
        selectedExId = Number(btn.dataset.openEx);
        loadExercises();
      });
    });
    await loadExerciseDetail(selectedExId);
  }

  async function loadExerciseDetail(exId) {
    const ex = await N.api(`/api/lecturer/exercises/${exId}`, { lecturerKey: key });
    renderDetail(ex);
    if (ex.review_status === 'running') {
      clearTimeout(pollTimer);
      pollTimer = setTimeout(() => loadExerciseDetail(exId), 1800);
    }
  }

  function renderDetail(ex) {
    const wrap = $('ex-detail');
    wrap.classList.remove('hidden');

    const canStart = !ex.open && (ex.review_status === 'none' || ex.review_status === 'failed');
    const canRelease = ex.review_status === 'done';

    const ps = ex.peer_stats;
    const statsHtml = ps ? `
      <div class="card">
        <h3>סטטיסטיקת הכיתה והשוואת עמיתים</h3>
        <div class="row">
          <span class="badge badge-primary">ממוצע כיתתי: <strong>${N.esc(ps.class_average)}</strong></span>
          <span class="badge badge-success">ציון שיא: <strong>${N.esc(ps.highest_score)}</strong></span>
          <span class="badge">מינימום: <strong>${N.esc(ps.lowest_score)}</strong></span>
          <span class="badge">נבדקו: <strong>${N.esc(ps.total_reviewed)}</strong></span>
        </div>
      </div>` : '';

    const subsHtml = (ex.submissions || []).length ? ex.submissions.map(s => {
      const fileLink = N.linkWithKey(`/api/lecturer/submissions/${s.id}/file`);
      let revHtml = '<p class="small muted">טרם נבדק.</p>';
      if (s.review) {
        if (s.review.error) {
          revHtml = `<div class="alert alert-warn small">${N.esc(s.review.summary || s.review.error)}</div>
            <div class="row" style="margin-top:8px">
              <button type="button" class="btn btn-sm ${s.hidden ? 'btn-success' : 'btn-warn'}" data-hide-sub="${s.id}" data-hide-val="${s.hidden ? '0' : '1'}">
                ${s.hidden ? 'הצג לסטודנט' : 'הסתר מסטודנט'}
              </button>
            </div>`;
        } else {
          const cmpRows = (s.review.comparison_table || []).map(row => `
            <tr>
              <td><strong>${N.esc(row.aspect)}</strong></td>
              <td>${N.esc(row.student_solution)}</td>
              <td>${N.esc(row.class_average)}</td>
              <td>${N.esc(row.best_solution)}</td>
            </tr>`).join('');
          const cmpTableHtml = cmpRows ? `
            <div class="table-wrap" style="margin-top:8px">
              <table>
                <thead><tr><th>היבט</th><th>פתרון הסטודנט</th><th>ממוצע כיתתי</th><th>הפתרון הטוב בכיתה</th></tr></thead>
                <tbody>${cmpRows}</tbody>
              </table>
            </div>` : '';
          revHtml = `
            <div class="row" style="margin:8px 0">
              <span class="badge badge-primary">ציון: <strong>${N.esc(s.review.score ?? '—')}</strong> / 100</span>
              ${s.review.rank ? `<span class="badge">דירוג: <strong>${N.esc(s.review.rank)}</strong> מתוך ${N.esc(s.review.total_reviewed || '')}</span>` : ''}
            </div>
            <div class="grid-2">
              <div>
                <label class="small">ציון (0–100):</label>
                <input type="number" min="0" max="100" step="0.5" id="sub-score-${s.id}" value="${N.esc(s.review.score ?? '')}">
              </div>
            </div>
            <label class="small">סיכום כללי:</label>
            <textarea id="sub-sum-${s.id}" style="min-height:56px">${N.esc(s.review.summary || '')}</textarea>
            <label class="small">פסקת השוואה לממוצע ולפתרונות המובילים בכיתה:</label>
            <textarea id="sub-cmp-${s.id}" style="min-height:68px">${N.esc(s.review.peer_comparison_paragraph || '')}</textarea>
            ${cmpTableHtml}
            ${(s.review.criteria || []).map((c, ci) => `
              <div style="padding:8px;background:var(--surface-2);border-radius:8px;margin-top:8px">
                <div class="between">
                  <strong>${N.esc(c.criterion)}</strong>
                  <select id="sub-st-${s.id}-${ci}" style="width:auto">
                    <option value="met" ${c.status === 'met' ? 'selected' : ''}>עמד/ה בדרישה (met)</option>
                    <option value="partial" ${c.status === 'partial' ? 'selected' : ''}>חלקי (partial)</option>
                    <option value="missing" ${c.status === 'missing' ? 'selected' : ''}>חסר (missing)</option>
                  </select>
                </div>
                <label class="small">הערה:</label>
                <input type="text" id="sub-cmt-${s.id}-${ci}" value="${N.esc(c.comment || '')}">
                <label class="small">הצעה לשיפור:</label>
                <input type="text" id="sub-sug-${s.id}-${ci}" value="${N.esc(c.suggestion || '')}">
              </div>`).join('')}
            <div class="row" style="margin-top:8px">
              <button type="button" class="btn btn-sm btn-primary" data-save-sub="${s.id}">שמור עריכה</button>
              <button type="button" class="btn btn-sm ${s.hidden ? 'btn-success' : 'btn-warn'}" data-hide-sub="${s.id}" data-hide-val="${s.hidden ? '0' : '1'}">
                ${s.hidden ? 'הצג לסטודנט' : 'הסתר מסטודנט'}
              </button>
            </div>`;
        }
      }
      return `<div class="card">
        <div class="between">
          <div>
            <strong>${N.esc(s.name)}</strong> (${N.esc(s.student_id)})
            ${s.edited ? '<span class="badge badge-primary">נערך</span>' : ''}
            ${s.hidden ? '<span class="badge badge-danger">מוסתר מסטודנט</span>' : ''}
          </div>
          <div class="row">
            <span class="small muted">${N.fmtDateTime(s.uploaded_at)}</span>
            <a class="btn btn-sm" target="_blank" rel="noopener" href="${fileLink}">פתח הגשה</a>
          </div>
        </div>
        ${revHtml}
      </div>`;
    }).join('') : '<div class="card muted small">לא התקבלו הגשות עדיין.</div>';

    wrap.innerHTML = `
      <div class="card">
        <div class="between">
          <div>
            <h2 style="margin:0">${N.esc(ex.title)}</h2>
            <div class="small muted">התקבלו ${ex.submission_count} הגשות · סטטוס בדיקה: <strong>${N.esc(ex.review_status)}</strong></div>
          </div>
          <div class="row">
            <button type="button" id="btn-run-review" class="btn btn-primary" ${canStart ? '' : 'disabled'}>
              ${ex.open ? 'הבדיקה תיפתח לאחר הדדליין' : 'התחל בדיקת AI (אנונימית + OCR)'}
            </button>
            <button type="button" id="btn-release" class="btn ${ex.released ? '' : 'btn-success'}" ${canRelease ? '' : 'disabled'}>
              ${ex.released ? 'בטל שחרור' : 'שחרר משוב וציונים לסטודנטים'}
            </button>
          </div>
        </div>
        ${ex.review_error ? `<div class="alert alert-warn small" style="margin-top:8px">${N.esc(ex.review_error)}</div>` : ''}
      </div>
      ${statsHtml}
      <h3>סקירת כל ההגשות</h3>
      ${subsHtml}
    `;

    $('btn-run-review').addEventListener('click', async () => {
      try {
        await N.api(`/api/lecturer/exercises/${ex.id}/review`, { lecturerKey: key, method: 'POST' });
        await loadExerciseDetail(ex.id);
      } catch (err) { alert(err.message); }
    });

    $('btn-release').addEventListener('click', async () => {
      try {
        await N.api(`/api/lecturer/exercises/${ex.id}/release`, {
          lecturerKey: key,
          json: { released: !ex.released },
        });
        await loadExercises();
      } catch (err) { alert(err.message); }
    });

    wrap.querySelectorAll('[data-save-sub]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const sid = Number(btn.dataset.saveSub);
        const sub = ex.submissions.find(x => x.id === sid);
        const criteria = (sub.review.criteria || []).map((c, ci) => ({
          criterion: c.criterion,
          status: $(`sub-st-${sid}-${ci}`).value,
          comment: $(`sub-cmt-${sid}-${ci}`).value,
          suggestion: $(`sub-sug-${sid}-${ci}`).value,
        }));
        const scoreVal = Number($(`sub-score-${sid}`).value);
        btn.disabled = true;
        try {
          await N.api(`/api/lecturer/submissions/${sid}/review`, {
            lecturerKey: key,
            method: 'PUT',
            json: {
              review: {
                score: Number.isFinite(scoreVal) ? scoreVal : sub.review.score,
                summary: $(`sub-sum-${sid}`).value,
                peer_comparison_paragraph: $(`sub-cmp-${sid}`).value,
                comparison_table: sub.review.comparison_table || [],
                criteria,
              },
            },
          });
          await loadExerciseDetail(ex.id);
        } catch (err) {
          alert(err.message);
        } finally {
          btn.disabled = false;
        }
      });
    });

    wrap.querySelectorAll('[data-hide-sub]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const sid = Number(btn.dataset.hideSub);
        const hidden = btn.dataset.hideVal === '1';
        btn.disabled = true;
        try {
          await N.api(`/api/lecturer/submissions/${sid}/review`, {
            lecturerKey: key,
            method: 'PUT',
            json: { hidden },
          });
          await loadExerciseDetail(ex.id);
        } catch (err) {
          alert(err.message);
        } finally {
          btn.disabled = false;
        }
      });
    });
  }

  $('create-ex-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const msg = $('create-ex-msg');
    const deadline = N.fromLocalInput($('ex-deadline').value);
    if (!deadline) { msg.textContent = 'תאריך יעד לא תקין'; return; }
    const fd = new FormData();
    fd.append('title', $('ex-title').value.trim());
    fd.append('requirements', $('ex-req').value);
    fd.append('criteria', $('ex-criteria').value);
    fd.append('deadline', String(deadline));
    fd.append('solution_text', $('ex-sol-text').value);
    const file = $('ex-sol-file').files[0];
    if (file) fd.append('solution_file', file);
    msg.textContent = 'שומר...';
    try {
      const created = await N.api('/api/lecturer/exercises', { lecturerKey: key, method: 'POST', body: fd });
      selectedExId = created.id;
      $('create-ex-form').reset();
      $('ex-deadline').value = N.toLocalInput(Date.now() / 1000 + 7 * 24 * 3600);
      msg.textContent = 'התרגיל נוצר ✓';
      await loadExercises();
    } catch (err) {
      msg.textContent = `שגיאה: ${err.message}`;
    }
  });

  init();
})();
