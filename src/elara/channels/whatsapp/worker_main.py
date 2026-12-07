#!/usr/bin/env python3
"""
neonize Worker Main Entry Point.

Runs as a subprocess managed by WorkerSupervisor.
Exposes HTTP/WS API for FastAPI to send/receive WhatsApp messages.

Environment Variables:
- NEONIZE_SESSION_DB: Path to SQLite session database
- NEONIZE_MEDIA_DIR: Directory for media files
- NEONIZE_HOST: Host to bind (default 127.0.0.1)
- NEONIZE_PORT: Port to bind (default 8081)
- NEONIZE_ACCESS_TOKEN: Bearer token for API auth
- NEONIZE_LOG_LEVEL: Log level (default INFO)
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
from contextlib import contextmanager
import json
import logging
import os
import sqlite3
import signal
import subprocess
import sys
import tempfile
import threading
import shutil
import time
from pathlib import Path
from typing import Optional
import threading

import time
from aiohttp import web
from neonize.client import NewClient
from neonize.events import ConnectedEv, MessageEv, PairStatusEv, DisconnectedEv
from neonize.utils.message import extract_text, get_message_type
from elara.channels.whatsapp.worker import constant_time_token_matches

# Configure logging
log_level = os.getenv("NEONIZE_LOG_LEVEL", "INFO")
logging.basicConfig(
    level=getattr(logging, log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("neonize.worker")

# Global client instance
_client: Optional[NewClient] = None
_is_connected = False  # True only after the WhatsApp ConnectedEv arrives
_last_disconnected_at: Optional[float] = None
_RECONNECT_GRACE_SECONDS = 120
_app: Optional[web.Application] = None
_runner: Optional[web.AppRunner] = None
_shutdown_event = asyncio.Event()
_latest_qr_raw: Optional[str] = None  # Raw pairing string from neonize callback
_latest_qr: Optional[str] = None  # Base64 PNG
_sent_message_ids: set[str] = set()  # Track ELARA's own replies to avoid loops
_delivery_progress: dict[str, tuple[float, set[int]]] = {}
_delivery_progress_lock = threading.Lock()
_delivery_async_locks: dict[str, asyncio.Lock] = {}
_DELIVERY_PROGRESS_TTL_SECONDS = 3600
_DELIVERY_PROGRESS_MAX_ENTRIES = 512
_qr_lock = threading.Lock()

# Auth token
ACCESS_TOKEN = os.getenv("NEONIZE_ACCESS_TOKEN", "")


def require_auth(request: web.Request) -> bool:
    """Check Authorization header."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return False
    token = auth[7:].strip()
    return constant_time_token_matches(token, ACCESS_TOKEN)


async def auth_middleware(app, handler):
    """Middleware to enforce bearer token auth."""
    async def middleware(request):
        # Health check doesn't require auth
        if request.path == "/health":
            return await handler(request)
        
        if not require_auth(request):
            return web.json_response(
                {"error": "Unauthorized", "detail": "Invalid or missing bearer token"},
                status=401,
            )
        return await handler(request)
    return middleware


async def health_handler(request: web.Request) -> web.Response:
    """Report process, WhatsApp connection, and QR readiness separately."""
    global _client, _is_connected
    with _qr_lock:
        qr_ready = bool(_latest_qr)
    if _is_connected:
        state = "connected"
    elif qr_ready:
        state = "waiting_for_qr"
    elif _last_disconnected_at is not None:
        elapsed = max(0.0, time.monotonic() - _last_disconnected_at)
        state = "reconnecting" if elapsed < _RECONNECT_GRACE_SECONDS else "disconnected"
    else:
        state = "connecting"
    return web.json_response({
        "status": state,
        "connection_state": state,
        "connected": _is_connected,
        "qr_ready": qr_ready,
        "client_initialized": _client is not None,
        "service": "neonize-worker",
    })


async def qr_raw_handler(request: web.Request) -> web.Response:
    """Get the raw WhatsApp pairing string for QR preview."""
    global _latest_qr_raw
    with _qr_lock:
        raw = _latest_qr_raw
    if not raw:
        return web.json_response({"error": "No QR data available"}, status=404)
    return web.json_response({"qr_raw": raw})


async def onboarding_clear_qr_handler(request: web.Request) -> web.Response:
    """Clear internal onboarding QR preview data.

    Used by the onboarding disconnect endpoint to ensure stale QR previews
    are not resurfaced after a disconnect.
    """
    global _latest_qr_raw, _latest_qr
    with _qr_lock:
        _latest_qr_raw = None
        _latest_qr = None
    return web.json_response({"state": "ok"})


async def qr_handler(request: web.Request) -> web.Response:
    """Get current QR code (base64 PNG)."""
    global _latest_qr
    with _qr_lock:
        qr = _latest_qr
    if not qr:
        return web.json_response({"error": "No QR code available"}, status=404)
    return web.json_response({
        "qr": qr,
        "format": "png",
        "encoding": "base64",
    })


async def send_handler(request: web.Request) -> web.Response:
    """Send text message."""
    global _client
    
    if not _client:
        return web.json_response({"error": "Client not connected"}, status=503)
    
    try:
        data = await request.json()
        chat_id = data.get("chatId")
        message = data.get("message")
        
        if not chat_id or not message:
            return web.json_response(
                {"error": "chatId and message required"},
                status=400,
            )
        
        # Send message
        _client.send_message(chat_id, message)
        
        return web.json_response({"status": "sent", "chatId": chat_id})
    except Exception as e:
        logger.error("Send failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def send_media_handler(request: web.Request) -> web.Response:
    """Send media (image, video, document, voice)."""
    global _client
    
    if not _client:
        return web.json_response({"error": "Client not connected"}, status=503)
    
    try:
        # Multipart form data
        reader = await request.multipart()
        
        chat_id = None
        media_type = None
        caption = ""
        file_name = None
        file_data = None
        
        async for part in reader:
            name = part.name  # type: ignore[attr-defined]
            if name == "chatId":
                chat_id = await part.text()
            elif name == "mediaType":
                media_type = await part.text()
            elif name == "caption":
                caption = await part.text()
            elif name == "fileName":
                file_name = await part.text()
            elif name == "file":
                file_data = await part.read()
        
        if not chat_id or not media_type or not file_data:
            return web.json_response(
                {"error": "chatId, mediaType, and file required"},
                status=400,
            )
        
        # Save to temp file
        import tempfile
        suffix = Path(file_name or "media").suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(file_data)
            tmp_path = tmp.name
        
        try:
            if media_type == "image":
                _client.send_image(chat_id, tmp_path, caption=caption)
            elif media_type == "video":
                _client.send_video(chat_id, tmp_path, caption=caption)
            elif media_type == "document":
                _client.send_document(chat_id, tmp_path, file_name=file_name or "document", caption=caption)
            elif media_type == "audio":
                # Voice note (ptt)
                _client.send_audio(chat_id, tmp_path, ptt=True)
            else:
                return web.json_response(
                    {"error": f"Unknown mediaType: {media_type}"},
                    status=400,
                )
            
            return web.json_response({"status": "sent", "chatId": chat_id})
        finally:
            # Clean up temp file
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
                
    except Exception as e:
        logger.error("Send media failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def pair_handler(request: web.Request) -> web.Response:
    """Trigger QR re-pairing by reconnecting with new_device=True."""
    global _client, _is_connected
    if not _client:
        return web.json_response({"error": "Client not initialized"}, status=503)
    if _is_connected:
        return web.json_response({"error": "WhatsApp is already connected"}, status=409)

    try:
        # Disconnect existing connection to force fresh QR
        with _qr_lock:
            global _latest_qr_raw, _latest_qr
            _latest_qr_raw = None
            _latest_qr = None
        _client.disconnect()
        _is_connected = False
        # Wait a moment for disconnect to complete
        await asyncio.sleep(1)
        # Reconnect with new_device=True by creating fresh client
        asyncio.create_task(_force_new_device())
        return web.json_response({"status": "pairing_queued"})
    except Exception as e:
        logger.error("Pair failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def _force_new_device():
    """Create a fresh neonize client and reconnect with new_device=True."""
    global _client
    try:
        session_db = Path(os.getenv("NEONIZE_SESSION_DB", "~/.elara/whatsapp/session.db")).expanduser()
        logger.info("Reinitializing neonize client with new_device=True: %s", session_db)

        # Create new client with fresh session
        _client = NewClient(str(session_db), new_device=True)

        # Re-register all event handlers
        _client.event(ConnectedEv)(_wrap_async_handler(on_connected))
        _client.event(DisconnectedEv)(_wrap_async_handler(on_disconnected))
        _client.event(PairStatusEv)(_wrap_async_handler(on_pair_status))
        _client.event(MessageEv)(_wrap_async_handler(on_message))
        _client.event.qr(on_qr_code)

        # Connect (blocking)
        logger.info("Reconnecting to WhatsApp with new_device=True...")
        await asyncio.to_thread(_client.connect)
        await _client.idle()
    except Exception as e:
        logger.error("Force new device failed: %s", e)


# Event handlers
def _clear_qr_state() -> None:
    """Invalidate both QR representations so an old pairing code is never reused."""
    global _latest_qr_raw, _latest_qr
    with _qr_lock:
        _latest_qr_raw = None
        _latest_qr = None


async def on_connected(_client: NewClient, event: ConnectedEv):
    global _is_connected, _last_disconnected_at
    _is_connected = True
    _last_disconnected_at = None
    _clear_qr_state()
    logger.info("WhatsApp connected; pairing QR invalidated")


async def on_disconnected(_client: NewClient, event: DisconnectedEv):
    global _is_connected, _last_disconnected_at
    _is_connected = False
    _last_disconnected_at = time.monotonic()
    _clear_qr_state()
    logger.warning("WhatsApp disconnected; reconnect grace started: %s", event)


async def on_pair_status(_client: NewClient, event: PairStatusEv):
    logger.info("Pair status: %s", event)


def on_qr_code(_client: NewClient, qr_data):
    """Render and publish a pairing QR unless the client is already connected.

    Neonize invokes this from a synchronous Go/ctypes callback. Rendering is
    done before taking the lock; the final connected check and publication are
    atomic with ConnectedEv's QR invalidation.
    """
    global _latest_qr, _latest_qr_raw
    try:
        import segno, io
        qr_str = (
            qr_data.decode("utf-8", errors="replace")
            if isinstance(qr_data, bytes)
            else str(qr_data)
        )
        qr = segno.make_qr(qr_str)
        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=6)
        png_data = buf.getvalue()
        encoded = base64.b64encode(png_data).decode("ascii")
        with _qr_lock:
            if _is_connected:
                _latest_qr_raw = None
                _latest_qr = None
                return
            _latest_qr_raw = qr_str
            _latest_qr = encoded
        logger.info(
            "QR code rendered (%d PNG bytes -> %d b64 chars), ready for pairing",
            len(png_data),
            len(encoded),
        )
    except Exception as e:
        logger.error("Failed to render QR code: %s", e)
        raw = (
            qr_data.decode("utf-8", errors="replace")
            if isinstance(qr_data, bytes)
            else str(qr_data)
        )
        fallback = base64.b64encode(
            qr_data if isinstance(qr_data, bytes) else raw.encode()
        ).decode("ascii")
        with _qr_lock:
            if _is_connected:
                _latest_qr_raw = None
                _latest_qr = None
                return
            _latest_qr = fallback
            _latest_qr_raw = raw


def _is_voice_note_message(message) -> bool:
    """Return True only for WhatsApp push-to-talk audio messages."""
    audio_message = getattr(message, "audioMessage", None)
    if audio_message is None:
        audio_message = getattr(message, "AudioMessage", None)
    if audio_message is None:
        return False
    return bool(
        getattr(audio_message, "ptt", False)
        or getattr(audio_message, "PTT", False)
    )


MAX_WHATSAPP_INBOUND_VOICE_BYTES = 15 * 1024 * 1024


def _download_message_media(client, message, *, max_bytes: int | None = None) -> bytes:
    """Download a Neonize media message and optionally enforce a byte limit."""
    downloader = getattr(client, "download_any", None)
    if not callable(downloader):
        raise RuntimeError("Neonize client does not provide download_any")
    media_data = downloader(message)
    if not isinstance(media_data, (bytes, bytearray)) or not media_data:
        raise ValueError("WhatsApp media download returned invalid data")
    if max_bytes is not None and len(media_data) > max_bytes:
        raise ValueError("WhatsApp media exceeds configured size limit")
    return bytes(media_data)


async def on_message(client: NewClient, event: MessageEv):
    """Handle incoming messages and forward to FastAPI webhook."""
    try:
        msg = event.Message
        info = event.Info
        
        # Extract JID properly from protobuf types.JID
        def extract_jid(jid_obj):
            if not jid_obj:
                return ""
            # JID has User (str) and Server (str) fields
            user = getattr(jid_obj, 'User', '') or getattr(jid_obj, 'user', '')
            server = getattr(jid_obj, 'Server', '') or getattr(jid_obj, 'server', '')
            if user and server:
                return f"{user}@{server}"
            return str(jid_obj)  # fallback
        
        chat_jid = extract_jid(info.MessageSource.Chat)
        sender_jid = extract_jid(info.MessageSource.Sender)
        is_from_me = info.MessageSource.IsFromMe
        is_group = "@g.us" in chat_jid
        
        logger.info("INBOUND: chat=%s from_me=%s group=%s", chat_jid, is_from_me, is_group)

        # Skip ELARA's own replies (fromMe=True) — track by ID and text to prevent loops
        if is_from_me:
            text = extract_text(msg)
            msg_id = ""
            try:
                raw_id = info.ID
                msg_id = raw_id.decode("utf-8", "ignore") if isinstance(raw_id, (bytes, bytearray)) else (raw_id or "")
            except Exception:
                msg_id = ""
            if msg_id in _sent_message_ids or (text and text in _sent_message_ids):
                logger.debug("Skipping own reply (id=%s, text=%s)", msg_id, (text or "")[:40])
                return

        # Extract text content
        text = extract_text(msg)
        
        # Determine message type and distinguish push-to-talk voice notes
        # from ordinary audio attachments where the protobuf exposes the PTT flag.
        msg_type = get_message_type(msg)
        is_voice_note = _is_voice_note_message(msg)

        # Build message payload
        payload = {
            "chatId": chat_jid,
            "senderId": sender_jid,
            "fromMe": is_from_me,
            "isGroup": is_group,
            "isSelfChat": False,  # No longer tracking self-chat; all users supported
            "type": msg_type,
            "isVoiceNote": is_voice_note,
            "text": text,
            "timestamp": int(time.time()),
            "messageId": str(getattr(info, "ID", "") or ""),
        }
        
        # Handle media
        if msg_type in ("image", "video", "document", "audio", "sticker"):
            # Download media
            try:
                media_data = _download_message_media(
                    client,
                    msg,
                    max_bytes=MAX_WHATSAPP_INBOUND_VOICE_BYTES if (msg_type == "audio" and is_voice_note) else None,
                )
                if media_data:
                    # Save to media dir
                    media_dir = Path(os.getenv("NEONIZE_MEDIA_DIR", "~/.elara/whatsapp/media")).expanduser()
                    media_dir.mkdir(parents=True, exist_ok=True)
                    
                    ext = {
                        "image": ".jpg",
                        "video": ".mp4",
                        "document": ".pdf",
                        "audio": ".ogg",
                        "sticker": ".webp",
                    }.get(msg_type, ".bin")
                    
                    import uuid
                    filename = f"{uuid.uuid4().hex}{ext}"
                    filepath = media_dir / filename
                    
                    with open(filepath, "wb") as f:
                        f.write(media_data)
                    
                    payload["mediaPath"] = str(filepath)
                    payload["mediaUrl"] = f"file://{filepath}"
            except Exception:
                logger.exception("WhatsApp media download failed")
                if msg_type == "audio" and is_voice_note:
                    payload["mediaDownloadError"] = True
        
        # Send typing indicator BEFORE the AI call so user sees it immediately
        try:
            client.send_chat_presence(chat_jid, state='typing')
            logger.debug("Typing indicator sent for %s", chat_jid)
        except Exception as te:
            logger.debug("Typing indicator failed: %s", te)

        # Forward to FastAPI webhook. Voice-note media is transient: remove
        # the local audio file once transcription/response processing finishes.
        try:
            await forward_to_webhook(payload, client)
        finally:
            if msg_type == "audio" and is_voice_note and payload.get("mediaPath"):
                try:
                    Path(payload["mediaPath"]).unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove temporary WhatsApp voice-note media")

    except Exception as e:
        logger.error("Message handler error: %s", e)


def _voice_error_message(error_code: str) -> str | None:
    """Return a safe, actionable WhatsApp message for known voice pipeline errors."""
    messages = {
        "voice_transcription_failed": (
            "Maazrat, main aapki voice note samajh nahi saki. "
            "Dobara bhejein ya apna paigham text mein likh dein."
        ),
        "empty_voice_transcription": (
            "Voice note mein awaaz wazeh nahi mili. "
            "Meherbani karke dobara record karein ya text bhej dein."
        ),
        "voice_media_download_failed": (
            "Maazrat, WhatsApp voice note download nahi ho saki. "
            "Internet connection check karke dobara bhejein ya text likh dein."
        ),
    }
    return messages.get(error_code)


MAX_WHATSAPP_VOICE_REPLY_BYTES = 15 * 1024 * 1024
SUPPORTED_TTS_AUDIO_FORMATS = {"mp3", "wav", "ogg", "m4a", "aac", "flac"}


def _send_voice_note(client, chat_id: str, audio_base64: str, audio_format: str = "mp3") -> bool:
    """Convert synthesized speech to WhatsApp-compatible Opus/OGG and send PTT."""
    source_path = None
    voice_path = None
    try:
        normalized_format = str(audio_format or "").strip().lower()
        if normalized_format not in SUPPORTED_TTS_AUDIO_FORMATS:
            logger.warning("Unsupported synthesized voice audio format")
            return False
        if not isinstance(audio_base64, str):
            return False
        # Bound decoded media size before writing to disk or invoking FFmpeg.
        if len(audio_base64) > ((MAX_WHATSAPP_VOICE_REPLY_BYTES + 2) // 3) * 4 + 4:
            logger.warning("Synthesized WhatsApp voice reply exceeds size limit")
            return False
        audio_bytes = base64.b64decode(audio_base64, validate=True)
        if not audio_bytes or len(audio_bytes) > MAX_WHATSAPP_VOICE_REPLY_BYTES:
            logger.warning("Synthesized WhatsApp voice reply is empty or too large")
            return False
        with tempfile.NamedTemporaryFile(delete=False, suffix=f".{normalized_format}") as source:
            source.write(audio_bytes)
            source_path = source.name
        with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as target:
            voice_path = target.name

        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            try:
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except (ImportError, RuntimeError):
                ffmpeg = None
        if not ffmpeg:
            logger.warning("FFmpeg unavailable; refusing to send non-Opus audio as a WhatsApp voice note")
            return False

        subprocess.run(
            [
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-i", source_path, "-vn", "-map_metadata", "-1",
                "-c:a", "libopus", "-b:a", "32k",
                "-vbr", "on", "-application", "voip",
                "-ac", "1", "-ar", "48000", "-f", "ogg", voice_path,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        if not os.path.isfile(voice_path) or os.path.getsize(voice_path) == 0:
            logger.warning("FFmpeg produced an empty WhatsApp voice note")
            return False

        client.send_audio(chat_id, voice_path, ptt=True)
        logger.info("Sent synthesized WhatsApp voice note to %s", chat_id)
        return True
    except Exception:
        logger.exception("Failed to send synthesized WhatsApp voice note")
        return False
    finally:
        for path in (source_path, voice_path):
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass



def _delivery_key(payload: dict) -> str | None:
    message_id = str(payload.get("messageId") or "").strip()
    chat_id = str(payload.get("chatId") or "").strip()
    return f"{chat_id}:{message_id}" if message_id and chat_id else None


def _delivery_db_path() -> Path:
    """Return the worker-local database path for minimal delivery metadata."""
    media_dir = Path(
        os.getenv("NEONIZE_MEDIA_DIR", "~/.elara/whatsapp/media")
    ).expanduser()
    media_dir.mkdir(parents=True, exist_ok=True)
    return media_dir / "delivery_progress.sqlite3"


def _delivery_digest(key: str) -> str:
    """Hash chat/message identifiers before persisting them."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@contextmanager
def _open_delivery_db():
    """Open, commit, and reliably close the local delivery metadata database."""
    connection = sqlite3.connect(_delivery_db_path(), timeout=5)
    try:
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_delivery_progress (
                event_hash TEXT PRIMARY KEY,
                updated_at REAL NOT NULL,
                delivered_indices TEXT NOT NULL
            )
            """
        )
        with connection:
            yield connection
    finally:
        connection.close()


def _prune_delivery_db(connection, now: float) -> None:
    connection.execute(
        "DELETE FROM whatsapp_delivery_progress WHERE updated_at < ?",
        (now - _DELIVERY_PROGRESS_TTL_SECONDS,),
    )
    connection.execute(
        """
        DELETE FROM whatsapp_delivery_progress
        WHERE event_hash IN (
            SELECT event_hash FROM whatsapp_delivery_progress
            ORDER BY updated_at DESC
            LIMIT -1 OFFSET ?
        )
        """,
        (_DELIVERY_PROGRESS_MAX_ENTRIES,),
    )


def _delivery_indices(key: str) -> set[int]:
    """Return a snapshot of chunks already acknowledged by WhatsApp."""
    now = time.time()
    digest = _delivery_digest(key)
    with _delivery_progress_lock:
        try:
            with _open_delivery_db() as connection:
                _prune_delivery_db(connection, now)
                row = connection.execute(
                    "SELECT delivered_indices FROM whatsapp_delivery_progress WHERE event_hash = ?",
                    (digest,),
                ).fetchone()
            if row is None:
                _delivery_progress.pop(key, None)
                return set()
            indices = {int(item) for item in json.loads(row[0])}
            _delivery_progress[key] = (time.monotonic(), indices)
            return indices
        except (OSError, sqlite3.Error, ValueError, TypeError, json.JSONDecodeError):
            logger.exception("Persistent WhatsApp delivery progress unavailable; using memory fallback")
            record = _delivery_progress.get(key)
            return set(record[1]) if record else set()


def _delivery_pending_marker(index: int) -> int:
    return -(abs(index) + 2)


def _mark_delivery_pending(key: str, index: int) -> None:
    """Persist an in-flight send before calling WhatsApp.

    If the call outcome is ambiguous, retries skip this item rather than
    risk sending a duplicate. The record expires with the normal delivery TTL.
    """
    marker = _delivery_pending_marker(index)
    now = time.time()
    with _delivery_progress_lock:
        record = _delivery_progress.get(key)
        indices = set(record[1]) if record else set()
        indices.add(marker)
        _delivery_progress[key] = (time.monotonic(), indices)
        try:
            with _open_delivery_db() as connection:
                connection.execute(
                    """
                    INSERT INTO whatsapp_delivery_progress(event_hash, updated_at, delivered_indices)
                    VALUES (?, ?, ?)
                    ON CONFLICT(event_hash) DO UPDATE SET
                        updated_at = excluded.updated_at,
                        delivered_indices = excluded.delivered_indices
                    """,
                    (_delivery_digest(key), now, json.dumps(sorted(indices))),
                )
                _prune_delivery_db(connection, now)
        except (OSError, sqlite3.Error):
            logger.exception("Could not persist WhatsApp pending-send marker; duplicate protection is degraded")


def _mark_delivery_index(key: str, index: int) -> None:
    now = time.time()
    with _delivery_progress_lock:
        # Keep a memory fallback, but SQLite is the durable source of truth.
        record = _delivery_progress.get(key)
        indices = set(record[1]) if record else set()
        indices.discard(_delivery_pending_marker(index))
        indices.add(index)
        _delivery_progress[key] = (time.monotonic(), indices)
        while len(_delivery_progress) > _DELIVERY_PROGRESS_MAX_ENTRIES:
            oldest = min(_delivery_progress, key=lambda item: _delivery_progress[item][0])
            _delivery_progress.pop(oldest, None)
        try:
            digest = _delivery_digest(key)
            with _open_delivery_db() as connection:
                connection.execute(
                    """
                    INSERT INTO whatsapp_delivery_progress(event_hash, updated_at, delivered_indices)
                    VALUES (?, ?, ?)
                    ON CONFLICT(event_hash) DO UPDATE SET
                        updated_at = excluded.updated_at,
                        delivered_indices = excluded.delivered_indices
                    """,
                    (digest, now, json.dumps(sorted(indices))),
                )
                _prune_delivery_db(connection, now)
        except (OSError, sqlite3.Error):
            logger.exception("Could not persist WhatsApp delivery progress; retry protection is memory-only")




async def _forward_to_webhook_once(payload: dict, client=None):
    """Forward message to FastAPI webhook endpoint and send response back."""
    import aiohttp
    import json
    
    webhook_url = os.getenv("NEONIZE_WEBHOOK_URL", "http://127.0.0.1:8000/whatsapp/webhook")
    verify_token = os.getenv("NEONIZE_VERIFY_TOKEN", "")
    
    try:
        headers = {}
        if verify_token:
            headers["X-Verify-Token"] = verify_token
        
        timeout = aiohttp.ClientTimeout(total=90)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(webhook_url, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    logger.warning("Webhook returned %d: %s", resp.status, await resp.text())
                    return
                
                result = await resp.json()
                logger.debug("Webhook response: status=%s, has_response=%s", result.get("status"), bool(result.get("response")))

                # Known voice-processing failures should never leave the sender
                # without feedback. Keep details private; do not expose internals.
                if client and result.get("error"):
                    voice_error = _voice_error_message(str(result.get("error")))
                    if voice_error:
                        try:
                            client.send_message(payload.get("chatId", ""), voice_error)
                        except Exception:
                            logger.exception("Could not deliver WhatsApp voice error reply")
                        return

                if (
                    client
                    and result.get("status") == "processed"
                    and result.get("voice_reply")
                    and result.get("response_audio")
                ):
                    delivery_key = _delivery_key(payload)
                    delivered = _delivery_indices(delivery_key) if delivery_key else set()
                    if -1 in delivered or _delivery_pending_marker(-1) in delivered:
                        return
                    if delivery_key:
                        _mark_delivery_pending(delivery_key, -1)
                    if _send_voice_note(
                        client,
                        payload.get("chatId", ""),
                        result["response_audio"],
                        result.get("response_audio_format", "mp3"),
                    ):
                        if delivery_key:
                            _mark_delivery_index(delivery_key, -1)
                        return
                    logger.warning("Voice-note delivery failed; falling back to text reply")

                # Deliver every response chunk in order; never silently drop the tail.
                response_chunks = result.get("response_chunks")
                if not isinstance(response_chunks, list) or not response_chunks:
                    response_chunks = [result.get("response", "")]
                response_chunks = [str(part) for part in response_chunks if str(part)]
                if client and result.get("status") == "processed" and response_chunks:
                    chat_id = payload.get("chatId")
                    chunk_delay = max(0, int(result.get("chunk_delay_ms", 300))) / 1000
                    delivery_key = _delivery_key(payload)
                    delivered_indices = _delivery_indices(delivery_key) if delivery_key else set()
                    for index, reply in enumerate(response_chunks):
                        if index in delivered_indices or _delivery_pending_marker(index) in delivered_indices:
                            continue
                        try:
                            if delivery_key:
                                _mark_delivery_pending(delivery_key, index)
                            sent_res = client.send_message(chat_id, reply)
                            if delivery_key:
                                _mark_delivery_index(delivery_key, index)
                            logger.info(
                                "Sent reply chunk %d/%d to %s",
                                index + 1, len(response_chunks), chat_id,
                            )
                            try:
                                msg_id = getattr(sent_res, "id", None) or getattr(sent_res, "MessageID", None)
                                if msg_id:
                                    _sent_message_ids.add(msg_id)
                                _sent_message_ids.add(reply)
                            except Exception:
                                pass
                        except Exception as e:
                            logger.error("Failed to send reply chunk %d/%d: %s", index + 1, len(response_chunks), e)
                            break
                        if index < len(response_chunks) - 1 and chunk_delay:
                            await asyncio.sleep(chunk_delay)

    except Exception as e:
        logger.error("Webhook forward failed: %s", e)



async def forward_to_webhook(payload: dict, client=None):
    """Serialize retries for the same inbound WhatsApp event."""
    key = _delivery_key(payload)
    if not key:
        return await _forward_to_webhook_once(payload, client)
    with _delivery_progress_lock:
        lock = _delivery_async_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            _delivery_async_locks[key] = lock
        while len(_delivery_async_locks) > _DELIVERY_PROGRESS_MAX_ENTRIES:
            removable = next(
                (candidate for candidate, candidate_lock in _delivery_async_locks.items()
                 if candidate != key and not candidate_lock.locked()),
                None,
            )
            if removable is None:
                break
            _delivery_async_locks.pop(removable, None)
    async with lock:
        return await _forward_to_webhook_once(payload, client)


def create_app() -> web.Application:
    """Create the aiohttp application."""
    app = web.Application(middlewares=[auth_middleware])
    
    # Routes
    app.router.add_get("/health", health_handler)
    app.router.add_get("/qr", qr_handler)
    app.router.add_get("/qr/raw", qr_raw_handler)
    app.router.add_post("/onboarding/clear_qr", onboarding_clear_qr_handler)
    app.router.add_post("/send", send_handler)
    app.router.add_post("/send-media", send_media_handler)
    app.router.add_post("/pair", pair_handler)
    
    return app


async def start_server(host: str, port: int) -> web.AppRunner:
    """Start the HTTP server."""
    global _app, _runner
    
    _app = create_app()
    _runner = web.AppRunner(_app)
    await _runner.setup()
    
    site = web.TCPSite(_runner, host, port)
    await site.start()
    
    logger.info("Worker HTTP server started on %s:%d", host, port)
    return _runner


# Global event loop reference for sync-to-async callbacks
_event_loop: Optional[asyncio.AbstractEventLoop] = None

def _wrap_async_handler(handler):
    """Wrap async handler to run on the main event loop from sync callbacks."""
    def wrapper(*args, **kwargs):
        if _event_loop and _event_loop.is_running():
            asyncio.run_coroutine_threadsafe(handler(*args, **kwargs), _event_loop)
        else:
            logger.warning("Event loop not ready, dropping event for %s", handler.__name__)
    return wrapper

async def init_client():
    """Initialize the neonize client."""
    global _client, _event_loop
    
    _event_loop = asyncio.get_running_loop()

    session_db = Path(os.getenv("NEONIZE_SESSION_DB", "~/.elara/whatsapp/session.db")).expanduser()

    # Ensure session directory exists
    session_db.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Initializing neonize client with session: %s", session_db)

    new_device = os.getenv("NEONIZE_NEW_DEVICE", "false").lower() in ("true", "1", "yes")
    logger.info("Initializing neonize client with new_device=%s, session: %s", new_device, session_db)

    _client = NewClient(str(session_db), new_device=new_device)

    # Register event handlers (wrapped for async execution from sync callbacks)
    _client.event(ConnectedEv)(_wrap_async_handler(on_connected))
    _client.event(DisconnectedEv)(_wrap_async_handler(on_disconnected))
    _client.event(PairStatusEv)(_wrap_async_handler(on_pair_status))
    _client.event(MessageEv)(_wrap_async_handler(on_message))
    # Capture QR code when available
    _client.event.qr(on_qr_code)

    # Connect (blocking Go/ctypes call — run in a thread so the
    # event loop keeps serving /health during QR pairing)
    logger.info("Connecting to WhatsApp (blocking call offloaded to thread)...")
    await asyncio.to_thread(_client.connect)
    
    # Keep alive
    await _client.idle()


async def main():
    """Main entry point."""
    host = os.getenv("NEONIZE_HOST", "127.0.0.1")
    port = int(os.getenv("NEONIZE_PORT", "8081"))
    
    logger.info("Starting neonize worker on %s:%d", host, port)
    
    # Start HTTP server
    await start_server(host, port)
    
    # Handle shutdown signals
    loop = asyncio.get_running_loop()
    
    def signal_handler():
        logger.info("Shutdown signal received")
        _shutdown_event.set()
    
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, signal_handler)
        except NotImplementedError:
            pass  # Windows
    
    # Start client
    client_task = asyncio.create_task(init_client())
    
    # Wait for shutdown
    await _shutdown_event.wait()
    
    logger.info("Shutting down...")
    client_task.cancel()
    
    try:
        await client_task
    except asyncio.CancelledError:
        pass
    
    if _runner:
        await _runner.cleanup()
    
    logger.info("Worker stopped")


if __name__ == "__main__":
    import time
    asyncio.run(main())