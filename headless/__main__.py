"""Entry point for the headless UO client.

Usage:
    python -m headless --agent Aldric --user admin --pass admin
    python -m headless --agent Cedric --server 192.168.1.100 --port 2593
"""

import argparse
import asyncio
import logging
import sys

from .client import HeadlessClient


def main():
    parser = argparse.ArgumentParser(
        description="Headless Python UO Client — connects to ServUO without a GUI"
    )
    parser.add_argument("--agent", required=True,
                        help="Character name to play (must exist on the account)")
    parser.add_argument("--user", default="admin",
                        help="ServUO account username (default: admin)")
    parser.add_argument("--pass", dest="password", default="admin",
                        help="ServUO account password (default: admin)")
    parser.add_argument("--server", default="127.0.0.1",
                        help="ServUO server address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=2593,
                        help="ServUO server port (default: 2593)")
    parser.add_argument("--coordinator-host", default="127.0.0.1",
                        help="Coordinator address (default: 127.0.0.1)")
    parser.add_argument("--coordinator-port", type=int, default=9999,
                        help="Coordinator port (default: 9999)")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="Logging level (default: INFO)")

    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    client = HeadlessClient(
        server_host=args.server,
        server_port=args.port,
        username=args.user,
        password=args.password,
        char_name=args.agent,
        coordinator_host=args.coordinator_host,
        coordinator_port=args.coordinator_port,
    )

    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print("\nShutting down...")
        sys.exit(0)


if __name__ == "__main__":
    main()
