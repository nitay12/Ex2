"""Record a narrated-by-captions video of the whole Nochach app.

Usage (from the repo root, in a venv with the app requirements + playwright):
    python docs/demo/record_demo.py
Then convert: ffmpeg -i docs/demo/nochach-demo.webm -c:v libx264 -pix_fmt yuv420p docs/demo/nochach-demo.mp4

Starts its own server on a fresh data dir, drives a "director" page
(lecturer screen left, student phone right, captions bottom) with
Playwright + installed Chrome, and saves a WebM. Prints scene timings.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SCRATCH = Path(tempfile.gettempdir()) / "nochach-demo"
APP = Path(__file__).resolve().parents[2]
DATA = SCRATCH / "demo-data"
OUT = APP / "docs" / "demo"
PORT = 47300
BASE = f"http://localhost:{PORT}"
ALT = f"http://127.0.0.1:{PORT}"       # second "phone": different origin = separate storage
KEY = "demo-lecturer-key-local"
W, H = 1440, 810

DIRECTOR = """<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<style>
 *{box-sizing:border-box} body{margin:0;background:#0f172a;font-family:'Segoe UI',Arial,sans-serif;color:#e2e8f0;overflow:hidden}
 #top{height:46px;display:flex;align-items:center;justify-content:space-between;padding:0 22px;background:#111c33;border-bottom:1px solid #1e293b}
 #brand{font-weight:800;font-size:20px} #brand span{color:#38bdf8}
 #step{font-size:16px;color:#94a3b8}
 #stage{display:flex;gap:18px;padding:14px 22px 0;height:654px}
 .pane{display:flex;flex-direction:column;gap:6px}
 .label{font-size:13px;color:#94a3b8;letter-spacing:.3px}
 #lec{width:1000px;height:630px;border:0;border-radius:12px;background:#fff}
 .phone{width:372px;height:630px;border:10px solid #020617;border-radius:34px;overflow:hidden;background:#fff;box-shadow:0 0 0 2px #334155}
 #stu{width:352px;height:610px;border:0}
 #cap{position:absolute;left:22px;right:22px;bottom:14px;height:82px;background:#111c33;border:1px solid #1e293b;border-radius:14px;
      display:flex;align-items:center;padding:0 24px;font-size:24px;line-height:1.35;transition:opacity .35s}
 #card{position:absolute;inset:0;background:#0f172a;display:flex;align-items:center;justify-content:center;flex-direction:column;
       opacity:0;pointer-events:none;transition:opacity .5s;padding:40px;text-align:center}
 #card.on{opacity:1}
 #card h1{font-size:64px;margin:0 0 10px} #card h1 span{color:#38bdf8} #card p{font-size:26px;color:#cbd5e1;margin:6px 0}
 .arch{display:grid;grid-template-columns:1fr 70px 1.1fr 70px 1fr;align-items:center;gap:0;width:1250px;margin-top:20px;direction:ltr}
 .col{display:flex;flex-direction:column;gap:12px}
 .box{background:#1e293b;border:1px solid #334155;border-radius:12px;padding:12px 14px;font-size:20px;direction:rtl}
 .box b{color:#38bdf8} .box small{display:block;color:#94a3b8;font-size:15px;margin-top:3px}
 .arrow{text-align:center;color:#64748b;font-size:34px}
 .core{background:#0b3b5c;border-color:#38bdf8}
 .chips{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;margin-top:22px;max-width:1200px}
 .chip{background:#1e293b;border:1px solid #334155;border-radius:999px;padding:8px 16px;font-size:20px}
</style></head><body>
<div id="top"><div id="brand">נוכח <span>·</span> דמו מערכת</div><div id="step"></div></div>
<div id="stage">
  <div class="pane"><div class="label" id="lec-label">מסך המרצה</div><iframe id="lec" name="lec" allow="microphone; autoplay"></iframe></div>
  <div class="pane"><div class="label" id="stu-label">טלפון סטודנט</div><div class="phone"><iframe id="stu" name="stu" allow="microphone; autoplay"></iframe></div></div>
</div>
<div id="cap"></div>
<div id="card"></div>
</body></html>"""

ARCH = """
<h1 style="font-size:46px">ארכיטקטורה</h1>
<div class="arch">
  <div class="col">
    <div class="box"><b>דפדפן המרצה</b><small>לוח בקרה · משדר אולטרסוני (Web Audio)</small></div>
    <div class="box"><b>טלפון הסטודנט</b><small>מאזין ומפענח MFSK · PWA, הערות אופליין</small></div>
    <div class="box"><b>מסך המקרן</b><small>QR מתחלף · תוצאות סקר בלבד</small></div>
  </div>
  <div class="arrow">⇄<div style="font-size:14px">HTTPS<br>JSON</div></div>
  <div class="col">
    <div class="box core"><b>FastAPI (Python)</b><small>נתבים: שיעורים · נוכחות · השתתפות · דוח · מטלות · ייצוא · מקרן</small></div>
    <div class="box"><b>TOTP</b><small>HMAC-SHA1 · 6 ספרות · מתחלף כל 30 ש'</small></div>
    <div class="box"><b>SQLite (WAL)</b><small>שיעורים, נוכחות, סקרים, שאלות, מטלות</small></div>
  </div>
  <div class="arrow">⇄<div style="font-size:14px">Protocol<br>מתאמים</div></div>
  <div class="col">
    <div class="box"><b>LLM</b><small>קיבוץ שאלות · סיכומים · בדיקת מטלות</small></div>
    <div class="box"><b>Whisper STT + FFmpeg</b><small>תמלול הקלטת השיעור</small></div>
    <div class="box"><b>YOLO · Tesseract OCR</b><small>ספירת אנשים · טקסט מסריקות</small></div>
  </div>
</div>
<p style="margin-top:26px;font-size:22px">כל שירות חיצוני מאחורי ממשק → בבדיקות מוחלף ב-Fake, ובלי מפתח המערכת עובדת בלי AI</p>
"""

SOUND_LOOPBACK = """async (key) => {
  const M = window.NochachModem;
  const ctx = new AudioContext(); const dest = ctx.createMediaStreamDestination();
  const tx = new M.AcousticTransmitter(); tx.ctx = ctx; tx.master = ctx.createGain();
  tx.master.gain.value = 0.45; tx.master.connect(dest);
  const noise = ctx.createBufferSource(); const buf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
  const d = buf.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * 0.02;
  noise.buffer = buf; noise.loop = true; noise.connect(dest); noise.start();
  const sync = async () => { const b = await (await fetch('/api/lecturer/broadcast', {headers: {'X-Lecturer-Key': key}})).json();
    if (b.active) { if (!tx.active) tx.start(b.code, b.band); else tx.update(b.code, b.band); } };
  await sync(); window.__sync = setInterval(sync, 1000); window.__tx = tx;
  navigator.mediaDevices.getUserMedia = async () => dest.stream;
}"""

timeline = []
T0 = None


def main():
    global T0
    if DATA.exists():
        shutil.rmtree(DATA)
    DATA.mkdir(parents=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("page@*.webm"):
        f.unlink()
    env = dict(os.environ, NOCHACH_DATA_DIR=str(DATA), NOCHACH_LECTURER_KEY=KEY, NOCHACH_PUBLIC_URL=ALT)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.server:app", "--port", str(PORT)],
        cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{BASE}/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True,
                                        args=["--autoplay-policy=no-user-gesture-required"])
            context = browser.new_context(viewport={"width": W, "height": H}, locale="he-IL",
                                          record_video_dir=str(OUT), record_video_size={"width": W, "height": H})
            page = context.new_page()
            page.on("dialog", lambda d: d.accept())
            page.route(f"{BASE}/__director", lambda r: r.fulfill(body=DIRECTOR, content_type="text/html; charset=utf-8"))
            page.goto(f"{BASE}/__director")
            T0 = time.time()
            run(page)
            page.wait_for_timeout(800)
            video = page.video.path()
            context.close()
            browser.close()
        final = OUT / "nochach-demo.webm"
        Path(video).replace(final)
        print("VIDEO", final)
        print("TIMELINE", json.dumps(timeline, ensure_ascii=False))
    finally:
        server.terminate()


# ---------- helpers ----------
def mark(label):
    timeline.append({"t": round(time.time() - T0, 1), "scene": label})
    print(f"[{time.time() - T0:6.1f}s] {label}", flush=True)


def cap(page, text, step=None):
    page.evaluate("([t,s]) => { const c=document.getElementById('cap'); c.style.opacity=0;"
                  " setTimeout(()=>{c.textContent=t; c.style.opacity=1;},300); if(s!==null) document.getElementById('step').textContent=s; }",
                  [text, step])
    page.wait_for_timeout(400)


def card(page, html, secs):
    page.evaluate("h => { const c=document.getElementById('card'); c.innerHTML=h; c.classList.add('on'); }", html)
    page.wait_for_timeout(int(secs * 1000))
    page.evaluate("() => document.getElementById('card').classList.remove('on')")
    page.wait_for_timeout(500)


def labels(page, lec, stu):
    page.evaluate("([a,b]) => { document.getElementById('lec-label').textContent=a; document.getElementById('stu-label').textContent=b; }", [lec, stu])


def nav(page, name, url, wait=1500):
    try:
        page.frame(name=name).goto(url)
    except Exception:
        # frame.goto can lose an iframe that swaps origin; set src from the parent instead.
        page.evaluate("([n,u]) => { document.getElementById(n).src = u; }", [name, url])
        page.wait_for_timeout(1500)
    page.wait_for_timeout(wait)


def fr(page, name):
    return page.frame(name=name)


def hi_click(frame, selector, pause=700):
    el = frame.locator(selector).first
    el.scroll_into_view_if_needed()
    el.evaluate("e => { e.style.outline='4px solid #f59e0b'; e.style.outlineOffset='2px'; }")
    frame.page.wait_for_timeout(pause)
    el.click()
    try:
        el.evaluate("e => { e.style.outline=''; }")
    except Exception:
        pass


def type_in(frame, selector, text, delay=35):
    el = frame.locator(selector).first
    el.scroll_into_view_if_needed()
    el.fill("")
    el.type(text, delay=delay)


def scroll(frame, y, smooth=True):
    frame.evaluate(f"window.scrollTo({{top:{y},behavior:'{'smooth' if smooth else 'auto'}'}})")
    frame.page.wait_for_timeout(900)


def to_heading(frame, text):
    """Smooth-scroll so the heading with this text sits near the top of the frame."""
    frame.evaluate("""t => { const h=[...document.querySelectorAll('h1,h2,h3')].find(e=>e.textContent.trim().startsWith(t));
        if (h) window.scrollTo({top: h.getBoundingClientRect().top + window.scrollY - 12, behavior: 'smooth'}); }""", text)
    frame.page.wait_for_timeout(1000)


def lec_tab(page, tab):
    hi_click(fr(page, "lec"), f"[data-lec-tab='{tab}']", 500)
    page.wait_for_timeout(700)


def wait_text(frame, text, timeout=25000):
    frame.wait_for_function("t => document.body.innerText.includes(t)", arg=text, timeout=timeout)


# ---------- the demo ----------
def run(page):
    lec_url = f"{BASE}/lecturer?key={KEY}"
    mark("פתיחה")
    card(page, "<h1>נוכח <span>·</span> Present</h1><p>כלי הוראה מבוסס דפדפן – בלי התקנה</p>"
               "<p style='color:#94a3b8;margin-top:24px'>נוכחות בצליל · השתתפות אנונימית · סקרים · דוח שיעור · בדיקת מטלות</p>", 5)
    mark("ארכיטקטורה")
    card(page, ARCH, 12)

    # 1. start lesson
    mark("התחלת שיעור")
    nav(page, "lec", lec_url)
    nav(page, "stu", f"{BASE}/")
    cap(page, "המרצה פותח את הקישור הפרטי שלו, ממלא כותרת ונושאים, ומתחיל שיעור.", "שלב 1 מתוך 7 · התחלת שיעור")
    L = fr(page, "lec")
    type_in(L, "#f-title", "שיעור 5 – עצי חיפוש בינאריים")
    type_in(L, "#f-expected", "30", 60)
    type_in(L, "#f-topics", "מבוא\nחיפוש והכנסה\nאיזון עצים", 30)
    page.wait_for_timeout(500)
    hi_click(L, "#start-lesson-form button[type=submit]")
    page.wait_for_timeout(2500)
    cap(page, "השידור מתחיל מיד: הלפטופ משדר קוד TOTP בן 6 ספרות בצליל של כ-18 kHz. הקוד עצמו לא מוצג לאף אחד.")
    page.wait_for_timeout(4000)

    # 2. sound check-in
    mark("נוכחות בצליל")
    S = fr(page, "stu")
    cap(page, "הסטודנט פותח קישור בטלפון ושומר ת״ז ושם – פעם אחת בלבד.", "שלב 2 מתוך 7 · נוכחות בצליל")
    type_in(S, "#setup-id", "204600019", 60)
    type_in(S, "#setup-name", "נועה כהן", 60)
    hi_click(S, "#setup-form button[type=submit]")
    page.wait_for_timeout(1500)
    S.evaluate(SOUND_LOOPBACK, KEY)
    cap(page, "לוחץ \"אני כאן\" – הטלפון מאזין ומפענח את הקוד. (בסרטון הצליל מוזן ישירות לדפדפן; בכיתה – רמקול ומיקרופון.)")
    hi_click(S, "#btn-im-here")
    wait_text(S, "נוכחותך נרשמה")
    page.wait_for_timeout(1500)
    S.evaluate("() => { clearInterval(window.__sync); window.__tx && window.__tx.stop(); }")
    lec_tab(page, "attendance")
    scroll(L, 380)
    cap(page, "אצל המרצה: המונה עלה, ובגיליון מופיעה שורה עם \"זיהוי קולי\" ועוצמת האות שנקלטה.")
    page.wait_for_timeout(4500)
    scroll(L, 0)

    # 3. QR fallback
    mark("QR גיבוי")
    cap(page, "טלפון בלי מיקרופון? המרצה מציג QR במקרן. הוא מתחלף כל 10 שניות – צילום שנשלח לחבר בבית פג מהר.", "שלב 3 מתוך 7 · QR כגיבוי")
    hi_click(L, "#btn-toggle-qr")
    page.wait_for_timeout(1200)
    labels(page, "מסך המקרן (לכיתה)", "טלפון של סטודנט אחר")
    nav(page, "lec", f"{BASE}/projector?key={KEY}", 2500)
    qr_url = page.evaluate("async k => (await (await fetch('/api/projector/state',{headers:{'X-Lecturer-Key':k}})).json()).qr.url", KEY)
    page.wait_for_timeout(2500)
    nav(page, "stu", qr_url, 2000)
    S = fr(page, "stu")
    cap(page, "הסטודנט סורק, מקבל אישור שהקוד נקלט, ממלא פרטים – ונרשם. רישום כזה מסומן QR.")
    type_in(S, "#setup-id", "204600027", 60)
    type_in(S, "#setup-name", "אורי לוי", 60)
    hi_click(S, "#setup-form button[type=submit]")
    wait_text(S, "נוכחותך נרשמה")
    page.wait_for_timeout(2000)
    labels(page, "מסך המרצה", "טלפון סטודנט")
    nav(page, "lec", lec_url, 2000)
    L = fr(page, "lec")
    hi_click(L, "#btn-toggle-qr")
    lec_tab(page, "attendance")
    scroll(L, 380)
    cap(page, "שני הרישומים בגיליון: אחד בצליל ואחד ב-QR. רישום חשוד מקבל דגל למרצה – אבל אף פעם לא נדחה.")
    page.wait_for_timeout(5000)
    scroll(L, 0)

    # 4. reactions + questions
    mark("תגובות ושאלות")
    cap(page, "מאותו טלפון: \"לא הבנתי\", \"לאט יותר\", \"דוגמה\" – בעילום שם, עם טוקן אקראי ולא ת״ז.", "שלב 4 מתוך 7 · השתתפות בזמן אמת")
    hi_click(S, "button:has-text('לא הבנתי')")
    page.wait_for_timeout(800)
    hi_click(S, "button:has-text('לא הבנתי נושא זה')")
    page.wait_for_timeout(1000)
    lec_tab(page, "understanding")
    page.wait_for_timeout(1500)
    cap(page, "המרצה רואה את התחושה בדקה האחרונה. מעל 30% שמסמנים קושי בנושא – התראה לחזור עליו.")
    page.wait_for_timeout(4500)
    hi_click(S, "[data-stu-tab='ask']")
    type_in(S, "#question-text", "למה חיפוש בעץ לא מאוזן יכול להיות O(n)?", 30)
    hi_click(S, "#question-form button[type=submit]")
    page.wait_for_timeout(1500)
    lec_tab(page, "qa")
    cap(page, "שאלות אנונימיות גלויות רק למרצה. מודל השפה מקבץ שאלות דומות, והמרצה מסמן \"נענה בכיתה\".")
    page.wait_for_timeout(4500)

    # 5. poll
    mark("סקר")
    lec_tab(page, "polls")
    cap(page, "סקר מהיר: המרצה כותב שאלה ותשובות A–D ופותח. הסקר קופץ מיד בטלפונים.", "שלב 5 מתוך 7 · סקר מהיר")
    type_in(L, "#poll-q-input", "מה סיבוכיות החיפוש בעץ מאוזן?", 30)
    type_in(L, "#poll-opt-A", "O(n)", 50)
    type_in(L, "#poll-opt-B", "O(log n)", 50)
    type_in(L, "#poll-opt-C", "O(1)", 50)
    hi_click(L, "#btn-open-poll")
    page.wait_for_timeout(1000)
    hi_click(S, "[data-tab='live']", 300)
    wait_text(S, "מה סיבוכיות החיפוש")
    page.wait_for_timeout(1000)
    S.locator("#poll-choices button").nth(1).scroll_into_view_if_needed()
    hi_click(S, "#poll-choices button >> nth=1")
    page.wait_for_timeout(600)
    cap(page, "הסטודנט בוחר תשובה ורמת ביטחון – כך המרצה רואה אם הכיתה יודעת או מנחשת.")
    hi_click(S, ".conf-btn >> nth=1")
    page.wait_for_timeout(2500)
    hi_click(L, "#btn-close-poll")
    page.wait_for_timeout(800)
    hi_click(L, "#btn-reveal-poll")
    page.wait_for_timeout(1000)
    labels(page, "מסך המקרן (לכיתה)", "טלפון סטודנט")
    nav(page, "lec", f"{BASE}/projector?key={KEY}", 1500)
    cap(page, "\"חשוף תוצאות\" – התוצאות מופיעות על המקרן ובטלפונים. \"שאל שוב\" פותח סבב שני להשוואה.")
    page.wait_for_timeout(5000)
    labels(page, "מסך המרצה", "טלפון סטודנט")
    nav(page, "lec", lec_url, 1500)
    L = fr(page, "lec")

    # 6. end lesson + report
    mark("סיום ודוח")
    cap(page, "בסוף השיעור: \"סיים שיעור\" – והמרצה עובר לדוח השיעור.", "שלב 6 מתוך 7 · דוח שיעור")
    hi_click(L, "#btn-end-lesson")
    page.wait_for_timeout(3000)
    L = fr(page, "lec")
    cap(page, "המרצה מעלה הקלטה ומצגת: FFmpeg מחלץ שמע, Whisper מתמלל, ומודל השפה מסכם לפי נושאים.")
    page.wait_for_timeout(4000)
    # seed the full demo data to show a complete AI report
    nav(page, "lec", lec_url, 1500)
    L = fr(page, "lec")
    cap(page, "כדי להראות דוח מלא – טוענים נתוני הדגמה: שיעור קודם עם הקלטה מתומללת, ושיעור חי עם 28 מתוך 35 סטודנטים.")
    hi_click(L, "#btn-seed-demo")
    page.wait_for_timeout(3500)
    lessons = page.evaluate("async k => await (await fetch('/api/lecturer/lessons',{headers:{'X-Lecturer-Key':k}})).json()", KEY)
    past = next((x for x in lessons if "דוח מלא" in x["title"]), lessons[0])
    L = fr(page, "lec")
    lec_tab(page, "attendance")
    cap(page, "השיעור החי מנתוני ההדגמה: נוכחות מול רשימת הכיתה, מי חסר, דגלים, וייצוא לאקסל.")
    page.wait_for_timeout(2000)
    scroll(L, 400)
    page.wait_for_timeout(2500)
    scroll(L, 0)
    lec_tab(page, "understanding")
    page.wait_for_timeout(3500)
    mark("דוח מלא")
    nav(page, "lec", f"{BASE}/lecturer/report?key={KEY}&lesson={past['id']}", 2500)
    L = fr(page, "lec")
    cap(page, "דוח השיעור הקודם: סיכום AI של המצגת ושל ההקלטה המתומללת.")
    to_heading(L, "סיכום המצגת (AI)")
    page.wait_for_timeout(2500)
    to_heading(L, "סיכום ההקלטה (AI)")
    page.wait_for_timeout(2500)
    cap(page, "לכל נושא שעבר 30% אי-הבנה – סיכום ממוקד לסטודנטים, שמתפרסם רק אחרי אישור המרצה.")
    to_heading(L, "נושאים וסיכומים ממוקדים")
    page.wait_for_timeout(3500)
    cap(page, "ציר זמן: כל עמודה היא דקה – כמה סטודנטים לחצו \"לא הבנתי\". לחיצה על שיא קופצת לרגע בהקלטה.")
    to_heading(L, "ציר זמן תגובות הכיתה ורגעי שיא")
    page.wait_for_timeout(4000)
    cap(page, "שאלות שלא נענו מקבלות טיוטת תשובה. המרצה מאשר, עורך או דוחה – כלום לא מגיע לסטודנטים בלי אישור.")
    to_heading(L, "שאלות שנשאלו בשיעור וטיוטות תשובה")
    page.wait_for_timeout(4500)
    cap(page, "ובסוף: תוצאות כל סבבי הסקרים והערות אנונימיות מהסטודנטים.")
    to_heading(L, "תוצאות סקרים")
    page.wait_for_timeout(3500)

    # 7. homework
    mark("מטלות")
    nav(page, "lec", f"{BASE}/lecturer/homework?key={KEY}", 2500)
    L = fr(page, "lec")
    cap(page, "מטלות בית: המרצה מגדיר דרישות וקריטריונים. סטודנטים מעלים PDF או תמונה – OCR מחלץ טקסט גם מסריקה.", "שלב 7 מתוך 7 · בדיקת מטלות")
    page.wait_for_timeout(3500)
    cap(page, "אחרי הדדליין: שמות מוסרים, מודל השפה נותן משוב לפי כל קריטריון בהשוואה לכיתה, והמרצה עורך ומשחרר.")
    for y in (500, 1000, 1500, 2000):
        scroll(L, y)
        page.wait_for_timeout(1800)
    nav(page, "stu", f"{BASE}/", 1500)
    S = fr(page, "stu")
    try:
        hi_click(S, "[data-tab='lessons']", 400)
        page.wait_for_timeout(2500)
        cap(page, "בטלפון הסטודנט: סיכומי שיעורים שהמרצה אישר, ומשוב על מטלות אחרי שחרור.")
        page.wait_for_timeout(3500)
    except Exception as e:
        print("student lessons tab skipped:", e)

    mark("סיום")
    card(page, "<h1 style='font-size:52px'>נוכח <span>·</span> טכנולוגיות ובדיקות</h1>"
               "<div class='chips'><span class='chip'>FastAPI · Python</span><span class='chip'>SQLite (WAL)</span>"
               "<span class='chip'>Vanilla JS · RTL</span><span class='chip'>Web Audio MFSK</span><span class='chip'>TOTP</span>"
               "<span class='chip'>LLM (Gemini / OpenAI)</span><span class='chip'>Whisper</span><span class='chip'>FFmpeg</span>"
               "<span class='chip'>YOLOv8</span><span class='chip'>Tesseract OCR</span><span class='chip'>PWA + IndexedDB</span></div>"
               "<p style='margin-top:30px'>pytest מול ה-API האמיתי · שעון מזויף · SQLite טרי · Fake ל-LLM, תמלול ו-YOLO</p>"
               "<p>מסמנים, לא דוחים · אנונימיות עם טוקן לשיעור · KISS – בלי חשבונות</p>", 9)


if __name__ == "__main__":
    sys.exit(main())
