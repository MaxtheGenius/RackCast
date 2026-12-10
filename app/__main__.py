"""Start the RackCast web application: ``python -m app [--host HOST] [--port PORT]``."""

from __future__ import annotations

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the RackCast web application.")
    parser.add_argument("--host", default="127.0.0.1", help="interface to listen on (0.0.0.0 to share it)")
    parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args()
    print(f"RackCast is running at http://{arguments.host}:{arguments.port} (press Ctrl+C to stop)")
    uvicorn.run("app.server:app", host=arguments.host, port=arguments.port, log_level="warning")


if __name__ == "__main__":
    main()
