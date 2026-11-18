import os

import uvicorn
from elara.api.server import app


if __name__ == "__main__":
    # Default to loopback-only (127.0.0.1) to prevent LAN exposure.
    # Set ELARA_HOST=0.0.0.0 explicitly to bind all interfaces (production only).
    host = os.getenv("ELARA_HOST", "127.0.0.1")
    port = int(os.getenv("ELARA_PORT", "8000"))

    uvicorn.run(
        app,
        host=host,
        port=port,
    )
