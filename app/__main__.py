"""Start the RackCast web application: ``python -m app [--host HOST] [--port PORT] [--dev]``."""

from __future__ import annotations

import argparse
import os

import uvicorn


def main() -> None:
    """Parse the command line and serve the application with uvicorn."""
    parser = argparse.ArgumentParser(description="Run the RackCast web application.")
    parser.add_argument("--host", default="127.0.0.1", help="interface to listen on (0.0.0.0 to share it)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--dev", action="store_true",
                        help="serve the frontend sources instead of their build (app/static/dist)")
    arguments = parser.parse_args()
    if arguments.dev:
        os.environ["RACKCAST_DEV"] = "1"
    print(f"RackCast is running at http://{arguments.host}:{arguments.port} (press Ctrl+C to stop)")
    uvicorn.run("app.server:app", host=arguments.host, port=arguments.port, log_level="warning")


if __name__ == "__main__":
    main()
