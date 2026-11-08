# ADR-0002: Self-declared student identity, no accounts

## Status

Accepted

## Context

The assignment rules out integration with Moodle or personal information, and asks for a simple smartphone app. Accounts or a class roster would add sign-up, passwords and data we can't get.

## Decision

- On first use, a student enters their ID and name, which are kept on the phone. Only the ID's format is checked. The check-in screen shows the name with "Not you?".
- There's no class list; the lecturer types the expected count when starting the lesson.
- There's one lecturer and one course, reached through a private link.

## Consequences

- Nothing to set up before the first lesson.
- A student can type a friend's ID. One device checking in several IDs is flagged (ADR-0001), which deters but doesn't prevent it.
- Typos in IDs reach the spreadsheet, and the lecturer fixes them there.
- Supporting several courses or lecturers later needs accounts, which this decision leaves out.
