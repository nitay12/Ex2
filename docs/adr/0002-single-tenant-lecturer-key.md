# ADR-0002: Single-Tenant Lecturer Key (No Accounts, No Class List)

**Status:** Amended (Optional CSV/XLSX Class Roster Import)

> _Note (per domain docs): Keeps zero student accounts/passwords and no university SSO, while allowing an optional per-lesson CSV/XLSX roster upload to auto-set `expected_count` and list absent students alongside dynamic check-ins._

## Context
Setting up university SSO, lecturer accounts, and importing student rosters adds friction and delays adoption in class. The system serves one lecturer and one course per deployment.

## Decision
- There are no user accounts and no preloaded class list.
- Lecturer pages (`/lecturer`, `/lecturer/report`, `/lecturer/homework`, `/projector`) and all `/api/lecturer/*` and `/api/projector/*` endpoints require a single secret `lecturer_key` (from `NOCHACH_LECTURER_KEY` or generated into `NOCHACH_DATA_DIR/lecturer_key.txt` at startup) passed via the `?key=` query parameter or the `X-Lecturer-Key` header.
- Expected class size is entered per lesson as a single number (`expected_count`) to compute missing count and progress without a roster.
- `Referrer-Policy: no-referrer` is sent on all responses so the `?key=` query string is not leaked in outgoing `Referer` headers.

## Consequences
- Zero-setup start: the lecturer opens the printed private link and starts teaching immediately.
- Whoever holds the private link has full lecturer control; leaking the link compromises lecturer isolation until the key is rotated.
- Multi-lecturer / multi-course hosting requires separate instances or future multi-tenancy work.
