# ADR-0004: Hosted online with FastAPI and SQLite

## Status

Accepted

## Context

The POC runs on the lecturer's PC with a self-signed certificate. Every phone shows a certificate warning, and campus Wi-Fi may stop phones reaching the PC. The real app also needs file uploads, LLM calls and data that survives a restart.

## Decision

- Host the app online with a real HTTPS certificate. The lecturer's browser plays the sound; phones connect over any network.
- Python with FastAPI, SQLite for storage, and plain HTML and JS pages with no frontend framework. `modem.js` is reused from the POC.
- One LLM provider with a server-side key for every LLM feature.

## Consequences

- No certificate warnings and no dependence on the room's network layout.
- SQLite is enough for one lecturer and one course; more would need a server database.
- The exact host must be tested for real and goes in the tools report.
- The app needs internet in class, so the demo needs a fallback plan (part of the open demo-scope decision).
