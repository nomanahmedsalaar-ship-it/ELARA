"""
WhatsApp Webhook Handler for ELARA.

Receives messages from the neonize worker and routes them through ELARA's core.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timezone
from typing import Optional

from aiohttp import web

from elara.channels.whatsapp.approval_bridge import (
    ApprovalBridge,
    get_approval_bridge,
)
from elara.channels.whatsapp.config import WhatsAppSettings
from elara.channels.whatsapp.session_map import get_session_map
from elara.core import ElaraCore

logger = logging.getLogger("elara.whatsapp.webhook")

# Global state
_elara_core: Optional[ElaraCore] = None
_settings: Optional[WhatsAppSettings] = None
_approval_bridge: Optional[ApprovalBridge] = None


def initialize(elara_core: ElaraCore, settings: WhatsAppSettings) -> None:
    """Initialize the webhook handler with ELARA core and settings."""
    global _elara_core, _settings, _approval_bridge
    _elara_core = elara_core
    _settings = settings
    _approval_bridge = get_approval_bridge(elara_core.approval_manager)


def require_verify_token(request: web.Request) -> bool:
    """Verify the X-Verify-Token header."""
    if not _settings:
        return False
    token = request.headers.get("X-Verify-Token", "")
    return token == _settings.verify_token


def chunk_message(text: str, max_length: int = 4096) -> list[str]:
    """Split a long message into chunks."""
    if len(text) <= max_length:
        return [text]
    
    chunks = []
    while text:
        if len(text) <= max_length:
            chunks.append(text)
            break
        
        # Try to split at newline
        split_pos = text.rfind("\n", 0, max_length)
        if split_pos == -1:
            split_pos = text.rfind(" ", 0, max_length)
        if split_pos == -1:
            split_pos = max_length
        
        chunks.append(text[:split_pos])
        text = text[split_pos:].lstrip()
    
    return chunks


async def process_message(payload: dict) -> dict:
    """Process an inbound WhatsApp message through ELARA core."""
    if not _elara_core or not _settings:
        return {"error": "ELARA core not initialized"}
    
    chat_id = payload.get("chatId")
    sender_id = payload.get("senderId")
    text = payload.get("text", "")
    msg_type = payload.get("type", "text")
    media_path = payload.get("mediaPath")
    
    if not chat_id:
        return {"error": "Missing chatId"}
    
    # Get or create ELARA session
    session_map = get_session_map(_settings.session_ttl_hours)
    session_id, user_id = session_map.get_or_create(chat_id, sender_id or "")
    
    # Check if this is an approval response
    if _approval_bridge:
        result = _approval_bridge.check_reply(text, session_id, user_id)
        if result.matched:
            if result.decision:
                if result.decision.execution_decision:
                    return {"status": "approved", "message": f"✅ Approved: {result.pending.tool_name}"}
                else:
                    return {"status": "denied", "message": f"❌ Denied: {result.pending.tool_name}"}
            else:
                # Ambiguous response
                return {"status": "clarify", "message": result.reason}
    
    # Build the prompt
    if msg_type == "text":
        prompt = text
    elif msg_type == "image":
        prompt = f"[Image: {media_path}] {text}"
    elif msg_type == "video":
        prompt = f"[Video: {media_path}] {text}"
    elif msg_type == "audio":
        prompt = f"[Audio: {media_path}] {text}"
    elif msg_type == "document":
        prompt = f"[Document: {media_path}] {text}"
    else:
        prompt = text
    
    # Route through ELARA core (uses process() method)
    try:
        response = _elara_core.process(
            message=prompt,
            task_type="normal_chat",
            capabilities=(),
        )
        
        # Format response with prefix
        response_text = response.content if hasattr(response, 'content') else str(response)
        formatted = _settings.reply_prefix + response_text
        
        # Chunk and return
        chunks = chunk_message(formatted, _settings.max_message_length)
        
        return {
            "status": "processed",
            "session_id": session_id,
            "response": chunks[0] if chunks else "",
            "chunks": len(chunks),
            "chunk_delay_ms": _settings.chunk_delay_ms,
        }
    except Exception as e:
        logger.error("ELARA processing failed: %s", e)
        return {"error": f"Processing failed: {e}"}


async def webhook_handler(request: web.Request) -> web.Response:
    """Handle incoming WhatsApp messages from the worker."""
    if not require_verify_token(request):
        return web.json_response({"error": "Invalid verify token"}, status=401)
    
    try:
        payload = await request.json()
        result = await process_message(payload)
        return web.json_response(result)
    except Exception as e:
        logger.error("Webhook handler error: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def status_handler(request: web.Request) -> web.Response:
    """Get WhatsApp channel status."""
    if not require_verify_token(request):
        return web.json_response({"error": "Invalid verify token"}, status=401)
    
    session_map = get_session_map(_settings.session_ttl_hours) if _settings else None
    stats = session_map.stats() if session_map else {}
    
    return web.json_response({
        "channel": "whatsapp",
        "enabled": _settings.enabled if _settings else False,
        "core_initialized": _elara_core is not None,
        "sessions": stats,
    })


def create_routes() -> list:
    """Create webhook routes."""
    return [
        ("/whatsapp/webhook", webhook_handler),
        ("/whatsapp/status", status_handler),
    ]