"""ticktickback command line.

Usage:
  ticktickback auth [--client-id ID --client-secret SECRET]
      One-time OAuth: prints the authorize URL, you approve it in a browser
      and paste the redirected URL (or just the code) back. Tokens are saved
      to ~/.config/ticktickback/tokens.json (mode 0600).
      The app must register redirect URI http://localhost:8080/callback
      (the default; --redirect-uri overrides it).

  ticktickback backup [--out-dir DIR] [--reference MANUAL.csv]
      Fetch everything via the API and write TickTick-backup-YYYY-MM-DD.csv
      plus a .manifest.json. With --reference, verify the result against a
      manual backup afterwards.

  ticktickback verify REFERENCE.csv GENERATED.csv [--ignore Reminder,...]
      Compare two native backup files, keyed by task, summarized per column.

"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date

from . import __version__
from .api import DEFAULT_CONFIG_FILE, DEFAULT_TOKEN_FILE, Client, TickTickError, TokenStore
from .backup import COMPLETED_SINCE, run_backup
from .verify import compare, format_diff


def _load_config(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_config(path: str, config: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(config, f, indent=2)
    os.chmod(path, 0o600)


def _make_client(args) -> Client:
    config = _load_config(args.config)
    client_id = args.client_id or config.get("client_id")
    client_secret = args.client_secret or config.get("client_secret")
    if not client_id or not client_secret:
        raise TickTickError(
            "need a TickTick developer app: pass --client-id/--client-secret "
            "or put them in ~/.config/ticktickback/config.json "
            "(create the app at https://developer.ticktick.com/manage)"
        )
    store = TokenStore(args.token_file)
    warning = store.check_permissions()
    if warning:
        print(warning, file=sys.stderr)
    return Client(client_id, client_secret, store)


def cmd_auth(args) -> int:
    config = _load_config(args.config)
    if args.client_id:
        config["client_id"] = args.client_id
    if args.client_secret:
        config["client_secret"] = args.client_secret
    if not config.get("client_id") or not config.get("client_secret"):
        raise TickTickError(
            "pass --client-id and --client-secret (from your TickTick "
            "developer app) on the first run"
        )
    _save_config(args.config, config)
    client = Client(config["client_id"], config["client_secret"], TokenStore(args.token_file))
    redirect_uri = args.redirect_uri
    url = client.authorize_url(redirect_uri, scope="tasks:read")
    print("Open this URL, approve access, and paste the URL you land on")
    print("(or just the code= value):\n")
    print(url)
    pasted = input("\nPaste: ").strip()
    match = re.search(r"[?&]code=([^&]+)", pasted)
    code = match.group(1) if match else pasted
    client.exchange_code(code, redirect_uri)
    print(f"Tokens saved to {args.token_file} (mode 0600).")
    return 0


def cmd_backup(args) -> int:
    client = _make_client(args)
    out_dir = args.out_dir
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"TickTick-backup-{date.today().isoformat()}.csv")
    manifest = run_backup(client, out_path, completed_since=args.completed_since)
    print(f"Wrote {out_path}")
    print(
        f"tasks: {manifest['tasks_total']} "
        f"(open {manifest['open']}, completed {manifest['completed']})"
    )
    manifest_path = out_path.rsplit(".", 1)[0] + ".manifest.json"
    print(f"Manifest: {manifest_path} (known API gaps are listed there)")
    if args.reference:
        print()
        return cmd_verify(argparse.Namespace(
            reference=args.reference,
            generated=out_path,
            ignore="Reminder",
        ))
    return 0


def cmd_verify(args) -> int:
    ignore = {c.strip() for c in (args.ignore or "").split(",") if c.strip()}
    diff = compare(args.reference, args.generated, ignore)
    print(format_diff(diff))
    suffix = "(ignoring: %s)" % (", ".join(sorted(ignore)) or "nothing")
    if diff.is_identical():
        print(f"IDENTICAL {suffix}")
        return 0
    if not diff.has_unexpected():
        print(f"ONLY EXPECTED DIFFERENCES {suffix}")
        return 0
    print("DIFFERENCES FOUND")
    return 1




def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ticktickback",
        description="Back up TickTick tasks in TickTick's own native backup format.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", default=DEFAULT_CONFIG_FILE,
                        help="config file with client_id/client_secret")
    parser.add_argument("--token-file", default=DEFAULT_TOKEN_FILE,
                        help="OAuth token file")
    sub = parser.add_subparsers(dest="command", required=True)

    p_auth = sub.add_parser("auth", help="one-time OAuth authorization")
    p_auth.add_argument("--client-id")
    p_auth.add_argument("--client-secret")
    p_auth.add_argument("--redirect-uri", default="http://localhost:8080/callback")
    p_auth.set_defaults(func=cmd_auth)

    p_backup = sub.add_parser("backup", help="fetch everything, write native backup CSV")
    p_backup.add_argument("--client-id")
    p_backup.add_argument("--client-secret")
    p_backup.add_argument("--out-dir", default="ticktickback-backups")
    p_backup.add_argument("--reference", help="manual backup CSV to verify against")
    p_backup.add_argument("--completed-since", type=date.fromisoformat,
                          default=COMPLETED_SINCE,
                          help="fetch completed tasks from this date (YYYY-MM-DD)")
    p_backup.set_defaults(func=cmd_backup)

    p_verify = sub.add_parser("verify", help="compare two native backup CSVs")
    p_verify.add_argument("reference")
    p_verify.add_argument("generated")
    p_verify.add_argument("--ignore", default="", help="comma-separated columns to ignore")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except TickTickError as exc:
        print(f"ticktickback: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
