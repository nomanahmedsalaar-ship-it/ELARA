#!/usr/bin/env python3
"""elara onboard — standalone CLI for driving the ELARA first-run wizard.

Used by scripts/install.sh to auto-launch / auto-complete the onboarding
wizard after a fresh install. Talks only to the local server (default
http://127.0.0.1:8000/onboarding), so it never touches the network.

Usage:
    scripts/cli.py onboard status [--json]
    scripts/cli.py onboard complete --email E --password P [--name N] [--role R]
    scripts/cli.py onboard reset [--confirm]
    scripts/cli.py onboard open
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import webbrowser
from urllib import error as url_error
from urllib import request as url_request

DEFAULT_BASE = os.environ.get("ELARA_ONBOARDING_URL", "http://127.0.0.1:8000")
ONBOARDING_PATH = "/onboarding/"


def _base() -> str:
    base = os.environ.get("ELARA_ONBOARDING_URL", DEFAULT_BASE)
    return base.rstrip("/")


def _url(path: str) -> str:
    return _base() + path


def _request(method: str, path: str, payload: dict | None = None) -> dict:
    url = _url(path)
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = url_request.Request(url, data=data, method=method, headers=headers)
    try:
        with url_request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return {"status": resp.status, "body": json.loads(raw) if raw else {}}
    except url_error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {"detail": raw}
        return {"status": exc.code, "body": parsed, "error": True}
    except url_error.URLError as exc:
        return {"status": 0, "body": {}, "error": True, "detail": str(exc.reason)}


def cmd_status(args: argparse.Namespace) -> int:
    result = _request("GET", ONBOARDING_PATH + "check_ready")
    if result.get("error"):
        print(f"error: {result.get('detail', result.get('body', 'unknown'))}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result["body"], indent=2))
    else:
        b = result["body"]
        print(f"ready: {b.get('ready')}")
        print(f"first_run: {b.get('first_run')}")
        print(f"completed: {b.get('completed')}")
        print(f"current_step: {b.get('current_step')}")
        print(f"wizard_url: {b.get('wizard_url')}")
        why = b.get("why_not_ready")
        if why:
            print(f"why_not_ready: {why}")
    return 0 if result["body"].get("ready") else 1


def cmd_complete(args: argparse.Namespace) -> int:
    payload = {
        "email": args.email,
        "password": args.password,
        "name": args.name or "",
        "role": args.role,
    }
    if args.providers:
        try:
            payload["providers"] = json.loads(args.providers)
        except ValueError:
            print(f"error: --providers is not valid JSON: {args.providers}", file=sys.stderr)
            return 1

    result = _request("POST", ONBOARDING_PATH + "complete", payload)
    if result.get("error"):
        print(f"error: {result.get('detail', result.get('body', 'unknown'))}", file=sys.stderr)
        return 1
    print(f"complete: {result['body'].get('ready')}")
    print(f"first_admin_email: {result['body'].get('first_admin_email')}")
    return 0 if result["body"].get("ready") else 1


def cmd_reset(args: argparse.Namespace) -> int:
    payload = {"confirm": args.confirm}
    result = _request("POST", ONBOARDING_PATH + "reset", payload)
    if result.get("error"):
        print(f"error: {result.get('detail', result.get('body', 'unknown'))}", file=sys.stderr)
        return 1
    b = result["body"]
    print(f"reset: {b.get('reset')}")
    print(f"first_run: {b.get('first_run')}")
    return 0 if b.get("first_run") else 1


def cmd_open(args: argparse.Namespace) -> int:
    url = _url(ONBOARDING_PATH)
    if webbrowser.open(url):
        print(f"opened {url}")
        return 0
    print(f"warning: could not open {url} in a browser", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="elara onboard",
        description="ELARA onboarding wizard CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show onboarding readiness")
    p_status.add_argument("--json", action="store_true", help="Print raw JSON")
    p_status.set_defaults(func=cmd_status)

    p_complete = sub.add_parser("complete", help="Mark first-run setup complete")
    p_complete.add_argument("--email", required=True, help="First admin email")
    p_complete.add_argument("--password", required=True, help="First admin password")
    p_complete.add_argument("--name", default="", help="First admin display name")
    p_complete.add_argument(
        "--role", default="admin", choices=["admin", "editor", "viewer"], help="First admin role"
    )
    p_complete.add_argument(
        "--providers",
        help="Optional JSON object of provider facts (e.g. '{\"ollama_url\":\"...\"}')",
    )
    p_complete.set_defaults(func=cmd_complete)

    p_reset = sub.add_parser("reset", help="Reset onboarding to a fresh install state")
    p_reset.add_argument("--confirm", action="store_true", help="Confirm the reset")
    p_reset.set_defaults(func=cmd_reset)

    p_open = sub.add_parser("open", help="Open the wizard in the browser")
    p_open.set_defaults(func=cmd_open)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
