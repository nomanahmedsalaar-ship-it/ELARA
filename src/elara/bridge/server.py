#!/usr/bin/env python3
"""
ELARA Bridge Server

Mirrors Hermes bridge architecture:
- Runs on 0.0.0.0:8765 (external LAN access)
- Connects to ELARA Gateway at 127.0.0.1:8000
- Handles WhatsApp WebSocket connections
- Forwards messages between WhatsApp clients and ELARA Core
"""

import asyncio
import logging
import os
import sys
from typing import Dict, Optional
from dataclasses import dataclass, field
from datetime import datetime, timezone

import websockets
import httpx

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("elara.bridge")

# Configuration
BRIDGE_HOST = os.environ.get("ELARA_BRIDGE_HOST", "0.0.0.0")
BRIDGE_PORT = int(os.environ.get("ELARA_BRIDGE_PORT", "8765"))
GATEWAY_URL = os.environ.get("ELARA_GATEWAY_URL", "http://127.0.0.1:8000")
GATEWAY_WS_URL = os.environ.get("ELARA_GATEWAY_WS_URL", "ws://127.0.0.1:8000/ws/live")

# Session management
@dataclass
class BridgeSession:
    session_id: str
    client_ws: websockets.WebSocketServerProtocol  # type: ignore
    gateway_ws: Optional[websockets.WebSocketClientProtocol] = None
    user_id: Optional[str] = None
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

class ElaraBridge:
    def __init__(self):
        self.sessions: Dict[str, BridgeSession] = {}
        self.gateway_client: Optional[httpx.AsyncClient] = None
        self.running = False
    
    async def start(self):
        self.gateway_client = httpx.AsyncClient(base_url=GATEWAY_URL, timeout=30.0)
        self.running = True
        logger.info(f"ELARA Bridge starting on {BRIDGE_HOST}:{BRIDGE_PORT}")
        logger.info(f"Gateway: {GATEWAY_URL}")
    
    async def stop(self):
        self.running = False
        # Close all sessions
        for session in self.sessions.values():
            await self._close_session(session)
        self.sessions.clear()
        if self.gateway_client:
            await self.gateway_client.aclose()
        logger.info("ELARA Bridge stopped")
    
    async def _close_session(self, session: BridgeSession):
        try:
            if session.client_ws and not session.client_ws.closed:
                await session.client_ws.close()
        except Exception as e:
            logger.warning(f"Error closing client WS: {e}")
        try:
            if session.gateway_ws and not session.gateway_ws.closed:
                await session.gateway_ws.close()
        except Exception as e:
            logger.warning(f"Error closing gateway WS: {e}")
    
    async def handle_client(self, client_ws: websockets.WebSocketServerProtocol):  # type: ignore
        """New connection handler for websockets 16.x"""
        session_id = f"bridge_{id(client_ws)}_{datetime.now(timezone.utc).timestamp()}"
        session = BridgeSession(session_id=session_id, client_ws=client_ws)
        self.sessions[session_id] = session
        
        logger.info(f"New bridge connection: {session_id} from {getattr(client_ws, 'remote_address', 'unknown')}")
        
        try:
            # Connect to gateway
            session.gateway_ws = await websockets.connect(GATEWAY_WS_URL)
            logger.info(f"Connected to gateway for session {session_id}")
            
            # Start forwarding tasks
            client_to_gateway = asyncio.create_task(self._forward_client_to_gateway(session))
            gateway_to_client = asyncio.create_task(self._forward_gateway_to_client(session))
            
            # Wait for either to complete
            done, pending = await asyncio.wait(
                [client_to_gateway, gateway_to_client],
                return_when=asyncio.FIRST_COMPLETED
            )
            
            # Cancel the other
            for task in pending:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                    
        except Exception as e:
            logger.error(f"Bridge error for {session_id}: {e}", exc_info=True)
        finally:
            await self._close_session(session)
            self.sessions.pop(session_id, None)
            logger.info(f"Bridge session closed: {session_id}")
    
    async def _forward_client_to_gateway(self, session: BridgeSession):
        """Forward messages from WhatsApp client to ELARA gateway."""
        try:
            async for message in session.client_ws:
                session.last_activity = datetime.now(timezone.utc)
                try:
                    if session.gateway_ws and not session.gateway_ws.closed:
                        await session.gateway_ws.send(message)
                    else:
                        logger.warning(f"Gateway WS closed, dropping message for {session.session_id}")
                        break
                except Exception as e:
                    logger.error(f"Forward client->gateway error: {e}")
                    break
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Client WS closed for {session.session_id}")
    
    async def _forward_gateway_to_client(self, session: BridgeSession):
        """Forward messages from ELARA gateway to WhatsApp client."""
        try:
            async for message in session.gateway_ws:
                session.last_activity = datetime.now(timezone.utc)
                try:
                    await session.client_ws.send(message)
                except websockets.exceptions.ConnectionClosed:
                    logger.info(f"Client WS closed for {session.session_id}")
                    break
                except Exception as e:
                    logger.error(f"Forward gateway->client error: {e}")
                    break
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Gateway WS closed for {session.session_id}")

async def main():
    bridge = ElaraBridge()
    await bridge.start()
    
    try:
        async with websockets.serve(bridge.handle_client, BRIDGE_HOST, BRIDGE_PORT):
            logger.info(f"ELARA Bridge listening on {BRIDGE_HOST}:{BRIDGE_PORT}")
            await asyncio.Future()  # Run forever
    except KeyboardInterrupt:
        logger.info("Shutdown requested")
    finally:
        await bridge.stop()

if __name__ == "__main__":
    asyncio.run(main())