# Manual Checklist – Acoustic Check-in on Real Phones

Because the acoustic modem (`app/static/modem.js`) depends on real laptop speakers, room acoustics, and phone microphone hardware/OS filters, it is verified on physical devices in addition to the automated HTTP API test suite.

## Pre-test setup
- [ ] App is hosted over valid **HTTPS** (no certificate warning; `getUserMedia` requires a secure context).
- [ ] Lecturer laptop speakers are unmuted and set to ~70–90% volume (do not use Bluetooth headphones).
- [ ] At least two test phones: one **Android (Chrome)** and one **iPhone (Safari)**, plus one phone on **cellular data** (not campus Wi-Fi).

## 1. Lecturer broadcast & diagnostics
- [ ] Open `/lecturer?key=<KEY>`, enter lesson title + expected count, click **התחל שיעור**.
- [ ] Verify the broadcast indicator shows **משדר (high: 18–19.65 kHz)** immediately without an extra start step.
- [ ] On a phone, open `/diag`, tap **התחל מדידה**, and allow microphone access.
- [ ] Verify the sample rate shows `44100` or `48000` Hz, the **high** band signal meter rises cleanly above the noise floor when facing the laptop, and decoded frames match without errors across front, middle, and back rows.

## 2. Student check-in by sound
- [ ] Open `/` on a clean phone. Verify the privacy notice states clearly that the mic listens only for the code and **never records**.
- [ ] Enter an invalid Israeli ID -> verify inline validation blocks submission before sending.
- [ ] Enter a valid Israeli ID + full name, tap **שמור והמשך**, then tap **אני כאן**.
- [ ] Verify listening progress indicator is shown, screen stays awake (Wake Lock), and listening stops immediately on the first valid code.
- [ ] Verify the success screen shows confirmation **without displaying the 6-digit code**.
- [ ] Refresh `/` -> verify it says the student is already checked in and shows the live lesson screen.
- [ ] On the lecturer dashboard, verify count, progress bar, `Method = sound`, `Signal dB`, and live table update within 2 s.
- [ ] Repeat on a second phone over **mobile data** (not Wi-Fi) -> check-in still succeeds.

## 3. Mic permission blocked & "Couldn't hear" fallback
- [ ] Deny microphone permission on a phone, tap **אני כאן** -> verify clear Hebrew instructions explain how to re-enable mic access in browser settings and retry.
- [ ] Cover the phone mic or step out of range and tap **אני כאן** -> verify it times out after ~25 s, displays **לא הצלחתי לשמוע** with **נסה שוב** and **בקש מהמרצה QR**.

## 4. Shared device, late code, band switch, and window close
- [ ] Tap **לא את/ה?** on an already-used phone, enter a second student ID, and check in -> verify BOTH check-ins are accepted and flagged `shared_device` on the dashboard.
- [ ] Cause >40% sound check-in failures/flags (with ≥5 events) -> verify the lesson automatically shifts to **low** band (16–17.65 kHz) and phones in `/diag` and `/` follow the switch mid-lesson.
- [ ] Wait 15 minutes (or close attendance manually) -> verify sound broadcast stops and phones see the **חלון הנוכחות נסגר** message.

## 5. QR fallback & projector isolation
- [ ] Open `/projector?key=<KEY>` on a second window/monitor. Verify it shows only idle state (never attendance, flags, or questions).
- [ ] Toggle QR fallback on the dashboard -> verify QR appears on `/projector` and rotates every 10 s and its URL is not `localhost` (LAN address or `NOCHACH_PUBLIC_URL`).
- [ ] Scan the QR with the phone's built-in camera app -> verify it opens `/?qr=...`, redeems a ticket, checks in (even for a first-time student typing ID+name), and appears with `Method = QR`.
- [ ] Near `planned_end - 5 min`, verify the final QR appears automatically on `/projector`.
