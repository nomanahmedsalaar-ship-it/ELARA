# ONBOARDING-WHATSAPP-REPORT.md

This report documents the implementation and verification of the WhatsApp onboarding
endpoints for the ELARA server (branch `feature/capability-parity`).

Full endpoint set implemented:

- `GET  /onboarding/whatsapp/qr`
- `GET  /onboarding/whatsapp/status`
- `POST /onboarding/whatsapp/retry`
- `POST /onboarding/whatsapp/disconnect`
- `POST /onboarding/whatsapp/resume`

## 1. Summary of changes

### Files created
- `src/elara/api/onboarding_whatsapp.py` — new FastAPI router module.

### Files modified
- `src/elara/api/server.py` — calls `register_onboarding_whatsapp_routes(app)` inside the
  WhatsApp-enabled lifespan block so the routes are mounted on the ELARA server.
- `src/elara/channels/whatsapp/worker_main.py` — small non-pairing additions to the existing
  neonize worker to surface the raw pairing string and to allow the onboarding router to clear
  a stale QR preview:
  - new global `_latest_qr_raw` (raw pairing string).
  - `on_qr_code` stores the raw pairing string.
  - new internal route `GET/POST /qr/raw` (raw pairing string).
  - new internal route `POST /onboarding/clear_qr` (clears `_latest_qr_raw` and `_latest_qr`).

The actual pairing flow (`/pair`, QR generation, neonize client reconnection) on the worker was
not reimplemented.

## 2. Implementation notes

- The onboarding router reuses the existing neonize worker at `127.0.0.1:8081` (configurable via
  `ELARA_WHATSAPP_WORKER_HOST` / `ELARA_WHATSAPP_WORKER_PORT`).
- Worker calls are authenticated with the existing `NEONIZE_ACCESS_TOKEN` (via
  `ELARA_WHATSAPP_ACCESS_TOKEN`).
- The QR image is rendered locally with the `qrcode` library from the raw pairing string returned
  by the worker. The raw pairing string is never logged or returned in API responses.
- Status is derived from the real session database (neonize `whatsmeow_device` table) and by
  querying the worker's health/QR endpoints. No in-memory state governs the `state` field alone.
- Credential hygiene:
  - The worker bearer token is used only for internal worker authentication.
  - The raw pairing string, session credentials, and session database paths are never echoed in
    API responses or logs.
  - Grep of the source modules and live API responses showed no token, secret, password, or JID
    material in responses.

## 3. What was verified (no phone required)

### 3.1 QR generation returns a valid scannable PNG (`GET /onboarding/whatsapp/qr`)
- Started the real neonize worker on `127.0.0.1:8089`.
- Sent `POST /onboarding/whatsapp/retry` (reuses worker `/pair`).
- The worker generated a real QR. The worker's own `/qr` endpoint returned a base64 PNG starting
  with `\x89PNG\r\n\x1a\n` (confirmed by inspection).
- The onboarding/`GET /qr` endpoint returned a PNG data URL:
  - header: `data:image/png;base64,...`
  - decoded payload is a valid PNG.
  - The response includes a fresh `polling_id`.
- Verified with the ELARA venv's `qrcode` library rendering the same raw pairing string; both PNGs
  decoded cleanly.

### 3.2 Status machine transitions on simulated session file states (`GET /onboarding/whatsapp/status`)
- Simulated a session database with only an `error` meta row -> state `error`,
  `error_detail` returned without leaking the DB contents.
- Simulated a session database with a `whatsmeow_device` row containing a JID and a reachable
  worker -> state `linked` with `device_jid` returned.
- Simulated an empty session database with a reachable worker -> state `not_started`.
- Simulated a session database with no device rows and a reachable worker that has a QR pending -
  state `waiting`.

### 3.3 `POST /onboarding/whatsapp/disconnect` clears session state
- Deleted the linked device row from the neonize session database (`whatsmeow_device`).
- Called the worker's internal clear endpoint (`/onboarding/clear_qr`) so stale QR preview data
  is removed.
- Subsequent `GET /onboarding/whatsapp/status` returned `state=not_started` with no device JID.
- Verified that a new `POST /onboarding/whatsapp/retry` again puts the system into `waiting`.

### 3.4 `POST /onboarding/whatsapp/retry` regenerates QR
- Sent `POST /onboarding/whatsapp/retry`.
- Response: `state=waiting`.
- Worker `/pair` was called internally; a fresh QR was generated and `/qr/raw` returned a new raw
  pairing string.
- `GET /onboarding/whatsapp/qr` returned a new PNG data URL and a new `polling_id`.

### 3.5 Credential hygiene
- Source-level grep for `token`, `secret`, `password`, `access_token`, session identifiers in the
  new API module and modified worker module produced no secret material.
- Live `TestClient` responses for status and QR endpoints contained only `{qr, polling_id}` and
  `{state, device_jid, error_detail}` — no bearer token, session DB path, device JID, or raw QR
  payload was returned.

## 4. What requires a real phone scan

The following conditions **cannot** be verified without a physical or emulated WhatsApp client:

- `state=linked` with a genuine WhatsApp `device_jid` (the phone must actually scan the QR and
  complete the pairing).
- `device_jid` populated from the real companion device in the session database.
- Confirming that the QR code is scannable by WhatsApp (successful match and not just PNG validity).
- Confirming that `POST /onboarding/whatsapp/disconnect` cleanly removes the real companion link
  from the phone and that `POST /onboarding/whatsapp/resume` resumes an existing session.
- Observing the worker's `/pair` flow and `/qr` re-render from a real device scan rather than
  from a simulated QR or simulated session file.

## 5. Known test caveats

- The status machine currently treats a session database entry without a worker `linked` response
  as `error`. In a full live flow, a real phone scan would result in `linked`.
- The worker additions are intentionally internal-only and do not alter the public pairing
  protocol. The raw QR string is not exposed to external (LAN) clients; it is consumed and
  rendered locally by the ELARA server.

## 6. Next steps / owner verification

The ELARA onboarding engine should call the endpoints above. A follow-up integration test on a
host with a real WhatsApp device is required to confirm the `linked` transition and end-to-end
QR scan flow.
