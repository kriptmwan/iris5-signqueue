# SignQueue — sign your request, get the right counter

A public-service queue kiosk for Deaf signers, built for the
**IRIS 5 Hackathon (Sign-Speak)**. A Deaf visitor signs one request to the
camera; Sign-Speak **IRIS 5** (`iris.5.glance`) turns it into English; the
signer checks/fixes the transcript on a large high-contrast screen; the
kiosk classifies the need, issues a numbered ticket for the right counter,
and shows the officer a one-line summary. Urgent requests jump the queue.

No interpreter to wait for, no writing notes back and forth, no being
sent to the wrong counter.

## How it uses the Sign-Speak API
- Browser records a ≤15 s webcam clip (`getUserMedia` + `MediaRecorder`).
- The clip is posted to this app's server (`POST /api/recognize`), which
  calls the documented Sign-Speak REST endpoint
  `POST https://api.sign-speak.com/v1/sign/translations` with header
  `Bearer`, JSON `{payload: <base64 video>,
  single_recognition_mode: true, request_class: "BLOCKING",
  model: "iris.5.glance", hint: <kiosk context>}`.
  Docs: https://app.theneo.io/sign-speak/sign-speak-api/api-specifications/restful-asl-recognition.md
- The API key lives **only** in the server environment
  (`SIGNSPEAK_API_KEY`); it is never sent to the browser.
- The returned English + confidence is shown to the signer to confirm or
  edit before any ticket is issued — recognition errors never silently
  become a wrong-counter ticket.

## Run it (judges)
Python 3.10+, standard library only, zero dependencies.

```bash
# Live IRIS 5 mode (uses your Sign-Speak credit):
SIGNSPEAK_API_KEY=<your key> python3 app.py serve
# open http://localhost:8766 , allow camera, record one signed request

# No key? Mock mode still demos the full ticket flow with typed text,
# clearly labelled MOCK in the UI and on the ticket:
python3 app.py serve

python3 app.py demo            # scripted end-to-end flow in terminal
python3 tests/test_signqueue.py  # 6/6 tests
```

Optional env: `SIGNSPEAK_MODEL` (default `iris.5.glance`),
`SIGNSPEAK_ENDPOINT`, `PORT` (default 8766).

## What's inside
- `signqueue.py` — intent classifier (licence/payment/appointment/
  document/help/general), urgent priority, per-category ticket numbers,
  officer summary + large-text user display, `SignSpeakTranscriber`
  (real IRIS 5 adapter), `MockTranscriber` (labelled demo stand-in).
- `app.py` — accessible web UI (large text, high contrast, focus rings,
  aria-live status), webcam capture, `/api/recognize`, `/api/ticket`,
  `/api/queue`, `/api/call-next`, `/api/status`.
- `tests/test_signqueue.py` — 6 tests incl. documented API payload shape
  and prediction/confidence parsing.
- `video/` — demo video builder + rendered demo (≤3 min).

## Accessibility choices
Large type, black/yellow high contrast, keyboard focus visible,
screen-reader live regions, transcript confirmation step, plain-language
counter names, and a no-camera typed fallback.

## Honest status
Built during the hackathon submission period. The IRIS 5 adapter follows
the published API docs and is unit-tested for payload/parsing; a live
end-to-end recognition run needs the entrant's API key in the server env
(credit is active on the portal account). Mock mode is always labelled.
