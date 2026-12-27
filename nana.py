#!/usr/bin/env python3
"""Nana Knits — a grandmother agent who knits your GitHub year into an ugly sweater.

Runs on a Fly.io Sprite. GitHub is reached through a Sprites connector, so the
token never enters the Sprite. The sweater file + ledger on disk ARE Nana's
memory: she sleeps, wakes, knits the new day, and remembers every row before.

Stdlib only. Deterministic renderer: same ledger -> identical sweater.svg.
"""
import hashlib, html, json, os, random, re, sys
from collections import Counter, defaultdict
from datetime import date, timedelta

DATA = os.environ.get("NANA_DATA", os.path.join(os.path.dirname(__file__), "nana_data"))
PALETTE = ["#D9A404", "#C2188B", "#0E7C7B", "#D95D26", "#5B2A86", "#7A9B2E", "#F2A7C3", "#6B4226"]
PALE = "#E8E0D0"
ROBOT_RE = re.compile(
    r"(^\s*(snapshot|auto[- ]?(update|refresh|commit|snapshot))\b"
    r"|chore\(data\)|\bdata (refresh|snapshot|update)\b|\brefresh (data|snapshot)\b"
    r"|\[bot\]|dependabot|renovate)", re.I)
FIX_RE = re.compile(r"\b(fix|fixes|fixed|bugfix|hotfix|patch)\b", re.I)

# ---------- ledger (append-only memory, idempotent) ----------
def ledger_path(data=None): return os.path.join(data or DATA, "ledger.jsonl")
def load_ledger(data=None):
    if not os.path.exists(ledger_path(data)): return []
    with open(ledger_path(data)) as f:
        return [json.loads(l) for l in f if l.strip()]
def append_events(events, data=None):
    """Append only events whose id is new — including duplicates inside the
    same batch (search-API pages overlap). Returns the ones actually knitted."""
    seen = {e["id"] for e in load_ledger(data)}
    fresh = []
    for e in events:
        if e["id"] not in seen:
            seen.add(e["id"])
            fresh.append(e)
    if fresh:
        os.makedirs(data or DATA, exist_ok=True)
        with open(ledger_path(data), "a") as f:
            for e in fresh: f.write(json.dumps(e, sort_keys=True) + "\n")
    return fresh

# ---------- signal classification (honest signals only) ----------
def classify_commit(sha, repo, message, local_hour, day):
    if ROBOT_RE.search(message or ""):
        signal = "robot_chore"          # Nana does not knit robot chores
    elif 0 <= local_hour < 5:
        signal = "owl"                  # author-date local hour, not raw UTC
    elif FIX_RE.search(message or ""):
        signal = "snowflake"
    else:
        signal = "stitch"
    return {"id": f"commit:{sha}", "type": "commit", "date": day,
            "local_hour": local_hour, "repo": repo, "signal": signal}

def classify_pr(repo, number, state, updated_day, merged_day=None, known_moth=False):
    """Moth hole for a PR abandoned >14d; repair patch when it finally lands."""
    if known_moth and state in ("merged", "closed"):
        return {"id": f"pr:{repo}#{number}:repair", "type": "pr", "date": merged_day or updated_day,
                "repo": repo, "signal": "repair_patch"}
    if state == "open":
        return {"id": f"pr:{repo}#{number}", "type": "pr", "date": updated_day,
                "repo": repo, "signal": "moth_hole"}
    if state == "merged":
        return {"id": f"pr:{repo}#{number}:merged", "type": "pr", "date": merged_day or updated_day,
                "repo": repo, "signal": "star"}
    return None

def repo_button(repo, created_day):
    return {"id": f"repo:{repo}:created", "type": "repo", "date": created_day,
            "repo": repo, "signal": "button"}

# ---------- Nana's voice (template ledger first, no LLM needed to be rude) ----------
def nana_says(events, history):
    """One specific observation per wake, with callbacks to her own memory."""
    counts = Counter(e["signal"] for e in history)
    new = Counter(e["signal"] for e in events)
    if new.get("repair_patch"):
        return "Mended. Not forgiven, mended. That hole had a name, dear."
    if new.get("owl"):
        total = counts.get("owl", 0)
        if total >= 3: return f"Owl number {total} this year. The owls are forming a union."
        return "Another 3 a.m. commit. Sleep is also a feature, dear."
    if new.get("moth_hole"):
        return "A pull request, abandoned. The moths send their regards."
    if new.get("button"):
        return f"A new repository. That makes {counts.get('button',0)}. Finishing is also a hobby."
    if new.get("snowflake"):
        return "A bug actually fixed. A snowflake. I shall pretend to be surprised."
    if events and all(e["signal"] == "robot_chore" for e in events):
        return "Only robot chores today. Nana does not knit robot chores."
    if not events:
        if counts.get("owl", 0) >= 3:
            return (f"Nothing new today. The {counts['owl']} owls from before "
                    f"are still forming a union.")
        return "Nothing new. Even grandmothers rest. The sweater remembers, though."
    return "Knitted. One more row in the honest year."

# ---------- deterministic sweater renderer ----------
def _rng(seed): return random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:12], 16))
def _row_color(day, repo, prev):
    idx = int(hashlib.sha256(f"{day}:{repo}".encode()).hexdigest()[:6], 16) % len(PALETTE)
    if PALETTE[idx] == prev: idx = (idx + 3) % len(PALETTE)   # never harmonious twice
    return PALETTE[idx]

def _symbol(signal, x, y, rng):
    rot = rng.uniform(-3, 3)
    if signal == "owl":
        return (f'<g transform="rotate({rot:.1f} {x} {y})"><ellipse cx="{x}" cy="{y}" rx="7" ry="9" fill="#6B4226"/>'
                f'<circle cx="{x-3}" cy="{y-2}" r="2.6" fill="#FFD23F"/><circle cx="{x+3}" cy="{y-2}" r="2.6" fill="#FFD23F"/>'
                f'<circle cx="{x-3}" cy="{y-2}" r="1.1" fill="#222"/><circle cx="{x+3}" cy="{y-2}" r="1.1" fill="#222"/></g>')
    if signal == "snowflake":
        arms = "".join(f'<line x1="{x}" y1="{y}" x2="{x+8*__import__("math").cos(a):.1f}" y2="{y+8*__import__("math").sin(a):.1f}"/>'
                       for a in [i*1.047 for i in range(6)])
        return f'<g stroke="#FFFFFF" stroke-width="2">{arms}</g>'
    if signal == "moth_hole":
        return f'<circle cx="{x}" cy="{y}" r="6" fill="#3A3A3A" stroke="#999" stroke-dasharray="2 2"/>'
    if signal == "repair_patch":
        return (f'<g transform="rotate({rot:.1f} {x} {y})"><rect x="{x-9}" y="{y-8}" width="18" height="16" fill="#C2188B"/>'
                f'<rect x="{x-9}" y="{y-8}" width="18" height="16" fill="none" stroke="#FFF" stroke-dasharray="3 2"/></g>')
    if signal == "button":
        c = PALETTE[rng.randrange(len(PALETTE))]
        return (f'<g transform="rotate({rot*4:.1f} {x} {y})"><circle cx="{x}" cy="{y}" r="6" fill="{c}" stroke="#333"/>'
                f'<circle cx="{x-2}" cy="{y}" r="1" fill="#222"/><circle cx="{x+2}" cy="{y}" r="1" fill="#222"/></g>')
    if signal == "star":
        return f'<text x="{x}" y="{y+5}" font-size="14" text-anchor="middle" fill="#FFD23F">★</text>'
    if signal == "knot":
        return f'<circle cx="{x}" cy="{y}" r="3" fill="#222"/>'
    return ""

def render_sweater(events, username):
    """One unified sweater silhouette (body + sleeves in a single garment
    outline), rows clipped inside it. Jan at hem, Dec at collar."""
    by_day = defaultdict(list)
    for e in sorted(events, key=lambda e: (e["date"], e["id"])):
        by_day[e["date"]].append(e)
    days = sorted(by_day)
    W, H, cx = 1000, 1220, 500
    top, hem_y = 210, 900
    row_h = (hem_y - top) / max(len(days), 1)
    night = sum(1 for e in events if e.get("local_hour") is not None and e["local_hour"] < 6)
    day_n = sum(1 for e in events if e.get("local_hour") is not None and e["local_hour"] >= 6)
    total = max(night + day_n, 1)
    left_drop = int(46 * night / total)   # left cuff hangs lower: longer nights
    # single garment outline: crew neck -> shoulder -> sleeve -> cuff ->
    # inner sleeve -> armpit -> body side -> hem -> mirror
    outline = (
      f"M 408 {top} Q {cx} {top+52} 592 {top} "                    # neck scoop
      f"L 706 {top+44} "                                            # right shoulder
      f"L 884 {top+418} L 792 {top+482} "                           # right sleeve + cuff edge
      f"L 664 {top+238} "                                           # inner sleeve to armpit
      f"L 664 {hem_y} L 336 {hem_y} L 336 {top+238} "               # body + hem
      f"L 208 {top+482+left_drop} L 116 {top+418+left_drop} "       # left cuff + sleeve
      f"L 294 {top+44} Z")                                          # left shoulder
    winter = ["#8C2F39", "#1F4D3A", "#D9A404", "#274156", "#B5651D", "#5B2A86", "#C97B84", "#386641"]
    def row_color(day, repo, prev):
        idx = int(hashlib.sha256(f"{day}:{repo}".encode()).hexdigest()[:6], 16) % len(winter)
        if winter[idx] == prev: idx = (idx + 3) % len(winter)
        return winter[idx]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
      '<defs>'
      f'<clipPath id="garment"><path d="{outline}"/></clipPath>'
      '<pattern id="knit" width="16" height="12" patternUnits="userSpaceOnUse">'
      '<path d="M1 1 L8 10 L15 1" fill="none" stroke="#000" stroke-opacity="0.13" stroke-width="2.4"/></pattern>'
      '<radialGradient id="bg" cx="50%" cy="38%" r="75%">'
      '<stop offset="0%" stop-color="#1B2A4A"/><stop offset="100%" stop-color="#131E36"/></radialGradient>'
      '</defs>',
      f'<rect width="{W}" height="{H}" fill="url(#bg)"/>',
      f'<ellipse cx="{cx}" cy="{hem_y+40}" rx="360" ry="24" fill="#000" opacity="0.3"/>',
      f'<text x="{cx}" y="80" font-size="44" text-anchor="middle" fill="#F5EBD7" font-family="Georgia,serif" font-style="italic">'
      f'Nana knitted {html.escape(username)}\'s year</text>',
      f'<text x="{cx}" y="120" font-size="19" text-anchor="middle" fill="#8A6D3B" font-family="Georgia,serif">'
      f'one row per active day · Jan at the hem, Dec at the collar</text>',
      '<g clip-path="url(#garment)">']
    prev = None
    for i, day in enumerate(days):
        y = top + (len(days) - 1 - i) * row_h
        evs = by_day[day]
        human = [e for e in evs if e["signal"] != "robot_chore"]
        repo = Counter(e.get("repo", "") for e in evs).most_common(1)[0][0]
        color = row_color(day, repo, prev) if human else "#E8DCC3"
        prev = color
        parts.append(f'<rect x="100" y="{y:.1f}" width="800" height="{row_h+1:.1f}" fill="{color}"/>')
        rng = _rng(day)
        shown = [e for e in human if e["signal"] != "stitch"][:8]
        for j, e in enumerate(shown):
            sx = 376 + j * (248 // max(len(shown), 1))
            parts.append(_symbol(e["signal"], sx, y + row_h/2, rng))
    parts.append(f'<rect x="100" y="{top}" width="800" height="{hem_y-top}" fill="url(#knit)"/>')
    # ribbed hem, cuffs, collar inside the garment
    parts.append(f'<rect x="336" y="{hem_y-46}" width="328" height="46" fill="#8C2F39"/>')
    parts.append("".join(f'<line x1="{352+i*18}" y1="{hem_y-42}" x2="{352+i*18}" y2="{hem_y-4}" stroke="#000" stroke-opacity="0.22" stroke-width="4"/>' for i in range(17)))
    parts.append(f'<polygon points="884,{top+418} 792,{top+482} 762,{top+438} 854,{top+374}" fill="#F2A7C3"/>')
    parts.append(f'<polygon points="116,{top+418+left_drop} 208,{top+482+left_drop} 238,{top+438+left_drop} 146,{top+374+left_drop}" fill="#F2A7C3"/>')
    parts.append(f'<path d="M 408 {top} Q {cx} {top+52} 592 {top} L 592 {top+30} Q {cx} {top+80} 408 {top+30} Z" fill="#F2A7C3"/>')
    parts.append('</g>')
    parts.append(f'<path d="{outline}" fill="none" stroke="#F5EBD7" stroke-width="5" stroke-linejoin="round"/>')
    zig = " ".join(f"{424+i*19},{top+22 if i%2 else top+40}" for i in range(9))
    parts.append(f'<polyline points="{zig}" fill="none" stroke="#FFF6E8" stroke-width="4"/>')
    # big owl on the chest (the design's focal point)
    oy = top + 250
    parts.append(f'<path d="M {cx-58} {oy-70} L {cx-34} {oy-38} Q {cx} {oy-56} {cx+34} {oy-38} L {cx+58} {oy-70} '
                 f'Q {cx+66} {oy+40} {cx} {oy+86} Q {cx-66} {oy+40} {cx-58} {oy-70} Z" fill="#6B4226" stroke="#F5EBD7" stroke-width="4"/>')
    parts.append(f'<circle cx="{cx-26}" cy="{oy-6}" r="17" fill="#FFD23F"/><circle cx="{cx+26}" cy="{oy-6}" r="17" fill="#FFD23F"/>')
    parts.append(f'<circle cx="{cx-26}" cy="{oy-6}" r="7" fill="#222"/><circle cx="{cx+26}" cy="{oy-6}" r="7" fill="#222"/>')
    parts.append(f'<polygon points="{cx-9},{oy+16} {cx+9},{oy+16} {cx},{oy+32}" fill="#D95D26"/>')
    for bx, by, bc in [(118, 962, winter[0]), (178, 986, winter[2]), (866, 970, winter[1])]:
        arcs = "".join(f'<path d="M {bx-30} {by-14+i*12} Q {bx} {by-30+i*12} {bx+30} {by-14+i*12}" fill="none" stroke="#000" stroke-opacity="0.22" stroke-width="3"/>' for i in range(4))
        parts.append(f'<circle cx="{bx}" cy="{by}" r="34" fill="{bc}"/>{arcs}')
    parts.append(f'<line x1="822" y1="884" x2="920" y2="1014" stroke="#8A6D3B" stroke-width="6" stroke-linecap="round"/>')
    parts.append(f'<line x1="854" y1="872" x2="938" y2="996" stroke="#8A6D3B" stroke-width="6" stroke-linecap="round"/>')
    counts = Counter(e["signal"] for e in events)
    label1 = (f"owls {counts.get('owl',0)} · snowflakes {counts.get('snowflake',0)} · "
              f"moth holes {counts.get('moth_hole',0)} · patches {counts.get('repair_patch',0)}")
    label2 = (f"buttons {counts.get('button',0)} · stars {counts.get('star',0)} · "
              f"robot chores not knitted {counts.get('robot_chore',0)}")
    for i, label in enumerate((label1, label2)):
        parts.append(f'<text x="{cx}" y="{H-52+i*28}" font-size="20" text-anchor="middle" '
                     f'fill="#F5EBD7" font-family="Georgia,serif">{html.escape(label)}</text>')
        legend = [("owl: commit 00-05", 120), ("snowflake: bug fixed", 560),
              ("moth hole: abandoned PR", 120), ("patch: PR finally finished", 560),
              ("button: new repo", 120), ("star: PR merged", 560)]
    for i, (txt, lx) in enumerate(legend):
        parts.append(f'<text x="{lx}" y="{H-168+(i//2)*34}" font-size="19" fill="#F5EBD7" '
                     f'font-family="Georgia,serif">{html.escape(txt)}</text>')
    parts.append("</svg>")
    return "\n".join(parts), counts

def care_label(username, counts):
    return f"""NANA KNITS — CARE LABEL
Knitted for {username} from public GitHub activity only.
100% honest year. Do not bleach the owls.

  owl           a commit between midnight and 5 a.m. ({counts.get('owl',0)})
  snowflake     a bug actually fixed ({counts.get('snowflake',0)})
  moth hole     a pull request abandoned ({counts.get('moth_hole',0)})
  patch         Nana mended it when you finally finished ({counts.get('repair_patch',0)})
  button        a new repository ({counts.get('button',0)})
  star          a pull request merged without drama ({counts.get('star',0)})
  knot          an issue opened ({counts.get('knot',0)})
  robot chore   automated snapshot/data commits, not knitted ({counts.get('robot_chore',0)})
  pale row      a quiet day, or only robot chores — Nana does not knit robot chores

Left sleeve is longer because your nights were. Wash cold. Sleep more.
"""

def wake(username, fetched_events, data=None):
    """One wake: knit only what's new, say one specific thing, persist memory."""
    data = data or DATA
    fresh = append_events(fetched_events, data)
    history = load_ledger(data)
    svg, counts = render_sweater(history, username)
    os.makedirs(os.path.join(data, "exports"), exist_ok=True)
    with open(os.path.join(data, "sweater.svg"), "w") as f: f.write(svg)
    with open(os.path.join(data, "exports", "care-label.txt"), "w") as f: f.write(care_label(username, counts))
    state = {"username": username, "counters": dict(counts),
             "last_wake_new": len(fresh), "nana_said": nana_says(fresh, history)}
    with open(os.path.join(data, "nana.json"), "w") as f: json.dump(state, f, indent=2)
    return state

if __name__ == "__main__":
    # fetch layer plugs in here: on the Sprite via the GitHub connector gateway
    # (GITHUB_API_BASE), locally against api.github.com. Events arrive as JSON.
    username = sys.argv[1] if len(sys.argv) > 1 else "pikyoe"
    fetched = json.load(sys.stdin) if not sys.stdin.isatty() else []
    print(json.dumps(wake(username, fetched), indent=2))
