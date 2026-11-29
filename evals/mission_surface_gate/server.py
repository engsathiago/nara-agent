"""Minimal loopback HTTP host for Nara's real authenticated dashboard app."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from nara_cli import web_server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    args = parser.parse_args()
    web_server._configure_auth_gate("127.0.0.1", False, None, None)
    args.token_file.write_text(web_server._SESSION_TOKEN, encoding="utf-8")
    args.token_file.chmod(0o600)
    uvicorn.run(web_server.app, host="127.0.0.1", port=args.port, log_level="error")


if __name__ == "__main__":
    main()
