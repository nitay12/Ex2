# ADR-0003: Anonymous Lesson Tokens for Participation

**Status:** Amended (Offline & Past-Lesson Comment Access)

> _Note (per domain docs): Amended for comments so checked-in students can queue comments offline via Service Worker + IndexedDB and submit feedback for past classes identified by checked-in `student_id` even after a new lesson starts. Stored `comments` rows still contain no `student_id` or `token`._

## Context
Students will only send honest confusion signals and ask questions if the lecturer cannot tell who sent them. At the same time, only checked-in students should participate, and each student should count once in polls, reactions, and topic confusion.

## Decision
- A successful check-in issues a random **lesson token** (`secrets.token_urlsafe(18)`) stored in `lesson_tokens(token, lesson_id)` with **no student ID, no device ID, and no timestamp**.
- `lesson_tokens` uses SQLite `WITHOUT ROWID`, so physical storage order follows the random token string rather than insertion order.
- Polls (`poll_answers`), reactions (`reactions`), and topic confusion (`topic_confusion`) store only the token to enforce uniqueness per student. Questions and comments do not store the token at all (only the endpoint verifies a valid lesson token).

## Consequences
- Stored database records cannot be joined back to a student's check-in identity or order of arrival.
- **Known limitation:** server/proxy access logs, client IP addresses, and request timestamps could still correlate a check-in request with subsequent participation requests from the same device. This is documented openly in `docs/design.md`.
