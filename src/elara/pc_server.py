import os

import uvicorn
from elara.api.server import app


if __name__ == "__main__":
    host = os.getenv("ELARA_HOST", "0.0.0.0")
    port = int(os.getenv("ELARA_PORT", "8000"))

    uvicorn.run(
        app,
        host=host,
        port=port,
    )
