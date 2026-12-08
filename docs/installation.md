# Google OAuth and email OTP setup

ELARA exposes a Google sign-in flow:

1. Open \`GET /v1/auth/google/start\` to redirect the browser to Google.
2. Google returns to \`ELARA_GOOGLE_REDIRECT_URI\` at \`/v1/auth/google/callback\`.
3. ELARA validates the one-time OAuth state, exchanges the authorization code, and validates the Google ID token audience, issuer, expiry, and verified email.
4. ELARA emails a six-digit code. The callback returns an \`otp_required\` response containing \`challenge_id\`.
5. Submit \`POST /v1/auth/google/verify-otp\` with \`{"challenge_id":"...","code":"123456"}\`. Only successful OTP verification issues the ELARA bearer token.

## Required environment variables

- \`ELARA_GOOGLE_CLIENT_ID\`: OAuth 2.0 Web application client ID.
- \`ELARA_GOOGLE_CLIENT_SECRET\`: OAuth 2.0 client secret. Keep it outside source control.
- \`ELARA_GOOGLE_REDIRECT_URI\`: exact callback URL registered in Google Cloud Console.
- \`ELARA_SMTP_HOST\`: SMTP server hostname.
- \`ELARA_SMTP_PORT\`: SMTP STARTTLS port (default \`587\`).
- \`ELARA_SMTP_USERNAME\`: SMTP account username.
- \`ELARA_SMTP_PASSWORD\`: SMTP account password or app password.
- \`ELARA_SMTP_FROM\`: optional sender address; defaults to SMTP username.
- \`ELARA_DATA_DIR\`: optional persistent data directory; defaults to \`data\`.

The Google OAuth consent screen must request only \`openid email profile\`. Register the exact redirect URI in Google Cloud Console. Use a trusted HTTPS callback URL outside local development.

OTP codes expire after 10 minutes and allow at most five verification attempts. OAuth state is single-use and expires after 10 minutes. The Google callback and OTP verification endpoints are public endpoints by design; the rest of the API remains protected by the existing authentication middleware.

This backend currently returns the OTP challenge as JSON from the callback. The dashboard frontend still needs to present the OTP entry screen and store the returned bearer token securely.
