#!/usr/bin/env python3
"""One Nana wake: fetch the owner's year, knit only what's new, say one
specific thing, persist memory (ledger + sweater + care label) on disk.

Run inside the Sprite (gateway transport) on a sparse schedule, or locally
(local connector transport). Exit 3 if GitHub rate-limited us mid-fetch —
whatever was fetched is still knitted, and the next wake dedupes by id.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nana  # noqa: E402
from fetch import fetch_year, pick_transport  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("username", nargs="?",
                    default=os.environ.get("NANA_OWNER", "pikyoe"))
    import datetime as _dt
    ap.add_argument("--year", type=int, default=_dt.datetime.now(_dt.timezone.utc).year)
    ap.add_argument("--tz-offset", type=float, default=7)
    ap.add_argument("--transport", default="auto",
                    choices=["auto", "gateway", "local", "public"])
    ap.add_argument("--data", default=None, help="data dir (default nana_data)")
    args = ap.parse_args(argv)

    transport = pick_transport(args.transport)
    events, report = fetch_year(transport, args.username, args.year,
                                args.tz_offset)
    state = nana.wake(args.username, events, data=args.data)
    print(json.dumps({"fetch": report, "state": state}, indent=2))
    return 0 if report["complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
