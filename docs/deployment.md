# Deployment and first-run authentication

This guide covers the Google sign-in and first-admin setup used by the current onboarding work. It does not replace the general [installation guide](installation.md).

## 1. Create Google OAuth credentials

1. Open the Google Cloud Console and select or create the project that will own ELARA's OAuth client.
2. Configure the OAuth consent screen and add the intended users as test users while the application is in testing mode.
3. Create an OAuth 2.0 **Web application** client.
4. Add the exact public callback URL to **Authorized redirect URIs**:

   `https://YOUR_ELARA_HOST/v1/auth/google/callback`

5. Keep the client ID and client secret private. Do not commit them to the repository, paste them into issue reports, or expose them in frontend configuration.

For local development over plain HTTP, use the exact local callback URL that the running ELARA instance will receive and ensure the OAuth client configuration permits that development origin. Production deployments should use HTTPS.

## 2. Configure ELARA environment

Set these variables in the service's protected environment or secret manager:

| Variable | Required | Purpose |
|---|---:|---|
| `ELARA_GOOGLE_CLIENT_ID` | Yes | Google OAuth web client ID |
| `ELARA_GOOGLE_CLIENT_SECRET` | Yes | Google OAuth client secret |
| `ELARA_GOOGLE_REDIRECT_URI` | Yes | Exact callback URL registered in Google Cloud Console |

The redirect URI must match exactly in all three places: Google Cloud Console, the ELARA environment, and the URL used by the browser. Restart the ELARA service after changing environment variables.

Do not put secrets in `.env` files that are committed to Git. Restrict access to the deployment secret store and rotate any credential that may have been exposed.

## 3. Complete first-run setup

1. Open ELARA in a fresh browser session.
2. Sign in with Google. A verified Google email is required.
3. The first verified Google account is assigned the initial administrator role.
4. In the admin setup screen, select a supported provider and enter its required connection details.
5. Save the provider configuration, then run **Test connection**.
6. ELARA unlocks the dashboard and chat only after a real provider request succeeds.

Other authenticated accounts remain on the waiting screen until the administrator completes provider verification. A failed provider test must not unlock chat.

## 4. Provider credentials

Provider credentials are configured through ELARA's admin setup interface, not through frontend build-time variables. Use credentials and endpoint details supplied by the provider. Never commit API keys or include them in screenshots, logs, support requests, or public workflow output.

Supported setup options in this onboarding flow include Gemini, FreeLLM, Magnitude, and Ollama. The fields differ by provider; follow the labels shown in the running setup screen. Ollama must be reachable from the ELARA server, not merely from the administrator's phone or browser.

A successful test is a live inference request. Merely saving a provider name or API key is not sufficient.

## 5. Security and operational checks

- Serve production ELARA over HTTPS.
- Keep Google client secrets and provider API keys in protected server-side storage.
- Do not enable guest access by changing undocumented settings. Guest access is intentionally disabled by default in this onboarding work.
- Confirm that unauthenticated password registration is not being used as the first-admin bootstrap path.
- Test a failed provider connection and confirm the dashboard/chat remain locked.
- Test a second Google account and confirm it waits for administrator approval/setup as intended.
- Back up persistent ELARA data using the supported backup workflow before upgrades.

## 6. Troubleshooting

- **Google start reports missing configuration:** confirm all three `ELARA_GOOGLE_*` variables are present in the service environment and restart the service.
- **Google redirect URI error:** compare the full callback URL, including scheme, hostname, port, and path, character-for-character across Google Cloud Console and ELARA configuration.
- **Google callback state error:** restart sign-in from the same browser tab/session; do not reuse an old callback URL.
- **Provider test fails:** check server-side network access, provider credentials, model name, and provider endpoint. The API intentionally avoids returning upstream secrets or raw provider errors.
- **Dashboard remains locked:** inspect the admin setup readiness state and complete a successful provider connection test. Do not bypass the readiness guard.

## Release gate

A configured OAuth client is not proof of a working deployment. Before calling a release ready, complete a real browser test from a clean session through Google sign-in, first-admin setup, provider save, successful live provider test, and dashboard/chat access. Also verify a failed provider test and a second-user waiting state.
