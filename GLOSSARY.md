# Glossary

The app's working name is **נוכח** ("Present").

**Lesson**: one class meeting, started by the lecturer with a title, an expected count and optional topics. Attendance, polls, reactions, questions and the report all belong to a lesson.

**Topic**: a part of a lesson, moved through with **Next topic**. A lesson with no topic changes is one topic.

**Broadcast**: the lecturer's browser playing the current **class code** as ultrasonic tones. Starts with the lesson.

**Class code**: the rotating 6-digit TOTP code (30 s step) sent in the broadcast. Not shown to students. _Avoid:_ "PIN", "password".

**Check-in**: a student's phone hearing the class code and sending it with their ID. Methods: **sound** or **QR**.

**QR fallback**: a fast-changing QR shown on the **projector view** only when the lecturer opens it. Check-ins through it are marked QR.

**Attendance window**: the time check-ins are accepted: 15 minutes from the lesson start, reopenable by the lecturer.

**Flag**: a marker on a suspicious check-in (late code, one device with several IDs). A flag never rejects. _Avoid:_ "blocked", "rejected".

**Lesson token**: a random, anonymous token a student gets at check-in. Polls, reactions, questions and comments carry only this.

**Dashboard**: the lecturer's private live screen.

**Projector view**: the public screen; shows only the QR fallback or revealed poll results.

**Quick poll**: a question the lecturer asks out loud with A–D answers. **Ask again** re-runs it and shows both rounds.

**Reaction**: a one-tap signal ("don't understand", "slower", "example"), counted once per lesson token, per reaction, per minute. _Avoid:_ "pulse" in code.

**Question**: a free-text anonymous question during the lesson, seen only by the lecturer and grouped by the LLM.

**Comment**: free-text feedback on a lesson, open until the next lesson starts.

**Lesson report**: the after-class page built from the uploaded recording, slides and reactions: where the class got lost, and draft answers to unanswered questions.

**Exercise**: a homework assignment with requirements and review criteria. Students upload one PDF **submission** each.

**Review**: the LLM's advisory feedback on a submission. **Class patterns** are the per-criterion counts across all submissions. Reviews reach students only after **Release**. _Avoid:_ "grade", "score".
