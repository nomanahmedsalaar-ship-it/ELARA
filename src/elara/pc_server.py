# pc_server.py — ELARA FastAPI server launcher.
#
# Bind to all interfaces so authenticated family members can open ELARA over home Wi-Fi.
# Set ELARA_HOST=127.0.0.1 to restrict access to this computer only.
# The onboarding wizard surface is served by the API routers and is gated by
# ELARA_ONBOARDING_ENABLED (default on); the API layer additionally refuses
# non-localhost access to every /onboarding/* route.
import logging
import os

import uvicorn
from elara.network import discover_primary_lan_ipv4
from elara.api.server import app


if __name__ == "__main__":
    # ELARA is available to authenticated devices on the home LAN by default.
    # Set ELARA_HOST=127.0.0.1 to restrict access to this computer only.
    logger = logging.getLogger("elara.launcher")
    host = os.getenv("ELARA_HOST", "0.0.0.0")
    port = int(os.getenv("ELARA_PORT", "8000"))

    if host in {"0.0.0.0", "::"}:
        lan_ip = discover_primary_lan_ipv4()
        if lan_ip:
            logger.info("ELARA dashboard on this network: http://%s:%s/ui/", lan_ip, port)
            logger.info("For Google sign-in from other devices, configure a trusted HTTPS hostname and certificate.")
        else:
            logger.info("ELARA is listening on all interfaces; LAN address could not be detected automatically.")

    uvicorn.run(
        app,
        host=host,
        port=port,
    )
