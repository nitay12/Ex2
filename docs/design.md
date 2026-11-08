# Design decisions

Decisions from the design review of `docs/Mockups_v0.1.pdf`. The hard-to-reverse ones also have an ADR in `docs/adr/`. Terms are defined in `GLOSSARY.md`.

Open: **demo scope** (which features run live in the class demo, and which are shown from a pre-run lesson). We decide this once the app is finished.

## Platform

- The app is hosted online with a real HTTPS certificate, so phones connect over any network with no certificate warning. Data is kept in SQLite. See ADR-0004.
- Stack: Python, FastAPI and SQLite; plain HTML and JS pages without a frontend framework; `modem.js` from the POC is reused as is.
- One LLM provider, with a server-side key, serves question grouping, the lesson report and homework review. The transcription tool is chosen after testing Hebrew with a real recording.
- One lecturer and one course. The lecturer gets in through a private link; there are no accounts.
- Screens are in Hebrew, right to left. Code, docs and deliverables are in English.

## Lesson

- A **Start lesson** screen takes a title, the expected student count and optional topic names. Starting the lesson starts the broadcast.
- A **Next topic** button moves between topics. If it's never pressed, the whole lesson is one topic. The report may suggest topic boundaries from the transcript but doesn't depend on them.
- The lecturer dashboard is private. A separate **projector view** shows only the QR fallback, or poll results once they're revealed.

## Attendance (main feature)

- Identity is self-declared: on first use the student enters their ID and name once, and only the ID's format is checked. After that, the check-in screen shows the name with "Not you?". There is no class list; the lecturer types the expected count. See ADR-0002.
- Check-in is by ultrasonic TOTP code (see ADR-0001). The mic listens only until it hears a valid code, then stops; it never records. Copy: "The mic listens only until it hears the code, and doesn't record."
- Check-in states: **Mic blocked** (how to allow it), **Listening** (simple progress), **Couldn't hear** (Try again / Ask the lecturer for QR), **Checked in**. The success screen doesn't show the code. The signal meter lives on a hidden diagnostics screen.
- The **QR fallback** appears only when the lecturer opens it on the projector view. Its code changes every few seconds, and those check-ins are marked "QR".
- Suspicious check-ins are **flagged, never rejected**:
  - a code from the previous window arriving more than about 5 s after rotation;
  - one device checking in more than one student ID (a deterrent, not proof).
- Attendance opens with the lesson and closes after 15 minutes; the lecturer can reopen it. Check-in time shows who came late. Detecting students who leave early is out of scope.
- The dashboard shows a count and progress bar (e.g. 41 of 48) with "37 by sound · 4 by QR · 2 flags". There is no seat grid.
- The spreadsheet has one sheet per lesson, with the columns Student ID, Name, Check-in time, Method (sound/QR), Late, Flags and Signal dB (diagnostic). The live table in the app is the online version; CSV and XLSX exports are the offline version. There's no Google Sheets integration.

## Anonymity

- At check-in the student gets a random **lesson token** that isn't stored with their identity. Polls, reactions, questions and comments carry only the token. See ADR-0003.
- Caveat to state in the design: server logs and timing could still link a token to a check-in.

## Polls

- **Quick poll**: the lecturer asks out loud; students pick A–D, with optional text. Prepared question banks and automatic poll suggestions are cut from v1.
- Students can optionally give a confidence level (guessing / fairly sure / totally sure).
- **Ask again** re-runs the same poll and shows both rounds side by side.
- Students see results only when the lecturer reveals them on the projector view.

## Reactions and questions

- **Reactions** ("don't understand", "slower", "example") count once per lesson token, per reaction, per minute. The percentage is out of checked-in students. The 15% threshold only highlights the chart; it never interrupts the lecturer.
- Live **questions** are visible only to the lecturer. The LLM groups them about once a minute; if that fails, the plain list is shown. Answering during the lesson is manual.
- **Comments** stay open after the lesson until the next lesson starts. They are tied to the lesson token, so only students who checked in can comment.

## Lesson report

- After class the lecturer uploads the video or audio, and optionally the slides as a PDF. A "recording started at" field lines up recording time with lesson time. There's no Zoom or Meet integration.
- The report shows where the class got lost (from reactions), and clicking a moment opens the recording there.
- Unanswered questions get LLM draft answers from the transcript and slides. The lecturer approves or edits them, and approved answers are published on the lesson page, shown on the student's next visit. There are no push notifications or emails.

## Homework review

- The lecturer creates an exercise with its requirements and review criteria. Students upload one PDF using their ID.
- The review runs once, when the lecturer starts it after the deadline, because comparison needs everyone's work. Names and IDs are removed before anything goes to the LLM.
- Comparison is shown as class-wide patterns for each criterion (e.g. "31 of 46 submissions missed this case"). There's no ranking or distribution chart. Everything is labelled advisory, not a grade. See ADR-0005.
- The lecturer sees the patterns and every review, can edit or hide reviews, and presses **Release to students**. Students see nothing before the release.

## Mockups v0.2

Update the mockups to match the decisions above:

- Remove "verified", the code on the success screen, the "3 seconds" copy, the seat grid, the homework ranking and distribution, and the prepared question bank.
- Make the lesson timeline consistent between the dashboard and the report.
- Add the missing screens: start lesson, first-time setup, failed check-in states, projector view, quick poll, homework upload and the lecturer's homework view.
