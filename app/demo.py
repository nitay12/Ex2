"""One-click classroom demo seeder for showcasing all Nochach features in a 10-minute presentation."""
from __future__ import annotations

import secrets

from .context import Ctx, dumps, new_token

DEMO_STUDENTS = [
    "נועה כהן", "אורי לוי", "מאיה מזרחי", "עידו פרץ", "תמר ביטון",
    "יונתן דהן", "שירה אברהם", "איתי פרידמן", "רוני מלכה", "דניאל אזולאי",
    "יעל כץ", "עומר יוסף", "נגה חדד", "גיא גבאי", "ליאור בן דוד",
    "עדי שפירא", "תומר אוחיון", "מיכל סויסה", "אלון רוזנברג", "שני אלבז",
    "רועי מור", "הילה קליין", "נדב נחמיאס", "גל שטרן", "יובל אשכנזי",
    "טל גולן", "אביב ברק", "שחר סגל", "רתם צור", "אופיר הררי",
    "ניצן פלד", "עמית שרון", "לירון מעוז", "בר שלו", "קרן ארד",
]


def _make_israeli_id(seed_num: int) -> str:
    digits = str(seed_num).zfill(8)
    total = 0
    for i, ch in enumerate(digits):
        d = int(ch) * (1 if i % 2 == 0 else 2)
        total += d - 9 if d > 9 else d
    return digits + str((10 - total % 10) % 10)


def _minimal_pdf_bytes(title_ascii: str) -> bytes:
    safe = "".join(ch if 32 <= ord(ch) < 127 and ch not in "()\\" else " " for ch in title_ascii)[:70]
    stream = f"BT /F1 14 Tf 50 750 Td ({safe}) Tj ET".encode("ascii")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def seed_full_classroom_demo(ctx: Ctx) -> dict:
    """Populate a completed lesson (with full AI report & slides summary), a live active lesson
    (with 28/35 students, roster, poll, alerts & grouped questions), and a graded homework exercise."""
    now = ctx.now()
    students = [(_make_israeli_id(20450001 + i), name) for i, name in enumerate(DEMO_STUDENTS)]

    with ctx.db.tx() as c:
        # Close any currently active lesson cleanly
        c.execute(
            "UPDATE lessons SET ended_at=?, qr_open=0, attendance_closes_at=MIN(attendance_closes_at, ?) "
            "WHERE ended_at IS NULL",
            (now, now),
        )
        c.execute("UPDATE topics SET ended_at=? WHERE started_at IS NOT NULL AND ended_at IS NULL", (now,))
        c.execute("UPDATE polls SET closed_at=? WHERE closed_at IS NULL", (now,))

        # =====================================================================
        # 1. Completed Past Lesson (Ready for Lesson Report + Student Past View)
        # =====================================================================
        past_start = now - 3 * 86400
        past_end = past_start + 45 * 60
        cur = c.execute(
            "INSERT INTO lessons (title, expected_count, duration_min, secret, started_at, ended_at, "
            "attendance_closes_at, slides_path, slides_text, slides_summary, slides_summary_published, "
            "report_status, transcript_json, summary, questions_grouped_at, grouping_status, photo_count, photo_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "שיעור 3 – עקרונות תכנון מונחה עצמים (דוח מלא לדוגמה)",
                34,
                90,
                secrets.token_bytes(20),
                past_start,
                past_end,
                past_start + 15 * 60,
                "demo_slides.pdf",
                "עקרון האחריות היחידה, הזרקת תלויות ותבניות עיצוב בהנדסת תוכנה.",
                "• שקפים 1–5 (אחריות יחידה): כל מחלקה צריכה להחזיק סיבה אחת בלבד לשינוי כדי להקל על תחזוקה ובדיקות.\n"
                "• שקפים 6–12 (הזרקת תלויות): העברת שירותים חיצוניים דרך ממשקים מאפשרת החלפת רכיבים ובדיקה אוטומטית מהירה ללא רשת.\n"
                "• שקפים 13–18 (סיכום מעשי): העדפת הרכבה פשוטה וברורה על פני ירושה עמוקה ומסורבלת.",
                1,
                "done",
                dumps({
                    "text": "שלום לכולם, היום נעסוק בעקרונות תכנון מונחה עצמים, הזרקת תלויות ותבניות עיצוב.",
                    "segments": [
                        {"start": 0.0, "end": 600.0, "text": "פתיחה והסבר על עקרון האחריות היחידה."},
                        {"start": 600.0, "end": 1800.0, "text": "מעבר להזרקת תלויות ושימוש בממשקים לבדיקות."},
                        {"start": 1800.0, "end": 2700.0, "text": "דוגמאות מעשיות לתבניות עיצוב פשוטות."},
                    ],
                }),
                "• השיעור התמקד בשלושה עקרונות ליבה להנדסת תוכנה נקייה: אחריות יחידה, הזרקת תלויות ותבניות עיצוב.\n"
                "• עיקר הקושי בכיתה התרכז בחלק השני (הזרקת תלויות וממשקים) בדקות 14 ו-28, ולכן הופק עבורו סיכום ממוקד עם דוגמה מעשית.\n"
                "• בסבב הסקר השני לאחר ההסבר הנוסף חלה עלייה חדה בהבנת החומר מ-43% ל-87% תשובות נכונות.",
                past_end,
                "ok",
                32,
                past_start + 12 * 60,
            ),
        )
        past_id = cur.lastrowid

        for sid, sname in students[:34]:
            c.execute(
                "INSERT INTO lesson_roster (lesson_id, student_id, name, added_at) VALUES (?,?,?,?)",
                (past_id, sid, sname, past_start),
            )

        past_tokens: list[str] = []
        for idx, (sid, sname) in enumerate(students[:31]):
            tok = new_token()
            past_tokens.append(tok)
            c.execute("INSERT INTO lesson_tokens (token, lesson_id) VALUES (?,?)", (tok, past_id))
            is_qr = idx >= 27
            is_late = idx >= 29
            flags = ["late_code"] if idx == 30 else []
            c.execute(
                "INSERT INTO checkins (lesson_id, student_id, name, device_id, at, method, late, flags, signal_db, band, wifi) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    past_id, sid, sname, f"demo-past-dev-{idx:02d}",
                    past_start + 45 + idx * 18 + (600 if is_late else 0),
                    "qr" if is_qr else "sound",
                    int(is_late), dumps(flags), None if is_qr else round(18.5 + (idx % 7) * 1.4, 1),
                    "high", 0 if idx in (28, 30) else 1,
                ),
            )

        t1_cur = c.execute(
            "INSERT INTO topics (lesson_id, idx, name, started_at, ended_at) VALUES (?,?,?,?,?)",
            (past_id, 1, "עקרון האחריות היחידה", past_start, past_start + 12 * 60),
        )
        t2_cur = c.execute(
            "INSERT INTO topics (lesson_id, idx, name, started_at, ended_at, alert_at, summary, summary_published) "
            "VALUES (?,?,?,?,?,?,?,1)",
            (
                past_id, 2, "הזרקת תלויות וחוזים",
                past_start + 12 * 60, past_start + 31 * 60, past_start + 16 * 60,
                "הזרקת תלויות פירושה שמחלקה אינה יוצרת בעצמה את השירותים החיצוניים שלה (כגון מסד נתונים או מודל שפה), "
                "אלא מקבלת אותם מבחוץ דרך הבנאי. כך ניתן בבדיקות אוטומטיות להעביר רכיב דמה מהיר בלי לשנות שורת קוד אחת במערכת.",
            ),
        )
        pt2_id = t2_cur.lastrowid
        c.execute(
            "INSERT INTO topics (lesson_id, idx, name, started_at, ended_at) VALUES (?,?,?,?,?)",
            (past_id, 3, "תבניות עיצוב נפוצות", past_start + 31 * 60, past_end),
        )

        for tok in past_tokens[:12]:
            c.execute("INSERT INTO topic_confusion (topic_id, token, at) VALUES (?,?,?)",
                      (pt2_id, tok, past_start + 15 * 60))

        # Reaction peaks at minute 14 (12/31 = 38.7%) and minute 28 (9/31 = 29%)
        for tok in past_tokens[:12]:
            at_t = past_start + 14 * 60 + 10
            c.execute("INSERT INTO reactions (lesson_id, token, kind, minute, at, topic_id) VALUES (?,?,?,?,?,?)",
                      (past_id, tok, "confused", int(at_t // 60), at_t, pt2_id))
        for tok in past_tokens[5:14]:
            at_t = past_start + 28 * 60 + 15
            c.execute("INSERT INTO reactions (lesson_id, token, kind, minute, at, topic_id) VALUES (?,?,?,?,?,?)",
                      (past_id, tok, "example", int(at_t // 60), at_t, pt2_id))

        # 2-round poll in past lesson
        pr1 = c.execute(
            "INSERT INTO polls (lesson_id, topic_id, question, options_json, round, opened_at, closed_at, revealed) "
            "VALUES (?,?,?,?,1,?,?,1)",
            (
                past_id, pt2_id, "מה היתרון המרכזי של העברת תלויות דרך ממשק?",
                dumps({"A": "פחות קבצים בפרויקט", "B": "יכולת החלפה ובדיקה מבודדת בקלות", "C": "ריצה מהירה יותר במעבד", "D": "ביטול הצורך בבסיס נתונים"}),
                past_start + 18 * 60, past_start + 20 * 60,
            ),
        ).lastrowid
        c.execute("UPDATE polls SET root_id=? WHERE id=?", (pr1, pr1))
        for i, tok in enumerate(past_tokens[:28]):
            ch = "B" if i < 12 else ("A" if i < 20 else "C")
            c.execute("INSERT INTO poll_answers (poll_id, token, choice, confidence) VALUES (?,?,?,?)",
                      (pr1, tok, ch, "guess" if ch != "B" else "fairly"))

        pr2 = c.execute(
            "INSERT INTO polls (lesson_id, topic_id, question, options_json, root_id, round, opened_at, closed_at, revealed) "
            "VALUES (?,?,?,?,?,2,?,?,1)",
            (
                past_id, pt2_id, "מה היתרון המרכזי של העברת תלויות דרך ממשק?",
                dumps({"A": "פחות קבצים בפרויקט", "B": "יכולת החלפה ובדיקה מבודדת בקלות", "C": "ריצה מהירה יותר במעבד", "D": "ביטול הצורך בבסיס נתונים"}),
                pr1, past_start + 24 * 60, past_start + 26 * 60,
            ),
        ).lastrowid
        for i, tok in enumerate(past_tokens[:30]):
            ch = "B" if i < 26 else "A"
            c.execute("INSERT INTO poll_answers (poll_id, token, choice, confidence) VALUES (?,?,?,?)",
                      (pr2, tok, ch, "sure" if ch == "B" else "fairly"))

        c.execute(
            "INSERT INTO questions (lesson_id, topic_id, text, at, status, draft, answer) VALUES (?,?,?,?,?,?,?)",
            (
                past_id, pt2_id, "איך בודקים שירות שמדבר עם בינה מלאכותית בלי לשלם על כל בדיקה?",
                past_start + 17 * 60, "approved",
                "יוצרים מחלקת דמה שמממשת את אותו ממשק.",
                "מגדירים ממשק אחיד לשירות, ובבדיקות מעבירים מחלקת דמה שמחזירה תשובות קבועות מראש באופן מיידי וללא קריאת רשת.",
            ),
        )
        c.execute(
            "INSERT INTO questions (lesson_id, topic_id, text, at, status, draft, answer) VALUES (?,?,?,?,?,?,?)",
            (
                past_id, t1_cur.lastrowid, "מתי נכון לפצל מחלקה גדולה לשתי מחלקות נפרדות?",
                past_start + 9 * 60, "approved",
                "כאשר יש לה שתי סיבות נפרדות להשתנות.",
                "כאשר המחלקה מטפלת בשני תחומי אחריות שונים (למשל גם חישוב לוגיקה עסקית וגם שמירה לקובץ אקסל) שעשויים להשתנות בנפרד.",
            ),
        )
        c.execute("INSERT INTO comments (lesson_id, text, at) VALUES (?,?,?)",
                  (past_id, "הדוגמה עם החלפת השירות בבדיקות עשתה סדר מצוין בחומר!", past_end + 120))
        c.execute("INSERT INTO comments (lesson_id, text, at) VALUES (?,?,?)",
                  (past_id, "אשמח לעוד דוגמת קוד קצרה גם בתחילת השיעור הבא.", past_end + 340))

        # =====================================================================
        # 2. Live Running Lesson (Packed Dashboard Ready for Live Demo!)
        # =====================================================================
        live_start = now - 8 * 60
        cur_live = c.execute(
            "INSERT INTO lessons (title, expected_count, duration_min, secret, started_at, "
            "attendance_closes_at, questions_grouped_at, grouping_status, photo_count, photo_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "שיעור 4 – ארכיטקטורת מערכות ובדיקות תוכנה (הדגמה חיה)",
                35,
                90,
                secrets.token_bytes(20),
                live_start,
                now + 15 * 60,
                now,
                "ok",
                29,
                now - 45,
            ),
        )
        live_id = cur_live.lastrowid

        for sid, sname in students:
            c.execute(
                "INSERT INTO lesson_roster (lesson_id, student_id, name, added_at) VALUES (?,?,?,?)",
                (live_id, sid, sname, live_start),
            )

        live_tokens: list[str] = []
        for idx, (sid, sname) in enumerate(students[:28]):
            tok = new_token()
            live_tokens.append(tok)
            c.execute("INSERT INTO lesson_tokens (token, lesson_id) VALUES (?,?)", (tok, live_id))
            is_qr = idx >= 25
            flags = ["late_code"] if idx == 27 else []
            c.execute(
                "INSERT INTO checkins (lesson_id, student_id, name, device_id, at, method, late, flags, signal_db, band, wifi) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    live_id, sid, sname, f"demo-live-dev-{idx:02d}",
                    live_start + 15 + idx * 9,
                    "qr" if is_qr else "sound",
                    0, dumps(flags), None if is_qr else round(19.2 + (idx % 6) * 1.5, 1),
                    "high", 0 if idx in (24, 27) else 1,
                ),
            )

        c.execute(
            "INSERT INTO topics (lesson_id, idx, name, started_at, ended_at) VALUES (?,?,?,? ,?)",
            (live_id, 1, "חלוקה לרכיבים וגבולות מערכת", live_start, now - 3 * 60),
        )
        lt2_id = c.execute(
            "INSERT INTO topics (lesson_id, idx, name, started_at, alert_at) VALUES (?,?,?,?,?)",
            (live_id, 2, "תרשימי מחלקות ותרשימי רצף", now - 3 * 60, now - 40),
        ).lastrowid
        c.execute(
            "INSERT INTO topics (lesson_id, idx, name) VALUES (?,?,?)",
            (live_id, 3, "אסטרטגיית בדיקות אוטומטיות מקצה לקצה"),
        )

        # 10 / 28 = 35.7% topic confusion -> triggers live red alert banner!
        for tok in live_tokens[:10]:
            c.execute("INSERT INTO topic_confusion (topic_id, token, at) VALUES (?,?,?)",
                      (lt2_id, tok, now - 30))

        # Active reactions within the last 60 seconds
        cur_min = int((now - 10) // 60)
        for tok in live_tokens[:5]:
            c.execute("INSERT OR IGNORE INTO reactions (lesson_id, token, kind, minute, at, topic_id) VALUES (?,?,?,?,?,?)",
                      (live_id, tok, "confused", cur_min, now - 12, lt2_id))
        for tok in live_tokens[5:8]:
            c.execute("INSERT OR IGNORE INTO reactions (lesson_id, token, kind, minute, at, topic_id) VALUES (?,?,?,?,?,?)",
                      (live_id, tok, "slower", cur_min, now - 15, lt2_id))
        for tok in live_tokens[8:13]:
            c.execute("INSERT OR IGNORE INTO reactions (lesson_id, token, kind, minute, at, topic_id) VALUES (?,?,?,?,?,?)",
                      (live_id, tok, "example", cur_min, now - 18, lt2_id))

        # Live open & revealed Poll with custom Hebrew options
        lp_id = c.execute(
            "INSERT INTO polls (lesson_id, topic_id, question, options_json, round, opened_at, revealed) "
            "VALUES (?,?,?,?,1,?,1)",
            (
                live_id, lt2_id,
                "איזה תרשים מתאר בצורה הטובה ביותר את סדר הקריאות בין הרכיבים לאורך זמן?",
                dumps({
                    "A": "תרשים מחלקות סטטי",
                    "B": "תרשים רצף (Sequence)",
                    "C": "טבלת מסד נתונים",
                    "D": "רשימת דרישות מילולית",
                }),
                now - 120,
            ),
        ).lastrowid
        c.execute("UPDATE polls SET root_id=? WHERE id=?", (lp_id, lp_id))
        vote_plan = [("B", "sure")] * 14 + [("B", "fairly")] * 4 + [("A", "guess")] * 4 + [("C", "guess")] * 2
        for tok, (ch, conf) in zip(live_tokens, vote_plan):
            c.execute("INSERT INTO poll_answers (poll_id, token, choice, confidence) VALUES (?,?,?,?)",
                      (lp_id, tok, ch, conf))

        # Pre-grouped live anonymous questions
        live_qs = [
            ("האם בתרשים רצף צריך להופיע גם מסד הנתונים כשחקן נפרד?", "הבנת תרשימי רצף"),
            ("איך מסמנים בתרשים רצף פעולה שרצה ברקע או במצב ללא אינטרנט?", "הבנת תרשימי רצף"),
            ("מה ההבדל המדויק בין תלות רגילה לבין מימוש ממשק בתרשים מחלקות?", "יחסים בתרשים מחלקות"),
            ("האם צריך להכניס לתרשים המחלקות גם פונקציות עזר פנימיות קטנות?", "יחסים בתרשים מחלקות"),
        ]
        for q_text, g_label in live_qs:
            c.execute(
                "INSERT INTO questions (lesson_id, topic_id, text, at, grouped, group_label) VALUES (?,?,?,?,1,?)",
                (live_id, lt2_id, q_text, now - 75, g_label),
            )
        c.execute(
            "INSERT INTO questions (lesson_id, topic_id, text, at, answered_in_class) VALUES (?,?,?,?,1)",
            (live_id, lt2_id, "האם המצגת של השיעור תעלה לאזור הסיכומים?", live_start + 120),
        )
        c.execute("INSERT INTO comments (lesson_id, text, at) VALUES (?,?,?)",
                  (live_id, "הקצב מצוין, ההפרדה לנושאים על המסך מאוד ברורה!", now - 90))
        c.execute("INSERT INTO comments (lesson_id, text, at) VALUES (?,?,?)",
                  (live_id, "אפשר להראות דוגמה אחת של תרשים רצף על תהליך רישום הנוכחות?", now - 35))

        # =====================================================================
        # 3. Graded & Released Homework Exercise (With Peer Comparison & Ranks)
        # =====================================================================
        criteria = [
            "הפרדה ברורה בין שכבות המערכת והגדרת ממשקים",
            "טיפול במקרי קצה ועבודה ללא חיבור לאינטרנט",
            "אסטרטגיית בדיקות אוטומטיות מלאה מול רכיבי המערכת",
        ]
        scores_data = [
            (96.0, "פתרון מצטיין, מלא ומנומק היטב בכל שלושת הקריטריונים.", "met", "met", "met"),
            (92.0, "תכנון נקי ומודולרי עם כיסוי בדיקות מצוין.", "met", "met", "met"),
            (89.0, "ארכיטקטורה טובה מאוד; פירוט הסנכרון החוזר יכול להיות מעט חד יותר.", "met", "partial", "met"),
            (86.0, "חלוקה טובה לרכיבים ובדיקות מקיפות, חסרה התייחסות לכפילויות בשליחה חוזרת.", "met", "partial", "met"),
            (84.0, "מבנה מחלקות ברור, אך בדיקות הקצה מכסות רק תרחישים תקינים.", "met", "met", "partial"),
            (81.0, "פתרון תקין ועובד, ניתן לצמצם צימוד בין שכבת הנתיבים למסד הנתונים.", "partial", "met", "partial"),
            (78.0, "הבנה טובה של הדרישות אך חסר תרשים רצף לתהליך העבודה ללא רשת.", "met", "partial", "partial"),
            (74.0, "בסיס טוב, נדרש להשלים בדיקות אוטומטיות לשכבת העיבוד ברקע.", "partial", "partial", "missing"),
        ]
        all_scores = [row[0] for row in scores_data]
        avg_score = round(sum(all_scores) / len(all_scores), 1)
        best_score = max(all_scores)
        worst_score = min(all_scores)
        total_rev = len(all_scores)
        peer_stats = {
            "class_average": avg_score,
            "highest_score": best_score,
            "lowest_score": worst_score,
            "total_reviewed": total_rev,
        }

        ex_id = c.execute(
            "INSERT INTO exercises (title, requirements, criteria_json, deadline, solution_text, created_at, "
            "review_status, peer_stats_json, released, released_at) VALUES (?,?,?,?,?,?,'done',?,1,?)",
            (
                "תרגיל בית 2 – תכנון מערכת הוראה חכמה והשוואת עמיתים (דוגמה בדוקה)",
                "תכננו מערכת הוראה כיתתית פשוטה הכוללת רישום נוכחות מהיר, הערות במצב לא מקוון ובדיקת מטלות חכמה.",
                dumps(criteria),
                now - 3600,
                "פתרון מלא כולל הפרדת מתאמים, שמירה מקומית בדפדפן עם מזהה ייחודי למניעת כפילויות ובדיקות אינטגרציה.",
                now - 5 * 86400,
                dumps(peer_stats),
                now - 600,
            ),
        ).lastrowid

        ex_dir = ctx.settings.upload_dir / f"exercise_{ex_id}"
        ex_dir.mkdir(parents=True, exist_ok=True)

        for idx, (score, summary_txt, s1, s2, s3) in enumerate(scores_data):
            sid, sname = students[idx]
            rank = 1 + sum(1 for other in all_scores if other > score)
            percentile = round(100.0 * sum(1 for other in all_scores if other <= score) / total_rev, 1)
            pdf_path = ex_dir / f"{sid}.pdf"
            pdf_path.write_bytes(_minimal_pdf_bytes(f"Demo Submission {idx + 1} - Score {score}"))

            diff_avg = round(score - avg_score, 1)
            rel_word = f"גבוה ב-{diff_avg} נקודות מהממוצע הכיתתי" if diff_avg >= 0 else f"נמוך ב-{abs(diff_avg)} נקודות מהממוצע הכיתתי"
            review_obj = {
                "score": score,
                "rank": rank,
                "percentile": percentile,
                "class_average": avg_score,
                "highest_score": best_score,
                "total_reviewed": total_rev,
                "summary": summary_txt,
                "peer_comparison_paragraph": (
                    f"ההגשה שלך דורגה במקום {rank} מתוך {total_rev} בכיתה (ציון {score}, {rel_word} העומד על {avg_score}, "
                    f"לעומת ציון השיא בכיתה שעמד על {best_score}). לעומת הפתרונות המובילים בכיתה, "
                    + ("הפתרון שלך הציג הפרדת רכיבים מוקפדת וכיסוי מלא של מצבי הקצה." if score >= 90 else
                       "כדאי להעמיק את פירוט מנגנון מניעת הכפילויות בסנכרון החוזר ולהרחיב את בדיקות הקצה.")
                ),
                "comparison_table": [
                    {
                        "aspect": "הפרדת שכבות וממשקים",
                        "student_solution": "הפרדה מלאה ונקייה עם הזרקת תלויות" if s1 == "met" else "הפרדה חלקית בין הנתיבים למסד הנתונים",
                        "class_average": "חלוקה בסיסית לקבצים עם צימוד חלקי",
                        "best_solution": "ממשקים מוגדרים היטב ומתאמים ברי-החלפה לבדיקות",
                    },
                    {
                        "aspect": "עבודה ללא חיבור לאינטרנט",
                        "student_solution": "תור שמירה מקומי בדפדפן + מניעת כפילויות" if s2 == "met" else "שמירה מקומית בסיסית ללא מזהה כפילויות",
                        "class_average": "שמירה מקומית פשוטה וסנכרון בחזרת רשת",
                        "best_solution": "קובץ שירות + מסד מקומי בדפדפן + סנכרון אוטומטי חסין כפילויות",
                    },
                    {
                        "aspect": "בדיקות אוטומטיות",
                        "student_solution": "בדיקות מקצה לקצה כולל שעון מדומה ומקרי שגיאה" if s3 == "met" else "בדיקות לתרחיש המרכזי בלבד",
                        "class_average": "בדיקות בסיסיות לנתיבים המרכזיים",
                        "best_solution": "כיסוי מלא של הצלחה, שגיאות רשת, פקיעת זמן והרשאות",
                    },
                ],
                "criteria": [
                    {"criterion": criteria[0], "status": s1, "comment": "מבנה רכיבים ברור וקריא.", "suggestion": "להמשיך לשמור על מתאמים צרים ופשוטים."},
                    {"criterion": criteria[1], "status": s2, "comment": "התייחסות טובה למצבי ניתוק רשת.", "suggestion": "להוסיף בדיקת שליחה כפולה של אותה הערה."},
                    {"criterion": criteria[2], "status": s3, "comment": "תרחישי הבדיקה מוגדרים היטב.", "suggestion": "להוסיף בדיקה אוטומטית גם לקובצי קלט פגומים."},
                ],
            }
            c.execute(
                "INSERT INTO submissions (exercise_id, student_id, name, receipt, file_path, mime_type, text, uploaded_at, review_json) "
                "VALUES (?,?,?,?,?,'application/pdf',?,?,?)",
                (
                    ex_id, sid, sname, new_token(), str(pdf_path),
                    f"פתרון תרגיל בית מאת סטודנט — ציון {score}",
                    now - 7200 + idx * 120,
                    dumps(review_obj),
                ),
            )

    return {
        "seeded": True,
        "live_lesson_id": live_id,
        "past_lesson_id": past_id,
        "exercise_id": ex_id,
        "checked_in": 28,
        "roster_total": 35,
        "submissions_graded": len(scores_data),
    }
