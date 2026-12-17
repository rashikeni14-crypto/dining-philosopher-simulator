"""Unified launcher for the Dining Philosophers Problem Simulator web dashboard."""

from __future__ import annotations

import argparse
import uvicorn

from engine import format_cli_banner


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch Dining Philosophers Web Dashboard")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    args = parser.parse_args()

    print(format_cli_banner(args.host, args.port))
    uvicorn.run("web.app:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
