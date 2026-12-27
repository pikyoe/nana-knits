#!/usr/bin/env python3
"""Nana Knits thin Sprite runtime. Stdlib only, no build step.

Serves on $PORT (default 8080, the Sprite URL port):
  GET /              Nana's page: sweater, her latest remark, counters
  GET /sweater.svg   the sweater (her memory, rendered)
  GET /care-label    care label text
  GET /nana.json     state: counters + what Nana said last wake
  GET /gift?user=X   knit a public username's year (cached per day on disk,
                     separate ledger per guest; never touches Nana's own)

Waking/knitting new rows is wake.py, run on a schedule or by hand — the
server itself never polls GitHub, so the Sprite can sleep when idle.
"""
import html, json, os, re, sys, threading, time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nana  # noqa: E402
from fetch import fetch_year, pick_transport, USERNAME_RE, RateLimited  # noqa: E402

DATA = nana.DATA
OWNER = os.environ.get("NANA_OWNER", "pikyoe")
_GIFT_LOCK = threading.Lock()
_GIFT_HITS = {}          # ip -> [timestamps], 3 gift knits/hour/IP
_GIFT_DAY = {"date": "", "count": 0}   # max 20 fresh gift knits/day total
def _gift_allowed(ip):
    now = time.time()
    with _GIFT_LOCK:
        hits = [t for t in _GIFT_HITS.get(ip, []) if now - t < 3600]
        if len(hits) >= 3:
            return False
        today = date.today().isoformat()
        if _GIFT_DAY["date"] != today:
            _GIFT_DAY.update(date=today, count=0)
        if _GIFT_DAY["count"] >= 20:
            return False
        hits.append(now); _GIFT_HITS[ip] = hits; _GIFT_DAY["count"] += 1
        return True


def _read(path, fallback=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return fallback


def gift_sweater(username):
    """Knit (or reuse today's cached knit of) a guest's year."""
    if not USERNAME_RE.match(username):
        raise ValueError("invalid username")
    gdir = os.path.join(DATA, "gift", username.lower())
    stamp = os.path.join(gdir, "knitted-on.txt")
    if _read(stamp).strip() == date.today().isoformat() and \
            os.path.exists(os.path.join(gdir, "sweater.svg")):
        return _read(os.path.join(gdir, "sweater.svg")), \
            json.loads(_read(os.path.join(gdir, "nana.json"), "{}"))
    transport = pick_transport("auto")
    events, report = fetch_year(transport, username, tz_offset=0)
    state = nana.wake(username, events, data=gdir)
    if report.get("complete"):
        os.makedirs(gdir, exist_ok=True)
        with open(stamp, "w") as f:
            f.write(date.today().isoformat())
    # incomplete (rate-limited) knits are shown but never cached for the day
    return _read(os.path.join(gdir, "sweater.svg")), state


def index_page():
    state = json.loads(_read(os.path.join(DATA, "nana.json"), "{}"))
    counters = state.get("counters", {})
    said = html.escape(state.get("nana_said", "Nana is resting."))
    rows = "".join(
        f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>"
        for k, v in sorted(counters.items()))
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Nana Knits</title><style>
body{{background:#1B2A4A;color:#E8E0D0;font-family:monospace;text-align:center}}
img{{max-width:96vw;height:auto}} table{{margin:1em auto;border-collapse:collapse}}
td{{padding:.2em .8em;border:1px solid #F2A7C3}} a{{color:#F2A7C3}}
.bubble{{display:inline-block;background:#F2A7C3;color:#1B2A4A;border-radius:1em;
padding:.6em 1em;max-width:34em}}</style></head><body>
<h1>🧶 Nana Knits 🦉</h1>
<p class="bubble">“{said}”</p>
<p><img src="/sweater.svg" alt="The ugliest sweater alive"></p>
<table>{rows}</table>
<p><a href="/care-label">care label</a> · <a href="/sweater.svg">sweater.svg</a></p>
<form action="/gift"><label>Give Nana your username:
<input name="user" pattern="[A-Za-z0-9-]+" required></label>
<button>knit my year</button></form>
<p>Built during Fly.io Hack-mas. Nana lives on a Sprite; the sweater file
is her memory. GitHub runs through a connector — the token never touches
the Sprite.</p></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep Sprite logs quiet
        pass

    def _send(self, body, ctype="text/html; charset=utf-8", code=200):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            self._send(index_page())
        elif url.path == "/sweater.svg":
            self._send(_read(os.path.join(DATA, "sweater.svg"),
                             "<svg xmlns='http://www.w3.org/2000/svg'/>"),
                       "image/svg+xml")
        elif url.path == "/care-label":
            self._send(_read(os.path.join(DATA, "exports", "care-label.txt"),
                             "Nana has not knitted yet."),
                       "text/plain; charset=utf-8")
        elif url.path == "/nana.json":
            self._send(_read(os.path.join(DATA, "nana.json"), "{}"),
                       "application/json")
        elif url.path == "/gift":
            user = (parse_qs(url.query).get("user") or [""])[0].strip()
            if not _gift_allowed(self.client_address[0]):
                self._send("<p>Nana is resting. Try again later, dear.</p>",
                           code=429)
                return
            try:
                svg, state = gift_sweater(user)
            except ValueError as e:
                self._send(f"<p>Nana cannot knit that: "
                           f"{html.escape(str(e))}</p>", code=400)
                return
            except RateLimited:
                self._send("<p>GitHub told Nana to slow down. "
                           "Try again in a few minutes.</p>", code=503)
                return
            except Exception:
                self._send("<p>Nana dropped a stitch fetching that year. "
                           "Check the username and try again.</p>", code=502)
                return
            said = html.escape(state.get("nana_said", ""))
            self._send(f"""<!doctype html><meta charset="utf-8">
<title>Nana knitted {html.escape(user)}</title>
<body style="background:#1B2A4A;color:#E8E0D0;font-family:monospace;text-align:center">
<h1>Nana knitted {html.escape(user)}'s year</h1>
<p>“{said}”</p>{svg}<p><a style="color:#F2A7C3" href="/">back to Nana</a></p>""")
        elif url.path == "/healthz":
            self._send("ok", "text/plain")
        else:
            self._send("Nana does not knit that page.", code=404)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print(f"Nana Knits serving on :{port} (data={DATA}, owner={OWNER})")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
