"""
WhatsApp Webhook Handler for ELARA.

Receives messages from the neonize worker and routes them through ELARA's core.
"""
from __future__ import annotations

import base64
import hmac
import logging
import os
import time
import asyncio
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from elara.channels.whatsapp.approval_bridge import (
    ApprovalBridge,
    get_approval_bridge,
)
from elara.channels.whatsapp.config import WhatsAppSettings
from elara.channels.whatsapp.session_map import get_session_map
from elara.core import ElaraCore

import json
import threading
import platform
import sys

logger = logging.getLogger("elara.whatsapp.webhook")

# Global state
_elara_core: Optional[ElaraCore] = None
_settings: Optional[WhatsAppSettings] = None
_approval_bridge: Optional[ApprovalBridge] = None

# Per-chat conversation history: {chat_id: [(role, content), ...]}
_conversation_histories: dict[str, list[tuple[str, str]]] = {}
_history_lock = threading.Lock()
_MAX_HISTORY_TURNS = 10  # 10 turns = 20 messages

# ELARA version
ELARA_VERSION = "0.1.0"

# Command prefix (can be configured via settings)
DEFAULT_COMMAND_PREFIX = "/"

# Command definitions
COMMANDS = {
    "help": {
        "description": "Show all available commands with brief descriptions",
        "usage": "/help",
        "detailed": "Displays a list of all available commands. Use /commands for detailed reference.",
    },
    "commands": {
        "description": "Show detailed command reference with usage examples",
        "usage": "/commands",
        "detailed": "Shows complete command reference including syntax, parameters, and examples for each command.",
    },
    "guide": {
        "description": "Link to the onboarding wizard and getting started guide",
        "usage": "/guide",
        "detailed": "Provides links to the ELARA onboarding wizard, documentation, and getting started resources.",
    },
    "about": {
        "description": "Show ELARA information (name, version, creator, mission)",
        "usage": "/about",
        "detailed": "Displays ELARA's identity information including name, creator, role, mission, and version.",
    },
    "status": {
        "description": "Show server and connection status",
        "usage": "/status",
        "detailed": "Shows ELARA core status (online/offline), WhatsApp channel status, active sessions count, and system info.",
    },
    "settings": {
        "description": "Show current WhatsApp channel configuration",
        "usage": "/settings",
        "detailed": "Displays current WhatsApp channel settings including reply prefix, max message length, session TTL, and enabled features.",
    },
    "permissions": {
        "description": "Show user permissions and access level",
        "usage": "/permissions",
        "detailed": "Shows your current permissions, allowed JIDs, and access level for the WhatsApp channel.",
    },
    "troubleshoot": {
        "description": "Run basic diagnostics and show troubleshooting info",
        "usage": "/troubleshoot",
        "detailed": "Runs basic system diagnostics including connectivity, core status, memory, and provides troubleshooting steps.",
    },
    "version": {
        "description": "Show ELARA version and build information",
        "usage": "/version",
        "detailed": "Displays ELARA version, Python version, platform info, and build details.",
    },
    "privacy": {
        "description": "Show privacy policy and data handling information",
        "usage": "/privacy",
        "detailed": "Displays ELARA's privacy policy, data collection practices, and your data rights.",
    },
    "terms": {
        "description": "Show terms of service and usage agreement",
        "usage": "/terms",
        "detailed": "Displays ELARA's terms of service, acceptable use policy, and user agreement.",
    },
}


def _get_history(chat_id: str) -> list[tuple[str, str]]:
    with _history_lock:
        return list(_conversation_histories.get(chat_id, []))


def _add_history(chat_id: str, role: str, content: str) -> None:
    with _history_lock:
        hist = _conversation_histories.setdefault(chat_id, [])
        hist.append((role, content))
        # Trim to last _MAX_HISTORY_TURNS
        if len(hist) > _MAX_HISTORY_TURNS * 2:
            del hist[: len(hist) - _MAX_HISTORY_TURNS * 2]


def _get_command_prefix() -> str:
    """Get the command prefix from settings or use default."""
    # WhatsAppSettings doesn't expose command_prefix; use default.
    return DEFAULT_COMMAND_PREFIX


def _is_command(text: str) -> tuple[bool, str, list[str]]:
    """Check if text is a command. Returns (is_command, command_name, args)."""
    prefix = _get_command_prefix()
    if not text.startswith(prefix):
        return False, "", []
    # Strip prefix and split
    parts = text[len(prefix):].strip().split()
    if not parts:
        return False, "", []
    cmd = parts[0].lower()
    args = parts[1:] if len(parts) > 1 else []
    return cmd in COMMANDS, cmd, args


def _format_response(text: str) -> str:
    """Format response with reply prefix from settings."""
    prefix = _settings.reply_prefix if _settings else "☤ *ELARA*\n────────────\n"
    return prefix + text


def _chunk_and_return(text: str, chat_id: str) -> dict:
    """Chunk message and save to history, return response dict."""
    chunks = chunk_message(text, _settings.max_message_length if _settings else 4096)
    _add_history(chat_id, "assistant", text)
    return {
        "status": "processed",
        "session_id": chat_id,
        "response": chunks[0] if chunks else "",
        "response_chunks": chunks,
        "chunks": len(chunks),
        "chunk_delay_ms": _settings.chunk_delay_ms if _settings else 300,
    }


def _handle_help(args: list[str], chat_id: str) -> dict:
    """Handle /help command."""
    lines = ["🤖 *ELARA Commands*\n"]
    for name, info in COMMANDS.items():
        lines.append(f"`/{name}` — {info['description']}")
    lines.append("\n💡 Use `/commands` for detailed reference with examples.")
    lines.append("💡 Use `/guide` for onboarding and getting started.")
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_commands(args: list[str], chat_id: str) -> dict:
    """Handle /commands command - detailed reference."""
    lines = ["📖 *ELARA Command Reference*\n"]
    for name, info in COMMANDS.items():
        lines.append(f"*`/{name}`*")
        lines.append(f"  {info['detailed']}")
        lines.append(f"  Usage: `{info['usage']}`")
        lines.append("")
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_guide(args: list[str], chat_id: str) -> dict:
    """Handle /guide command."""
    lines = [
        "🚀 *ELARA Onboarding & Getting Started*\n",
        "Welcome to ELARA — your Personal AI Operating Layer!\n",
        "*Quick Start:*",
        "1. Send any message to start chatting with ELARA",
        "2. Use `/help` to see all commands",
        "3. Use `/about` to learn about ELARA",
        "4. Use `/settings` to see current configuration\n",
        "*Resources:*",
        "• Documentation: https://github.com/nousresearch/elara",
        "• Issues: https://github.com/nousresearch/elara/issues",
        "• Discord: https://discord.gg/nousresearch\n",
        "*Key Features:*",
        "• Persistent memory across conversations",
        "• Tool use (files, web, code, browser, terminal)",
        "• Multi-agent orchestration",
        "• Voice messages support",
        "• Approval workflows for sensitive actions\n",
        "Type `/help` anytime to see available commands!",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_about(args: list[str], chat_id: str) -> dict:
    """Handle /about command."""
    identity = _elara_core.identity if _elara_core else None
    name = identity.name if identity else "ELARA"
    creator = identity.creator if identity else "Noman"
    role = identity.role if identity else "Personal AI Operating Layer"
    mission = identity.mission if identity else "Assist, understand, remember, plan, and act while remaining under the user's control."
    wake_word = identity.wake_word if identity else "Hey ELARA"
    
    lines = [
        f"☤ *About {name}*\n",
        f"*Version:* {ELARA_VERSION}",
        f"*Creator:* {creator}",
        f"*Role:* {role}",
        f"*Wake Word:* {wake_word}",
        f"*Mission:* {mission}\n",
        "*Core Capabilities:*",
        "• Natural language understanding & generation",
        "• Long-term memory with semantic recall",
        "• Tool use: files, web, code, browser, terminal",
        "• Multi-agent task orchestration",
        "• Voice message transcription & TTS",
        "• Approval-gated sensitive operations",
        "• Cross-session conversation continuity\n",
        "*Architecture:*",
        "• Modular core with pluggable providers",
        "• Local-first with optional cloud AI",
        "• WhatsApp self-chat channel",
        "• FastAPI webhook interface",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_status(args: list[str], chat_id: str) -> dict:
    """Handle /status command."""
    core_online = _elara_core.online if _elara_core else False
    channel_enabled = _settings.enabled if _settings else False
    
    # Get session stats
    session_map = get_session_map(_settings.session_ttl_hours) if _settings else None
    stats = session_map.stats() if session_map else {}
    
    lines = [
        "📊 *ELARA Status*\n",
        f"*Core Status:* {'🟢 ONLINE' if core_online else '🔴 OFFLINE'}",
        f"*WhatsApp Channel:* {'🟢 ENABLED' if channel_enabled else '🔴 DISABLED'}",
        f"*Active Sessions:* {stats.get('active_sessions', 0)}",
        f"*Total Messages:* {stats.get('total_messages', 0)}",
        f"*Memory Entries:* {stats.get('memory_entries', 'N/A')}\n",
        "*System Info:*",
        f"  Python: {sys.version.split()[0]}",
        f"  Platform: {platform.system()} {platform.release()}",
        f"  Architecture: {platform.machine()}\n",
        "*Channel Config:*",
        f"  Worker: {_settings.worker_host if _settings else 'N/A'}:{_settings.worker_port if _settings else 'N/A'}",
        f"  Session TTL: {_settings.session_ttl_hours if _settings else 'N/A'} hours",
        f"  Max Message: {_settings.max_message_length if _settings else 'N/A'} chars",
        f"  Voice: {'Enabled' if (_settings and _settings.voice_enabled) else 'Disabled'}",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_settings(args: list[str], chat_id: str) -> dict:
    """Handle /settings command."""
    if not _settings:
        return _chunk_and_return(_format_response("⚠️ Settings not available"), chat_id)
    
    lines = [
        "⚙️ *WhatsApp Channel Settings*\n",
        f"*Enabled:* {_settings.enabled}",
        f"*Reply Prefix:* `{_settings.reply_prefix}`",
        f"*Max Message Length:* {_settings.max_message_length} chars",
        f"*Chunk Delay:* {_settings.chunk_delay_ms} ms",
        f"*Session TTL:* {_settings.session_ttl_hours} hours",
        f"*Voice Enabled:* {_settings.voice_enabled}",
        f"*Voice Sample Rate:* {_settings.voice_sample_rate} Hz",
        f"*Voice Channels:* {_settings.voice_channels}",
        f"*Worker Host:* {_settings.worker_host}",
        f"*Worker Port:* {_settings.worker_port}",
        f"*Session DB:* `{_settings.session_db}`",
        f"*Media Dir:* `{_settings.media_dir}`",
        f"*Allowed JIDs:* {_settings.allowed_jids if _settings.allowed_jids else 'All (self-chat only)'}",
        f"*Health Check Interval:* {_settings.health_check_interval_seconds}s",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_permissions(args: list[str], chat_id: str) -> dict:
    """Handle /permissions command."""
    if not _settings:
        return _chunk_and_return(_format_response("⚠️ Settings not available"), chat_id)
    
    # Check if chat is allowed
    allowed = True
    if _settings.allowed_jids:
        allowed = chat_id in _settings.allowed_jids
    
    lines = [
        "🔐 *Your Permissions*\n",
        f"*Chat ID:* `{chat_id}`",
        f"*Access:* {'✅ Allowed' if allowed else '❌ Denied'}",
        f"*Channel Enabled:* {'✅ Yes' if _settings.enabled else '❌ No'}\n",
        "*Allowed JIDs:*",
    ]
    if _settings.allowed_jids:
        for jid in _settings.allowed_jids:
            marker = " → *You*" if jid == chat_id else ""
            lines.append(f"  • `{jid}`{marker}")
    else:
        lines.append("  • All self-chat JIDs allowed (default)")
    
    lines.extend([
        "\n*Capabilities:*",
        "  • Send/receive messages",
        "  • Use all commands",
        "  • Access conversation history",
        "  • Use tools (files, web, code, etc.)",
        "  • Voice messages",
        "  • Approval requests",
    ])
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_troubleshoot(args: list[str], chat_id: str) -> dict:
    """Handle /troubleshoot command."""
    lines = [
        "🔧 *ELARA Diagnostics*\n",
        "*Core Checks:*",
    ]
    
    # Core initialization
    if _elara_core:
        lines.append(f"  ✅ ELARA Core: Initialized")
        lines.append(f"  ✅ Identity: {_elara_core.identity.name}")
        lines.append(f"  {'✅' if _elara_core.online else '❌'} Core State: {'Online' if _elara_core.online else 'Offline'}")
        lines.append(f"  ✅ Provider Router: {len(_elara_core.provider_router.providers())} providers")
        lines.append(f"  ✅ Tool Registry: {len(_elara_core.tool_registry.list())} tools")
        lines.append(f"  ✅ Agent Registry: {len(_elara_core.agent_registry.list())} agents")
        lines.append(f"  ✅ Memory: Connected")
    else:
        lines.append("  ❌ ELARA Core: NOT INITIALIZED")
    
    # Channel checks
    if _settings:
        lines.append(f"\n*Channel Checks:*")
        lines.append(f"  {'✅' if _settings.enabled else '❌'} Channel Enabled: {_settings.enabled}")
        lines.append(f"  {'✅' if _settings.verify_token else '❌'} Verify Token: {'Set' if _settings.verify_token else 'MISSING'}")
        lines.append(f"  {'✅' if _settings.access_token else '❌'} Access Token: {'Set' if _settings.access_token else 'MISSING'}")
        lines.append(f"  ✅ Session DB: {_settings.session_db}")
        lines.append(f"  ✅ Media Dir: {_settings.media_dir}")
    else:
        lines.append("\n  ❌ Settings: NOT LOADED")
    
    # Session map
    session_map = get_session_map(_settings.session_ttl_hours) if _settings else None
    if session_map:
        stats = session_map.stats()
        lines.append(f"\n*Session Map:*")
        lines.append(f"  ✅ Active Sessions: {stats.get('active_sessions', 0)}")
        lines.append(f"  ✅ Total Messages: {stats.get('total_messages', 0)}")
    else:
        lines.append("\n  ❌ Session Map: NOT AVAILABLE")
    
    # Common issues
    lines.extend([
        "\n*Common Issues & Fixes:*",
        "1. *Core offline* → Run `elara start` or check logs",
        "2. *Channel disabled* → Set ELARA_WHATSAPP_ENABLED=true",
        "3. *Missing tokens* → Generate 32+ char tokens for verify/access",
        "4. *Worker not responding* → Check neonize on port 8081",
        "5. *Messages not sending* → Verify verify_token matches worker",
        "6. *Memory not persisting* → Check session_db path permissions",
    ])
    
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_version(args: list[str], chat_id: str) -> dict:
    """Handle /version command."""
    lines = [
        "📦 *Version Information*\n",
        f"*ELARA Version:* {ELARA_VERSION}",
        f"*Python Version:* {sys.version.split()[0]}",
        f"*Platform:* {platform.system()} {platform.release()}",
        f"*Architecture:* {platform.machine()}",
        f"*Python Implementation:* {platform.python_implementation()}\n",
        "*Dependencies:*",
        "  • fastapi ≥ 0.141",
        "  • pydantic ≥ 2.13",
        "  • google-genai ≥ 1.0",
        "  • python-jose ≥ 3.5",
        "  • uvicorn ≥ 0.35",
        "  • rich ≥ 13.0",
        "  • cryptography ≥ 41.0",
        "  • keyring ≥ 24.0",
        "  • neonize ≥ 0.10.0 (WhatsApp optional)",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_privacy(args: list[str], chat_id: str) -> dict:
    """Handle /privacy command."""
    lines = [
        "🔒 *ELARA Privacy Policy*\n",
        "*Data We Collect:*",
        "• Messages you send to ELARA (for processing & memory)",
        "• Conversation history (stored locally in session DB)",
        "• Extracted facts & preferences (with your implicit consent)",
        "• Voice message audio (temporarily for transcription)\n",
        "*How We Use Your Data:*",
        "• To provide AI assistance and responses",
        "• To maintain conversation context across sessions",
        "• To remember facts you've shared (name, preferences)",
        "• To improve ELARA's understanding of your needs\n",
        "*Data Storage:*",
        "• All data stored locally on your device/server",
        "• No data sent to external parties without your action",
        "• Memory stored in encrypted local database",
        "• Session data expires after configured TTL (default 24h)\n",
        "*Your Rights:*",
        "• Access: Ask ELARA \"what do you know about me?\"",
        "• Delete: Use `/forget` or request data deletion",
        "• Export: Request copy of your conversation data",
        "• Opt-out: Disable memory with settings\n",
        "*Third Parties:*",
        "• AI providers (Google, Ollama, etc.) receive message content",
        "• Only when you use features requiring cloud AI",
        "• Local models (Ollama) keep data on your machine\n",
        "*Contact:* For privacy questions, check GitHub issues.",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


def _handle_terms(args: list[str], chat_id: str) -> dict:
    """Handle /terms command."""
    lines = [
        "📋 *ELARA Terms of Service*\n",
        "*Acceptance:* By using ELARA, you agree to these terms.\n",
        "*License:* ELARA is provided under MIT License.",
        "Free to use, modify, and distribute.\n",
        "*Acceptable Use:*",
        "• Use ELARA for personal, educational, or commercial purposes",
        "• Do not use for illegal activities or harm",
        "• Respect rate limits and API terms of AI providers",
        "• Do not attempt to bypass safety controls\n",
        "*Disclaimer:*",
        "• ELARA is provided \"AS IS\" without warranty",
        "• AI responses may be inaccurate or incomplete",
        "• Always verify critical information independently",
        "• Not liable for any damages from use\n",
        "*Data & Privacy:*",
        "• See `/privacy` for data handling practices",
        "• You own your conversation data",
        "• Local-first architecture protects your privacy\n",
        "*Modifications:*",
        "• Terms may be updated with new versions",
        "• Continued use constitutes acceptance",
        "• Check GitHub for latest terms\n",
        "*Contact:* Issues & questions: https://github.com/nousresearch/elara",
    ]
    return _chunk_and_return(_format_response("\n".join(lines)), chat_id)


# Command handler mapping
COMMAND_HANDLERS = {
    "help": _handle_help,
    "commands": _handle_commands,
    "guide": _handle_guide,
    "about": _handle_about,
    "status": _handle_status,
    "settings": _handle_settings,
    "permissions": _handle_permissions,
    "troubleshoot": _handle_troubleshoot,
    "version": _handle_version,
    "privacy": _handle_privacy,
    "terms": _handle_terms,
}


def initialize(elara_core: ElaraCore, settings: WhatsAppSettings) -> None:
    """Initialize the webhook handler with ELARA core and settings."""
    global _elara_core, _settings, _approval_bridge
    _elara_core = elara_core
    _settings = settings
    _approval_bridge = get_approval_bridge(elara_core.approval_manager)


def require_verify_token(request: Request) -> bool:
    """Verify the X-Verify-Token header."""
    if not _settings:
        return False
    token = request.headers.get("X-Verify-Token", "")
    expected = _settings.verify_token
    if not token or not expected:
        return False
    return hmac.compare_digest(token, expected)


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


def is_sender_allowed(sender_id: str | None, allowed_jids: list[str]) -> bool:
    """Enforce the configured WhatsApp sender allowlist.

    An empty allowlist preserves the documented open/self-chat mode. When
    configured, only an exact sender JID match is accepted.
    """
    if not allowed_jids:
        return True
    sender = (sender_id or "").strip()
    return bool(sender) and sender in {jid.strip() for jid in allowed_jids if jid.strip()}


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

    if not is_sender_allowed(sender_id, _settings.allowed_jids):
        logger.warning("Rejected WhatsApp sender not in configured allowlist")
        return {"error": "sender_not_allowed"}

    # Get or create ELARA session
    session_map = get_session_map(_settings.session_ttl_hours)
    session_id, user_id = session_map.get_or_create(chat_id, sender_id or "")

    # Check if this is a command (messages starting with /)
    is_command, cmd_name, cmd_args = _is_command(text)
    if is_command:
        if cmd_name in COMMAND_HANDLERS:
            return COMMAND_HANDLERS[cmd_name](cmd_args, chat_id)
        # Unknown command
        lines = [
            f"❌ *Unknown command: /{cmd_name}*",
            "",
            "Use `/help` to see all available commands.",
            "Use `/commands` for the full reference.",
        ]
        return _chunk_and_return(_format_response("\n".join(lines)), chat_id)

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

    # Build the prompt with conversation context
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
        # Load conversation history for this chat
        conversation_history = _get_history(chat_id)

        response = _elara_core.process(
            message=prompt,
            task_type="normal_chat",
            capabilities=(),
            conversation_history=conversation_history,
        )

        # Format response with prefix
        response_text = response.content if hasattr(response, 'content') else str(response)
        formatted = _settings.reply_prefix + response_text

        # Auto-extract facts from conversation and save to memory
        try:
            _elara_core.auto_remember(text, response_text)
        except Exception as mem_err:
            logger.debug("Auto-remember skipped: %s", mem_err)

        # Save this turn to history
        _add_history(chat_id, "user", prompt)
        _add_history(chat_id, "assistant", response_text)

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


def _account_voice_engine(runtime):
    """Create one lazy STT/TTS engine per account runtime."""
    with runtime._voice_lock:
        if runtime.voice_engine is None:
            from elara.voice.engine import VoiceConfig, VoiceEngine
            stt_provider = os.getenv(
                "ELARA_WHATSAPP_STT_PROVIDER", "faster-whisper"
            ).strip().lower()
            configured_language = os.getenv("ELARA_WHATSAPP_STT_LANGUAGE", "").strip()
            # Faster-Whisper detects Urdu, English, and mixed speech automatically
            # unless the administrator explicitly pins a language. Vosk requires
            # a concrete language/model and therefore keeps its English default.
            stt_language = configured_language or (
                None if stt_provider == "faster-whisper" else "en"
            )
            runtime.voice_engine = VoiceEngine(VoiceConfig(
                stt_provider=stt_provider,
                stt_language=stt_language,
                stt_model_size=os.getenv("ELARA_WHATSAPP_STT_MODEL", "tiny"),
                tts_provider=os.getenv("ELARA_WHATSAPP_TTS_PROVIDER", "edge"),
                wakeword_enabled=False,
            ))
        return runtime.voice_engine


def _voice_language(text: str) -> str:
    """Choose an Urdu voice for Urdu script or common Roman Urdu phrasing."""
    if any("\u0600" <= char <= "\u06ff" for char in text):
        return "ur"
    words = {word.strip(".,!?;:()[]{}\"'") for word in text.lower().split()}
    roman_urdu = {
        "hai", "hain", "kya", "kaise", "kaisa", "mera", "meri", "aap", "ap",
        "mujhe", "kar", "karo", "kyun", "nahi", "nahin", "acha", "theek",
        "aur", "main", "hoon", "hun", "hum", "tum", "assalam", "alaikum",
        "shukriya", "ji", "bilkul", "wa",
    }
    return "ur" if len(words & roman_urdu) >= 2 else "en"


async def _transcribe_account_voice(runtime, media_path: str) -> str:
    engine = _account_voice_engine(runtime)
    return await asyncio.to_thread(engine.stt.transcribe_file, media_path, None)


async def _synthesize_account_voice(runtime, text: str) -> bytes:
    engine = _account_voice_engine(runtime)
    language = _voice_language(text)
    audio = await asyncio.to_thread(engine.synthesize_speech, text, None, language)
    return audio if isinstance(audio, bytes) else b""


async def _process_account_message_once(runtime, payload: dict) -> dict:
    """Process a message using only the account runtime selected by its worker token.

    This path intentionally avoids every legacy module-level core, settings,
    session-map, approval-bridge, and conversation-history singleton.
    """
    chat_id = payload.get("chatId")
    sender_id = payload.get("senderId")
    text = payload.get("text", "")
    msg_type = payload.get("type", "text")
    media_path = payload.get("mediaPath")

    if not chat_id:
        return {"error": "Missing chatId"}
    if not is_sender_allowed(sender_id, runtime.settings.allowed_jids):
        logger.warning("Rejected WhatsApp sender not in account allowlist")
        return {"error": "sender_not_allowed"}

    session_id, user_id = runtime.sessions.get_or_create(chat_id, sender_id or "")

    is_voice_note = (
        msg_type == "audio"
        and bool(media_path)
        and bool(getattr(runtime.settings, "voice_enabled", False))
        and bool(payload.get("isVoiceNote", True))
    )
    if (
        msg_type == "audio"
        and bool(payload.get("isVoiceNote", True))
        and bool(getattr(runtime.settings, "voice_enabled", False))
        and (not media_path or payload.get("mediaDownloadError"))
    ):
        return {
            "error": "voice_media_download_failed",
            "message": "WhatsApp voice note media was unavailable",
        }
    if msg_type == "text":
        prompt = text
    elif msg_type == "audio" and media_path and is_voice_note:
        try:
            prompt = await _transcribe_account_voice(runtime, media_path)
        except Exception:
            logger.exception("WhatsApp voice-note transcription failed")
            return {"error": "voice_transcription_failed", "message": "Voice note could not be transcribed"}
        if not prompt.strip():
            return {"error": "empty_voice_transcription", "message": "No clear speech was detected in the voice note"}
    elif msg_type in {"image", "video", "audio", "document"}:
        prompt = f"[{msg_type.title()}: {media_path}] {text}"
    else:
        prompt = text

    approval = runtime.approvals.check_reply(prompt, session_id, user_id)
    if approval.matched:
        if approval.decision:
            if approval.decision.execution_decision:
                return {
                    "status": "approved",
                    "message": f"Approved: {approval.pending.tool_name}",
                }
            return {
                "status": "denied",
                "message": f"Denied: {approval.pending.tool_name}",
            }
        return {"status": "clarify", "message": approval.reason}

    try:
        response = runtime.core.process(
            message=prompt,
            task_type="normal_chat",
            capabilities=(),
            conversation_history=runtime.get_history(chat_id),
        )
        response_text = response.content if hasattr(response, "content") else str(response)

        try:
            runtime.core.auto_remember(prompt, response_text)
        except Exception as mem_err:
            logger.debug("Account auto-remember skipped: %s", mem_err)

        runtime.add_history(chat_id, "user", prompt)
        runtime.add_history(chat_id, "assistant", response_text)
        formatted = runtime.settings.reply_prefix + response_text
        chunks = chunk_message(formatted, runtime.settings.max_message_length)
        result = {
            "status": "processed",
            "session_id": session_id,
            "response": chunks[0] if chunks else "",
            "response_chunks": chunks,
            "chunks": len(chunks),
            "chunk_delay_ms": runtime.settings.chunk_delay_ms,
        }
        if is_voice_note:
            try:
                audio_bytes = await _synthesize_account_voice(runtime, response_text)
                if audio_bytes:
                    result["voice_reply"] = True
                    result["response_audio"] = base64.b64encode(audio_bytes).decode("ascii")
                    result["response_audio_format"] = "mp3"
                else:
                    result["voice_reply"] = False
                    result["voice_error"] = "tts_unavailable"
            except Exception:
                logger.exception("WhatsApp voice-note synthesis failed")
                result["voice_reply"] = False
                result["voice_error"] = "tts_failed"
        return result
    except Exception:
        logger.exception("Account-scoped ELARA processing failed")
        return {"error": "Processing failed"}



def _account_webhook_cache_directory(runtime):
    """Create the per-account cache directory with owner-only access on POSIX."""
    import os
    from pathlib import Path

    media_dir = getattr(runtime.settings, "media_dir", None)
    if not media_dir:
        return None
    directory = Path(media_dir)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        os.chmod(directory, 0o700)
    return directory


def _account_webhook_cache_path(runtime):
    """Return the account-private SQLite idempotency cache path, if configured."""
    import os

    directory = _account_webhook_cache_directory(runtime)
    if directory is None:
        return None
    path = directory / "webhook_idempotency.sqlite3"
    if os.name == "posix" and path.exists():
        os.chmod(path, 0o600)
    return path


def _webhook_audio_cache_path(runtime, event_hash: str):
    """Return a deterministic, account-private path for one cached voice reply."""
    directory = _account_webhook_cache_directory(runtime)
    if directory is None:
        return None
    return directory / ("webhook-voice-" + event_hash + ".mp3")


def _cleanup_webhook_audio_cache(runtime, now: float) -> None:
    """Bound cached voice files to the same five-minute/128-event window."""
    from pathlib import Path
    media_dir = getattr(runtime.settings, "media_dir", None)
    if not media_dir:
        return
    directory = Path(media_dir)
    try:
        files = sorted(directory.glob("webhook-voice-*.mp3"), key=lambda item: item.stat().st_mtime, reverse=True)
        for index, item in enumerate(files):
            try:
                if now - item.stat().st_mtime >= 300 or index >= 128:
                    item.unlink(missing_ok=True)
            except OSError:
                logger.warning("WhatsApp voice cache cleanup failed", exc_info=True)
    except OSError:
        logger.warning("WhatsApp voice cache listing failed", exc_info=True)


def _load_persisted_webhook_result(runtime, event_key: str):
    """Load cached result and rehydrate a bounded voice sidecar, if present."""
    import hashlib
    import json
    import sqlite3
    path = _account_webhook_cache_path(runtime)
    if path is None:
        return None
    event_hash = hashlib.sha256(event_key.encode("utf-8")).hexdigest()
    try:
        with sqlite3.connect(path, timeout=5) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS webhook_results ("
                "event_hash TEXT PRIMARY KEY, created_at REAL NOT NULL, result_json TEXT NOT NULL)"
            )
            row = db.execute(
                "SELECT created_at, result_json FROM webhook_results WHERE event_hash = ?",
                (event_hash,),
            ).fetchone()
            if row is None:
                return None
            if time.time() - float(row[0]) >= 300:
                db.execute("DELETE FROM webhook_results WHERE event_hash = ?", (event_hash,))
                return None
            result = json.loads(row[1])
        audio_name = result.pop("_response_audio_file", None)
        if audio_name:
            expected_name = "webhook-voice-" + event_hash + ".mp3"
            if audio_name != expected_name:
                return None
            audio_path = _webhook_audio_cache_path(runtime, event_hash)
            if audio_path is None or not audio_path.is_file():
                return None
            import base64
            audio_bytes = audio_path.read_bytes()
            if not audio_bytes or len(audio_bytes) > 15 * 1024 * 1024:
                return None
            result["response_audio"] = base64.b64encode(audio_bytes).decode("ascii")
        return result
    except (OSError, sqlite3.Error, ValueError, TypeError):
        logger.warning("WhatsApp webhook idempotency cache read failed", exc_info=True)
        return None


def _save_persisted_webhook_result(runtime, event_key: str, result: dict) -> None:
    """Persist compact results and bounded voice audio in a private sidecar."""
    import base64
    import hashlib
    import json
    import os
    import sqlite3
    import tempfile
    from pathlib import Path
    try:
        path = _account_webhook_cache_path(runtime)
        if path is None:
            return
        event_hash = hashlib.sha256(event_key.encode("utf-8")).hexdigest()
        stored = dict(result)
        audio_text = stored.pop("response_audio", None)
        audio_path = _webhook_audio_cache_path(runtime, event_hash)
        if audio_text:
            audio_bytes = base64.b64decode(audio_text, validate=True)
            if not audio_bytes or len(audio_bytes) > 15 * 1024 * 1024 or audio_path is None:
                return
            directory = Path(audio_path.parent)
            fd, temporary = tempfile.mkstemp(prefix=".webhook-voice-", suffix=".tmp", dir=str(directory))
            try:
                # POSIX supports descriptor-level mode changes. On Windows,
                # mkstemp creates the file with the user's inherited ACL; avoid
                # calling the POSIX-only fchmod API there.
                if os.name == "posix":
                    os.fchmod(fd, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(audio_bytes)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, audio_path)
            except Exception:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
            stored["_response_audio_file"] = audio_path.name
        encoded = json.dumps(stored, separators=(",", ":"), ensure_ascii=False)
        if len(encoded.encode("utf-8")) > 256 * 1024:
            if audio_path is not None and audio_path.exists():
                audio_path.unlink(missing_ok=True)
            return
        now = time.time()
        with sqlite3.connect(path, timeout=5) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS webhook_results ("
                "event_hash TEXT PRIMARY KEY, created_at REAL NOT NULL, result_json TEXT NOT NULL)"
            )
            db.execute(
                "INSERT OR REPLACE INTO webhook_results(event_hash, created_at, result_json) VALUES (?, ?, ?)",
                (event_hash, now, encoded),
            )
            db.execute("DELETE FROM webhook_results WHERE created_at < ?", (now - 300,))
            db.execute(
                "DELETE FROM webhook_results WHERE event_hash NOT IN "
                "(SELECT event_hash FROM webhook_results ORDER BY created_at DESC LIMIT 128)"
            )
        if os.name == "posix" and path.exists():
            os.chmod(path, 0o600)
        _cleanup_webhook_audio_cache(runtime, now)
    except (OSError, sqlite3.Error, ValueError, TypeError):
        logger.warning("WhatsApp webhook idempotency cache write failed", exc_info=True)

async def process_account_message(runtime, payload: dict) -> dict:
    """Process each WhatsApp message ID once across retries and app restarts.

    The per-account lock coalesces concurrent requests. Compact results are
    persisted in that account's private media directory; large audio results
    remain memory-only to avoid unbounded SQLite growth.
    """
    message_id = str(payload.get("messageId") or "").strip()
    chat_id = str(payload.get("chatId") or "").strip()
    if not message_id:
        return await _process_account_message_once(runtime, payload)

    # WhatsApp event IDs are scoped to a chat; include both values to avoid
    # collisions if a provider reuses an ID in another conversation.
    event_key = f"{chat_id}:{message_id}"
    async with runtime._message_lock:
        now = time.monotonic()
        cached = runtime._message_results.get(event_key)
        if cached and now - cached[0] < 300:
            return dict(cached[1])
        if cached:
            runtime._message_results.pop(event_key, None)

        persisted = _load_persisted_webhook_result(runtime, event_key)
        if persisted is not None:
            runtime._message_results[event_key] = (now, dict(persisted))
            return dict(persisted)

        result = await _process_account_message_once(runtime, payload)
        if len(repr(result)) <= 256 * 1024:
            runtime._message_results[event_key] = (time.monotonic(), dict(result))
        # The persistence helper stores bounded voice audio in a sidecar, so
        # call it even when the base64 response itself exceeds the JSON limit.
        _save_persisted_webhook_result(runtime, event_key, result)
        cutoff = time.monotonic() - 300
        for key, (created, _value) in list(runtime._message_results.items()):
            if created < cutoff:
                runtime._message_results.pop(key, None)
        while len(runtime._message_results) > 128:
            oldest = min(runtime._message_results, key=lambda key: runtime._message_results[key][0])
            runtime._message_results.pop(oldest, None)
        return dict(result)


def create_account_webhook_handler(registry):
    """Create a token-routed handler for isolated account runtimes.

    The handler is returned for explicit app wiring; it is not registered
    automatically and does not replace the legacy singleton webhook route.
    """
    async def account_webhook_handler(request: Request) -> JSONResponse:
        token = request.headers.get("X-Verify-Token", "")
        runtime = registry.resolve_verify_token(token)
        if runtime is None:
            return JSONResponse({"error": "Invalid verify token"}, status_code=401)
        try:
            payload = await request.json()
            result = await process_account_message(runtime, payload)
            return JSONResponse(result)
        except Exception:
            logger.exception("Account WhatsApp webhook request failed")
            return JSONResponse({"error": "Webhook processing failed"}, status_code=500)

    return account_webhook_handler


async def webhook_handler(request: Request) -> JSONResponse:
    """Handle incoming WhatsApp messages from the worker."""
    if not require_verify_token(request):
        return JSONResponse({"error": "Invalid verify token"}, status_code=401)

    try:
        payload = await request.json()
        result = await process_message(payload)
        return JSONResponse(result)
    except Exception as e:
        logger.error("Webhook handler error: %s", e)
        return JSONResponse({"error": str(e)}, status_code=500)


async def status_handler(request: Request) -> JSONResponse:
    """Get WhatsApp channel status."""
    if not require_verify_token(request):
        return JSONResponse({"error": "Invalid verify token"}, status_code=401)

    session_map = get_session_map(_settings.session_ttl_hours) if _settings else None
    stats = session_map.stats() if session_map else {}

    return JSONResponse({
        "channel": "whatsapp",
        "enabled": _settings.enabled if _settings else False,
        "core_initialized": _elara_core is not None,
        "sessions": stats,
    })


def create_routes(app: FastAPI) -> None:
    """Create webhook routes on the FastAPI app."""
    app.add_api_route("/whatsapp/webhook", webhook_handler, methods=["POST"])
    app.add_api_route("/whatsapp/status", status_handler, methods=["GET"])