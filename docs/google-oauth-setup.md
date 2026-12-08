# Google OAuth and email OTP setup

ELARA's browser sign-in flow uses Google OAuth followed by email OTP verification:

1. The browser opens `GET /v1/auth/google/start`.
2. ELARA creates a short-lived, single-use OAuth state, stores only its hash, and sets a browser-bound HttpOnly state cookie.
3. Google returns to the exact `ELARA_GOOGLE_REDIRECT_URI` at `/v1/auth/google/callback`.
4. ELARA checks the state cookie and stored state, exchanges the authorization code, and validates the Google ID token audience, issuer, expiry, and verified email.
5. ELARA emails a six-digit code and redirects the browser to `/ui/` with `otp_challenge` and `otp_email` query parameters.
6. The browser submits `POST /v1/auth/google/verify-otp` with JSON `{"challenge_id":"...","code":"123456"}`.
7. A valid code is single-use, expires after 10 minutes, and is limited to five attempts. Successful verification issues the ELARA browser session as an HttpOnly cookie. Browser JavaScript should rely on the cookie rather than persist the access token in web storage.

The first successfully created account becomes the initial administrator. Later Google accounts follow the account approval policy; successful Google and OTP verification does not bypass administrator approval for a pending account.

## Required environment variables

- `ELARA_GOOGLE_CLIENT_ID`: OAuth 2.0 Web application client ID.
- `ELARA_GOOGLE_CLIENT_SECRET`: OAuth 2.0 client secret. Keep it outside source control.
- `ELARA_GOOGLE_REDIRECT_URI`: exact callback URL registered in Google Cloud Console.
- `ELARA_SMTP_HOST`: SMTP server hostname.
- `ELARA_SMTP_PORT`: SMTP STARTTLS port (default `587`).
- `ELARA_SMTP_USERNAME`: SMTP account username.
- `ELARA_SMTP_PASSWORD`: SMTP account password or app password.
- `ELARA_SMTP_FROM`: optional sender address; defaults to SMTP username.
- `ELARA_DATA_DIR`: optional persistent data directory; defaults to `data`.

## Google Cloud Console

Create an OAuth 2.0 Client ID with application type **Web application**. Add the exact HTTPS callback URL to Authorized redirect URIs, for example:

```text
https://elara.example.com/v1/auth/google/callback
```

Request only the `openid email profile` scopes. Use a trusted HTTPS hostname and valid certificate for sign-in from other devices. Do not use a plain HTTP LAN address as the production OAuth callback. The callback cookie is marked Secure when the configured redirect URI uses HTTPS.

## Operational notes

- OAuth state expires after 10 minutes and is single-use.
- OTP challenges expire after 10 minutes and allow at most five verification attempts.
- The OAuth callback and OTP verification endpoint are public by design; protected account and admin APIs still require authentication.
- SMTP delivery and a real Google OAuth exchange require valid deployment credentials and must be verified in a live deployment. Automated tests mock these external services.
- Keep Google client secrets, SMTP credentials, and `ELARA_JWT_SECRET` out of Git, screenshots, and shared logs.
