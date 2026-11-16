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
import logging
import os
import signal
import sys
from pathlib import Path
from typing import Optional

import time
from aiohttp import web
from neonize.client import NewClient
from neonize.events import ConnectedEv, MessageEv, PairStatusEv, DisconnectedEv
from neonize.utils.message import extract_text, get_message_type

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
_app: Optional[web.Application] = None
_runner: Optional[web.AppRunner] = None
_shutdown_event = asyncio.Event()

# Auth token
ACCESS_TOKEN = os.getenv("NEONIZE_ACCESS_TOKEN", "")


def require_auth(request: web.Request) -> bool:
    """Check Authorization header."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return False
    token = auth[7:].strip()
    return token == ACCESS_TOKEN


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
    """Health check endpoint."""
    global _client
    return web.json_response({
        "status": "ok" if _client else "starting",
        "connected": _client is not None,
        "service": "neonize-worker",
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
    """Trigger QR re-pairing."""
    global _client
    
    if not _client:
        return web.json_response({"error": "Client not initialized"}, status=503)
    
    try:
        # Request new pairing
        _client.pair_phone()
        return web.json_response({"status": "pairing_initiated"})
    except Exception as e:
        logger.error("Pair failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


# Event handlers
async def on_connected(_client: NewClient, event: ConnectedEv):
    logger.info("WhatsApp connected!")


async def on_disconnected(_client: NewClient, event: DisconnectedEv):
    logger.warning("WhatsApp disconnected: %s", event)


async def on_pair_status(_client: NewClient, event: PairStatusEv):
    logger.info("Pair status: %s", event)


async def on_message(client: NewClient, event: MessageEv):
    """Handle incoming messages and forward to FastAPI webhook."""
    try:
        msg = event.Message
        info = event.Info
        
        # Extract basic info
        chat_jid = str(info.MessageSource.Chat)
        sender_jid = str(info.MessageSource.Sender)
        is_from_me = info.MessageSource.IsFromMe
        is_group = "@g.us" in chat_jid
        
        # Skip if from me (we only care about inbound)
        # But in self-chat, our messages appear as fromMe=True
        # We need to distinguish: true self-chat = sender == chat and not group
        is_self_chat = (not is_group and sender_jid.split("@")[0] == chat_jid.split("@")[0])
        
        if is_from_me and not is_self_chat:
            # This is an outbound message to someone else, skip
            return
        
        # Extract text content
        text = extract_text(msg)
        
        # Determine message type
        msg_type = get_message_type(msg)
        
        # Build message payload
        payload = {
            "chatId": chat_jid,
            "senderId": sender_jid,
            "fromMe": is_from_me,
            "isGroup": is_group,
            "isSelfChat": is_self_chat,
            "type": msg_type,
            "text": text,
            "timestamp": int(time.time()),
        }
        
        # Handle media
        if msg_type in ("image", "video", "document", "audio", "sticker"):
            # Download media
            try:
                media_data = client.download_media(msg)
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
            except Exception as e:
                logger.error("Media download failed: %s", e)
        
        # Forward to FastAPI webhook
        await forward_to_webhook(payload)
        
    except Exception as e:
        logger.error("Message handler error: %s", e)


async def forward_to_webhook(payload: dict):
    """Forward message to FastAPI webhook endpoint."""
    import aiohttp
    
    webhook_url = os.getenv("NEONIZE_WEBHOOK_URL", "http://127.0.0.1:8000/whatsapp/webhook")
    verify_token = os.getenv("NEONIZE_VERIFY_TOKEN", "")
    
    try:
        headers = {}
        if verify_token:
            headers["X-Verify-Token"] = verify_token
        
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(webhook_url, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    logger.warning("Webhook returned %d: %s", resp.status, await resp.text())
    except Exception as e:
        logger.error("Webhook forward failed: %s", e)


def create_app() -> web.Application:
    """Create the aiohttp application."""
    app = web.Application(middlewares=[auth_middleware])
    
    # Routes
    app.router.add_get("/health", health_handler)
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


async def init_client():
    """Initialize the neonize client."""
    global _client

    session_db = Path(os.getenv("NEONIZE_SESSION_DB", "~/.elara/whatsapp/session.db")).expanduser()

    # Ensure session directory exists
    session_db.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Initializing neonize client with session: %s", session_db)

    _client = NewClient(str(session_db))
    
    # Register event handlers
    _client.event(ConnectedEv)(on_connected)
    _client.event(DisconnectedEv)(on_disconnected)
    _client.event(PairStatusEv)(on_pair_status)
    _client.event(MessageEv)(on_message)
    
    # Connect (this will block until connected or paired)
    logger.info("Connecting to WhatsApp...")
    await _client.connect()
    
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