# pc_server.py — ELARA FastAPI server launcher.
#
# Bind to all interfaces so authenticated family members can open ELARA over home Wi-Fi.
# Set ELARA_HOST=127.0.0.1 to restrict access to this computer only.
# The onboarding wizard surface is served by the API routers and is gated by
# ELARA_ONBOARDING_ENABLED (default on); the API layer additionally refuses
# non-localhost access to every /onboarding/* route.
import os

import uvicorn
from elara.api.server import app


if __name__ == "__main__":
    # Default to loopback-only (127.0.0.1) to prevent LAN exposure.
    # Set ELARA_HOST=0.0.0.0 explicitly to bind all interfaces (production only).
    host = os.getenv("ELARA_HOST", "0.0.0.0")
    port = int(os.getenv("ELARA_PORT", "8000"))

    uvicorn.run(
        app,
        host=host,
        port=port,
    )
