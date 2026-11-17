# ADR-0005: Advisory-Only Homework Review with Anonymisation and Explicit Release

**Status:** Superseded / Amended (Explicit Peer Comparison, OCR & Numeric Scores)

> _Note (per domain docs): Contradicts the original advisory-only decision in ADR-0005, reopened per assignment requirements to integrate OCR (PDFs, scanned PDFs, and images), explicit comparison paragraphs/tables against class average and best solutions replacing generic `class_patterns`, and numeric scores/ranks._

## Context
Students want timely, actionable feedback on homework submissions and visibility into common class-wide mistakes without turning AI feedback into automated grading or stressful peer rankings. Lecturers must retain full editorial control before students see LLM output.

## Decision
- Students upload one PDF per student ID before the deadline and receive a **receipt** token (stored on the phone) required to replace the submission or later view their review.
- After the deadline, the lecturer triggers a one-time LLM review pass (`POST /api/lecturer/exercises/{id}/review`).
- Before sending any text to the LLM, `anonymize()` strips the student's ID (including unpadded), any 7–9-digit numbers, email addresses, full name, and name parts ≥ 2 characters (`[הוסר]`).
- Each submission is reviewed against the exercise's criteria, the lecturer's uploaded solution, and up to 3 randomly sampled anonymised peer submissions, producing per-criterion `met` / `partial` / `missing` status, a comment, and an improvement suggestion, plus class-wide error counts and patterns.
- No numeric grades, scores, percentiles, or student rankings are generated or displayed.
- The lecturer can inspect, edit, or hide any submission's review and edit pattern summaries before clicking **Release** (`POST /api/lecturer/exercises/{id}/release`).

## Consequences
- Students receive constructive, improvement-focused feedback and common class pitfalls only after lecturer verification.
- Scanned image-only PDFs with no extractable text cannot be reviewed by text extraction and are flagged as `no_text` for manual handling.
