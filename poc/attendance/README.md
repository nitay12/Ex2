# Ultrasonic attendance POC

The lecturer's PC broadcasts a rotating TOTP code as near-inaudible tones. Students tap "I'm here", the phone decodes the code through the microphone, and the server checks it.

## Run

```bash
python server.py
```

You only need Python 3.10+ and `openssl`, which comes with Git for Windows. On first run the server creates a self-signed certificate in `certs/`. Phones only allow microphone access over HTTPS, which is why the certificate is needed.

The server prints two URLs:

- **Lecturer** (on the PC): `https://localhost:8443/lecturer`. A key is needed only from another device; it is saved in `lecturer_key.txt` and keeps students from reading the code over the API.
- **Student** (on the phone, same Wi-Fi): `https://<pc-lan-ip>:8443/`. The lecturer page also shows it as a QR code.

Both browsers show a certificate warning. Accept it with Advanced, then Proceed. If Windows Firewall asks about Python, allow it on private networks.

Options: `--port`, `--step` (TOTP window, default 30 s), and `--http` (plain HTTP, which only lets the mic work on localhost).

## How it works

- **TOTP:** HMAC-SHA1 over `time // step`, giving a 6-digit code (RFC 6238). The server accepts the current and the previous window.
- **Modem** (`static/modem.js`): MFSK. Digit *d* is a tone at `base + d * 150 Hz`, and a start marker is `base + 1500 Hz`. Each frame is the marker, 6 digits and a weighted checksum digit, with an 80 ms gap after each tone so repeated digits are distinguishable. One frame lasts about 2 s and repeats continuously.
- **Receiver:** a Web Audio `AnalyserNode` (FFT size 1024) is sampled every 10 ms. Each sample picks the strongest tone above the noise floor; the result is smoothed by a mode filter, and the runs are segmented into symbols. Echo cancellation, noise suppression and AGC are turned off, because they filter out ultrasound.
- **Bands:** ultrasonic 18-19.5 kHz (default), near-ultrasonic 16-17.5 kHz, and audible 1.5-3 kHz for debugging. Switch between them on the lecturer page.

The student page has a **Signal debug** panel that shows per-tone levels and the decoded symbols.

## Testing in a room

Tap **Test signal** on the phone and walk around. It listens without checking in and shows two numbers:

- **dB above noise:** how far the tones stand out from the background. It is a ratio, so it compares fairly across phones, unlike raw volume.
- **Decoded X of Y rounds:** how many code broadcasts were heard correctly. This is the number that decides whether check-in works.

| Reading | Label | Loopback result (rounds decoded) |
|---|---|---|
| 0 dB | No signal | 0 of 6 |
| below 15 dB | Too weak | 1 of 6 at 14.5 dB |
| 15-20 dB | Borderline | 7 of 6 at 19 dB (one extra round fit in the window) |
| 20-30 dB | Good | 6 of 6 |
| 30 dB and up | Strong | 6 of 6 |

These thresholds come from a simulated signal with white noise, not a real room. Check them against the decoded count in the room.

Each check-in also records the signal and the seconds it took. Both appear on the lecturer table and in the CSV.
