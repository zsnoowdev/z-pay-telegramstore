import sys

import uvicorn

from app.config import load_settings
from app.webhook import create_app


def main() -> None:
    try:
        settings = load_settings()
    except ValueError as error:
        sys.exit(str(error))
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        workers=1,
        timeout_graceful_shutdown=30,
        server_header=False,
    )


if __name__ == "__main__":
    main()
