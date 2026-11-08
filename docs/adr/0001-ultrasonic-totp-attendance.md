# ADR-0001: Ultrasonic TOTP attendance, flagged not rejected

## Status

Accepted

## Context

Attendance is the main feature and must be automatic. A code on the projector can be photographed and sent to friends outside the room. Sound only carries as far as the room, and a phone mic can hear it without any pairing.

## Decision

- The lecturer's browser plays a rotating 6-digit TOTP code (30 s step) as MFSK tones at 18–19.5 kHz. The student's phone decodes it through the mic and sends it with their ID. The server accepts the current and previous windows.
- The mic listens only until it hears a valid code, and never records.
- A **QR fallback** with a code that changes every few seconds is shown only when the lecturer opens it. Those check-ins are marked "QR".
- Suspicious check-ins (a late previous-window code; one device checking in several IDs) are **flagged for the lecturer, never rejected automatically**.

## Consequences

- Works with no installation and no pairing, and the code can't simply be forwarded from outside the room. It can still be relayed live (a phone call, for example), so it's a strong deterrent, not proof.
- Laptop speakers and some phones roll off above 18 kHz, which is why the near-ultrasonic band and the QR fallback exist.
- The phone's screen must stay on while listening, because browsers throttle background timers.
- False flags cost the lecturer a glance, while false rejections would cost a student their attendance, so flags were chosen.
- The POC in `poc/attendance/` shows the modem works on real phones.
