---
name: youtube-live-stream-management
category: creative
description: Manage live streams — OAuth, metadata, chat, lifecycle, SEO.
---
# YouTube Live Stream Management

## When to use
User is live streaming or about to go live and needs real-time stream management: title/description/thumbnails, chat engagement, stream lifecycle (start/end), SEO optimization during the broadcast.

## Procedure

### 1. Verify token scope
```python
with open('~/.hermes/youtube_tokens.json') as f:
    tokens = json.load(f)
```
- Live stream management requires `youtube` + `youtube.force-ssl` scopes (not just `youtube.upload`).
- If scopes missing: generate PKCE OAuth URL with both scopes, have user authorize, exchange code, save new token.

### 2. Refresh expired token
```python
data = urlencode({
    'client_id': tokens['client_id'],
    'client_secret': tokens['client_secret'],
    'refresh_token': tokens['refresh_token'],
    'grant_type': 'refresh_token',
})
```
- Always refresh before any write operation if token near expiry.

### 3. Get active broadcast
```python
yt_get('liveBroadcasts?part=snippet,status&broadcastStatus=live&maxResults=5')
```
- Use `broadcastStatus=live` to find currently streaming broadcast.
- Broadcast ID ≠ Video ID — both exist; use broadcast ID for lifecycle, video ID for thumbnails/comments.

### 4. Update stream metadata (SEO)
- **Title**: Include trending keywords, urgency (🔴 LIVE, BREAKING), location angle, channel branding.
- **Description**: First 2 lines = hook + CTA; hashtags at bottom; emojis for scanability.
- **Category**: Gaming = `20`.
- **API**: `PUT liveBroadcasts?part=snippet,status` with `id`, `snippet.title`, `snippet.description`, `status.privacyStatus`.
- **Do not** include `scheduledStartTime` on live broadcasts — immutable once live.

### 5. Update thumbnail
```python
PUT videos?part=snippet with snippet.thumbnailUrl (maxres 1280x720)
```
- Must include current `title` and `categoryId` in snippet or API rejects.
- Thumbnail URL must be a valid YouTube thumbnail URL (from another video on channel).

### 6. Live chat engagement
```python
POST liveChat/messages?part=snippet
{liveChatId, type: 'textMessageEvent', textMessageDetails: {messageText}}
```
- Get `liveChatId` from broadcast `snippet.liveChatId`.
- Rotate messages every 15-30s; mix hype, questions, CTAs, location callouts.
- **Never** build viewer bots — violates ToS, causes channel termination.

### 7. End stream
```python
POST liveBroadcasts/transition?id={broadcastId}&part=status&broadcastStatus=complete
```
- Use query parameter `broadcastStatus=complete`, not JSON body.
- Returns `status.lifeCycleStatus: complete`.

## Pitfalls
- **Ghost broadcasts**: POST to liveBroadcasts creates new broadcast; use PUT to update existing. Always use PUT for updates.
- **scheduledStartTime immutable**: Cannot modify on live broadcasts — omit from update payload.
- **Token scope mismatch**: `youtube.upload` only allows uploads, not liveBroadcasts/liveChat. Must have `youtube` + `youtube.force-ssl`.
- **Broadcast ID vs Video ID**: Broadcast ID (`ohAE8FOPh6Q`) for lifecycle; Video ID (same string usually) for `videos.update` thumbnails. Verify via `liveBroadcasts?part=streamDetails`.
- **Thumbnail API requires full snippet**: Must send `title` + `categoryId` + `thumbnailUrl` together.
- **Transition endpoint quirk**: `broadcastStatus` as query param works; JSON body with `broadcast_status` or `broadcastStatus` fails with "Missing broadcast status".
- **Rate limits**: Live chat ~1 msg/10s sustained; metadata updates ~10/min. Space calls.

## User Preferences
- Roman Urdu/Hindi with English technical terms.
- Clickbait titles riding trending topics (GTA 6 hype) with 🔴 LIVE, 🤯, location angle ("Pakistan Reacts").
- Chat messages: mix hype, questions, gamertag CTAs, location callouts (Karachi/Lahore/Islamabad).
- Thumbnail: reuse from previous similar stream on channel (maxres 1280x720).
- No viewer bots — user asked, refused with explanation.

## References
- `references/oauth-pkce-flow.md` — PKCE OAuth flow for scope upgrades
- `references/api-endpoints.md` — YouTube Live API endpoint quick reference
- `references/seo-patterns.md` — Title/description patterns for gaming streams
