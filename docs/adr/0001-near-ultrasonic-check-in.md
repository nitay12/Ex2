# ADR-0001: Near-Ultrasonic Acoustic Check-in with Rotating TOTP and QR Fallback

**Status:** Accepted

## Context
Paper attendance sheets and static codes shown on a projector are slow and trivial to share remotely (a photo of a code lets absent students check in). We want effortless, physical-presence check-in on any student smartphone with no app installation, while ensuring no phone is rejected unfairly due to speaker/mic hardware roll-off above 18 kHz.

## Decision
1. The lecturer's laptop broadcasts a 6-digit TOTP class code (HMAC-SHA1, 30 s rotation, per-lesson secret) using an MFSK acoustic modem in the browser (`Web Audio API`).
2. Default band is **high** (`18000 Hz + s × 150 Hz`, 12 symbols: `0–9`, `MARK=10`, `REPEAT=11`). If more than 40% of sound check-in attempts fail or are flagged (minimum 5 events), the server automatically shifts the lesson to the **low** band (`16000 Hz + s × 150 Hz`). The phone listens to both bands simultaneously using `AnalyserNode` (FFT) without `MediaRecorder`, so audio is never recorded.
3. Both the current and previous 30 s TOTP windows are accepted. A previous-window code arriving more than 5 s after rotation receives a `late_code` flag unless verified on campus networks (`NOCHACH_CAMPUS_NETWORKS`). Flags never reject a check-in.
4. A short-lived rotating **QR fallback** (5 s rotation, redeemed for a 3-minute single-use ticket) is available on the projector when toggled by the lecturer, and turns on automatically in the last 5 minutes of the planned lesson duration.

## Consequences
- No app installation or Bluetooth/GPS permissions required; phones never receive the raw code from the server.
- Some older laptops or phones attenuate frequencies above 18 kHz; dual-band listening, automatic shift to 16 kHz, `/diag` signal meter, and the QR fallback cover hardware limitations.
- Phones must keep the screen awake (`Screen Wake Lock API`) while listening.
- Optional lecturer classroom photo cross-validation uses generic YOLO person detection (`YOLOPersonDetector`, class ID `0`, `yolov8n.pt`) without facial recognition, keeping browser webcam access (`Permissions-Policy: camera=()`) disabled.
