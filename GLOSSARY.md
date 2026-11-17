# Glossary – נוכח (Nochach)

The shared vocabulary of the project. Code, docs, issues and tests use these terms. The UI is Hebrew; the Hebrew label is given where it helps.
Numbers come from `app/config.py`. If you change a constant there, update it here too.

## Lessons and topics

**Lesson** (שיעור) – One class meeting, started and ended by the lecturer. Only one lesson can be live at a time. Starting a new lesson ends the one that is running. A lesson has a planned duration (default 90 min, 10–600 min allowed).
_Avoid_: "session", "class" (a "class" is the group of students).

**Topic** (נושא) – A section of a lesson. The lecturer moves on with **Next topic**. Polls, reactions and questions are linked to the topic that is current when they arrive.
- **Auto topic** – Created by the server when the lecturer gave no topics or ran past the planned list. It is named "נושא N".
- **Suggested topic** – Topic boundaries the LLM proposes from the transcript, used only when the whole lesson stayed in one auto topic. The report shows them in place of the lecturer's topics. Students never see or use them live.

## Attendance

**Check-in** (רישום נוכחות) – A student's record of attendance in a lesson: student ID, name, device ID, time, method, flags. Each student can check in once per lesson.
_Avoid_: "sign-in", "login", "registration".

**Class code** – A 6-digit TOTP code (RFC 6238, HMAC-SHA1). Each lesson has its own random secret, and the code changes every 30 s. The lecturer's laptop broadcasts it as sound. The code is never shown on screen and never sent to students.

**Window / previous window** – One 30 s code period. The server accepts the code of the current window and of the previous one.

**Grace period** – 5 s. A previous-window code that arrives more than 5 s after the code changed is still accepted, but the check-in gets the `late_code` flag.

**Broadcast** – The lecturer's laptop plays the class code through its speakers while attendance is open.

**Band** – The frequency range used for the broadcast. Tone for symbol *s*:
- **high**: 18000 Hz + *s*×150 Hz (18000–19650 Hz). This is the default.
- **low**: 16000 Hz + *s*×150 Hz (16000–17650 Hz). More reliable, but easier to hear.

**Symbol** – One tone. Symbols 0–9 are digits. **MARK symbol** (10) starts a frame. **REPEAT symbol** (11) stands for "same digit as before", so two tones in a row are never the same.

**Frame** – MARK + the 6 code digits + 1 checksum digit, sent again and again with a gap between frames.

**Method** – How a check-in was made: `sound` (heard the broadcast) or `qr` (used a QR ticket).

**Flag** – A warning attached to a check-in for the lecturer to review. **Flags never reject a check-in.**
- `late_code` – A previous-window code arrived after the grace period, which may mean the code was relayed. It is not set when campus Wi-Fi verification succeeds.
- `shared_device` – The same device ID checked in more than one student in a lesson. All of those check-ins get the flag. Wi-Fi verification never removes it.

**Late** – A check-in made more than 10 min after the lesson started. This is a separate field, not a flag.
_Avoid_ mixing it up with the `late_code` flag.

**Attendance window** – The time when sound check-in is accepted and the broadcast plays. It closes on its own 15 min after the lesson starts. The lecturer can **reopen** it (default 5 min, 1–120 min) or close it early. It always closes when the lesson ends.

**Campus Wi-Fi verification** – A check that the request's source IP is inside the campus network's public egress ranges (`NOCHACH_CAMPUS_NETWORKS`). This is the web stand-in for a BSSID check, because browsers cannot read the BSSID. The result is stored per check-in (`wifi`).

**Device ID** – A random ID (8–64 chars `[A-Za-z0-9_-]`) created once and kept on the phone. It is used only to detect shared devices and to count failures for the band switch.

**QR fallback** – Check-in via a QR code on the projector, for phones that cannot hear the broadcast. The lecturer turns it on. The **final QR** turns it on automatically.

**QR code vs QR ticket** – The **QR code** is a short code inside the projected URL (`/?qr=…`). It changes every 5 s, and the current window plus the 2 previous ones are accepted. Scanning it gets the phone a **QR ticket**: single-use and valid for 3 min, so a first-time student has time to type their ID and name.

**Final QR** – The QR fallback appears by itself in the last 5 min of the lesson's planned duration, so students who came late can check in after the attendance window has closed.

**Lesson token** – An anonymous random token issued to the phone with a successful check-in. Live participation (polls, reactions, topic confusion, questions) needs it; **comments** accept either the lesson token or a checked-in `student_id` (while stored comments still never contain `student_id` or `token`). See ADR-0003.

## Live participation

**Reaction** – A one-tap signal: `confused` (לא הבנתי), `slower` (לאט יותר), `example` (דוגמה). Each token counts at most once per kind per clock minute.

**Reaction share** – The share of checked-in students who sent a reaction kind in the last 60 s. `confused` is highlighted when it is above 15%.

**Topic confusion** – A student marks a topic as "I didn't understand" (and can unmark it). It counts once per token per topic.

**Topic alert** – Raised when more than 30% of checked-in students marked the topic. The first time it happens is stored. Only the lecturer sees the numbers.

**Quick poll** – A multiple-choice question with options A–D and optional custom text labels per option, opened by the lecturer and broadcast directly to student phones and the projector. Students may change their answer while it is open. Opening a poll closes any other open poll.

**Round / Ask again** – **Ask again** reopens the same poll as a new **round**, so the results before and after a discussion can be compared.

**Reveal** – Shows a poll's results to students and on the projector. Results stay hidden until then.

**Confidence** – An optional rating with each poll answer: `guess`, `fairly`, `sure`.

**Question** – An anonymous text question asked during a lesson. It waits for the end of the current topic, and the lecturer can mark it **answered in class**.

**Clarification** – A short private hint that the LLM shows only to the asker right after they submit a question (for example "Did you mean X?"). If the LLM fails, no clarification is shown.

**Question group** – Open questions grouped by theme by the LLM, at most once every 60 s. If grouping fails, the plain list is shown.

**Comment** – Anonymous free-text feedback on a lesson. Comments stay open permanently across subsequent lessons and can be composed offline via Service Worker + IndexedDB, then auto-synced using the lesson token or a checked-in `student_id`.

## After the lesson

**Lesson report** – The lecturer's view after the lesson: summary, topics with confusion levels, reaction timeline with peaks, polls, questions with draft answers, and comments. Each processing step is independent. If any step fails, the status is `partial`.

**Peak** – A minute of the reaction timeline where at least 15% of checked-in students reacted, and that is a local maximum. At most 5 peaks are marked.

**Draft answer** – An LLM-written answer to a question that was not answered in class. The lecturer can approve (with optional edits), reject, or defer it to the **next lesson**. Only approved answers are published to students.

**Focused summary** – An LLM-written re-explanation of a topic that went over the topic alert threshold. Students see it only after the lecturer publishes it.

## Homework

**Exercise** (תרגיל) – A homework assignment: requirements, review criteria, a deadline, and the lecturer's solution.

**Criterion** – One review point of an exercise. An exercise needs at least one. Each submission is rated per criterion as `met`, `partial` or `missing`.

**Submission** – A student's PDF (textual or scanned) or image upload (`.png`, `.jpg`, `.webp`, `.bmp`, `.tif`) for an exercise, processed with `pypdf` and `pytesseract` OCR when needed. There is one per student ID, and it can be replaced until the deadline.

**Receipt** – A token given to the phone with a first submission. It is needed to replace the submission or to view the review.

**Review** – One LLM pass after the deadline. It compares each anonymised submission with the lecturer's solution and anonymised peer submissions, producing a numeric **score**, class **rank**, per-criterion feedback, and an explicit **peer comparison** paragraph and table against the class average and best solutions (amending ADR-0005).

**Peer comparison** – A dedicated paragraph and comparison table (`peer_comparison_paragraph`, `comparison_table`) plus aggregate class statistics (`peer_stats`: average, highest, lowest, count) that replace the earlier generic class-patterns model.

**Release** – The lecturer's action that makes scores, ranks, reviews, and peer comparisons visible to students. Before release, the lecturer can edit or hide any review.

## Roles and screens

**Lecturer key** – The single secret that gives lecturer access (ADR-0002). It is passed as `?key=` in the lecturer link or in the `X-Lecturer-Key` header.

**Projector view** (`/projector`) – A screen safe to project. It shows only the QR fallback or revealed poll results, never attendance, flags or questions.

**Diagnostics screen** (`/diag`) – A student-side page with a live signal meter for testing whether a phone hears the broadcast and in which band.

**Class roster** – An optional per-lesson student list (`lesson_roster`) imported by the lecturer from a CSV or Excel (`.xlsx`) file (names only or ID + name). Importing a roster updates `expected_count`, lists absent students live, and appends `absent` rows in exported spreadsheets (amending ADR-0002).
