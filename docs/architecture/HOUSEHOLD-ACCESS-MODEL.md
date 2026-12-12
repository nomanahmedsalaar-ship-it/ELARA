# ELARA Household Access Model

**Status:** Product/architecture decision  
**Decision date:** 2026-12-12  
**Deployment target:** One ELARA server on a household-owned host (initial target: HP Z440), accessed from phones and PCs through a browser on the same home Wi-Fi.

## 1. Deployment shape

- ELARA is installed and runs on the HP Z440 as the household's central server.
- Family members do not need to install a separate Android or desktop app for the initial household experience.
- Any phone or PC browser on the same home network can open the ELARA web interface using the server's LAN address.
- The host must be configured to listen on the household LAN interface, not only loopback.
- Local-network access is the initial supported remote-access boundary. Internet access from outside the home is a separate, explicitly secured future capability; do not expose the service directly to the public internet by default.

## 2. First-user administrator bootstrap

- The first successfully registered Google/Gmail identity becomes the initial administrator.
- Subsequent Google-linked family identities are regular household members unless the administrator explicitly changes their role.
- Only administrators can configure shared AI providers, manage household settings, and perform administrative actions.
- Provider credentials remain in the encrypted central provider store and must never be shown to regular members or unauthenticated visitors.

## 3. Two browser experiences

### A. Household guest mode (same Wi-Fi, no login)

A browser on the home Wi-Fi may use a limited shared household experience without signing in.

Allowed capabilities are limited to non-personal household tasks and shared household information that the household has explicitly made available. ELARA may proactively surface shared reminders, household notices, and general suggestions in this shared surface.

Guest mode must not:
- Read or write any member's private conversations or personal memories.
- Access Gmail, WhatsApp, personal calendars, private files, or other account-linked data.
- Start, inspect, or control a member's WhatsApp session.
- View provider credentials, admin settings, account management, or audit details.
- Perform privileged, destructive, financial, or external side-effect actions without an authenticated identity and the required approval.

Guest mode must not be treated as proof of a person's identity merely because a request came from the home Wi-Fi. LAN presence is a network boundary, not user authentication.

### B. Authenticated family mode (Google/Gmail login)

After a family member signs in with their own Google account:
- ELARA resolves the request to that member's stable account identity.
- Conversations, memory, preferences, and account-linked integrations are isolated per member.
- The member may explicitly connect their own WhatsApp account through their authenticated dashboard and QR pairing flow.
- WhatsApp messages, QR/session state, and actions remain scoped to that member.
- Shared household data may be visible according to household permissions, but private member data is never implicitly shared.

## 4. Proactive household behavior

- Proactive household notices belong to the shared household surface, not to a member's private chat or memory by default.
- A proactive item derived from personal data must remain private to its owner unless that owner explicitly shares it with the household.
- Guest-mode proactive behavior may use only shared household context and non-sensitive system information.
- Notifications and background jobs must carry an explicit scope (household or member); never infer scope from whichever user most recently interacted with ELARA.

## 5. Authorization and security invariants

1. Every request is classified as either unauthenticated household guest or authenticated member/admin.
2. Guest mode receives a dedicated least-privilege capability set; it is not an authentication bypass.
3. Member-owned resources are always queried with the authenticated owner identity.
4. Admin-only provider and household management routes remain admin-only.
5. Google OAuth identity is used for sign-in; WhatsApp linking is a separate, explicit per-member opt-in.
6. CSRF, origin validation, session expiry/revocation, rate limiting, and audit logging apply to the relevant browser and API flows.
7. LAN-only access must be enforced/documented as a deployment boundary, not assumed to make every action safe.
8. No private data or credentials may enter guest-mode responses, logs, proactive announcements, or shared caches.

## 6. Acceptance tests required before household release

- First Google user is admin; later Google users are not admin by default.
- Two authenticated members cannot read or mutate each other's conversations, memories, WhatsApp state, or account settings.
- Unauthenticated LAN guest can use only the explicitly allowed household capabilities.
- Guest requests cannot reach private memory, Gmail, WhatsApp, admin/provider configuration, or member conversation endpoints.
- A private-data-derived proactive event is not delivered to the shared household surface without explicit sharing.
- A household-scoped proactive event is visible to permitted household browsers and contains no member-private data.
- WhatsApp QR pairing and session recovery are scoped to the authenticated Google-linked member.
- Non-LAN or untrusted origins cannot silently gain household guest privileges.
- Privileged actions require authentication and any applicable explicit approval.

## 7. Delivery sequence

1. Complete M2 core assistant work without weakening current authentication, ownership, Guardian, or memory-consent controls.
2. Implement the limited household guest capability model and browser experience with explicit authorization tests.
3. Complete per-member Google login and WhatsApp opt-in/pairing integration.
4. Add household-scoped proactive events and notifications with privacy/scope tests.
5. Validate the full flow on the HP Z440 and multiple phone/PC browsers on the same Wi-Fi.

## 8. Explicit non-goals for the first household release

- No requirement to install an Android app.
- No automatic access to personal accounts merely because a device is on the home Wi-Fi.
- No public internet exposure or unauthenticated remote access.
- No sharing of private conversations or memories between family members.
