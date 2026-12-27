#!/usr/bin/env python3
"""Fetch a GitHub year and turn it into Nana events. Stdlib only.

Transports (the GitHub token never enters the Sprite or this file):
  gateway  Inside a Sprite: calls the Sprites connector gateway
           (http://sprite.internal/v1/gateway/github/<connection_id>/...)
           with NO Authorization header — the gateway attaches the OAuth
           credential. Base URL from $GITHUB_GATEWAY_BASE_URL, or discovered
           via `sprite-env connectors find github`.
  local    On Yudi's VM: the custom.github connector helper (Secure Vault
           surrogate; token never printed or passed as an argument).
  public   Unauthenticated api.github.com (gift mode anywhere; lower limits).

Rate-limit manners: search calls are spaced, pagination dedupes by SHA
(search pages overlap), and any 403/429 stops the fetch immediately with
whatever was collected — never hammered, never retried in a loop.

Honest-signal notes:
  - Search API author dates carry their original offset (e.g. +07:00),
    so local time = astimezone(--tz-offset, default +7 WIB). Never add
    the offset to an already-offset timestamp.
  - Automated snapshot/data commits classify as robot_chore and are not
    knitted as stitches/owls, however nocturnal the robot is.
  - PR backfill: open + untouched >14d = moth hole; merged after a >14d
    lifespan = moth hole (at day 14) + repair patch (at merge), because
    that is what Nana would have knitted live; quick merges = star.
"""
import argparse, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nana import classify_commit, repo_button  # noqa: E402

SEARCH_SPACING_S = 7.0
USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


class RateLimited(Exception):
    pass


# ---------------- transports: get(path) -> parsed JSON ----------------
class GatewayTransport:
    name = "gateway"

    def __init__(self, base=None):
        self.base = (base or os.environ.get("GITHUB_GATEWAY_BASE_URL", "")).rstrip("/")
        if not self.base:
            self.base = self._discover()

    @staticmethod
    def _discover():
        try:
            out = subprocess.run(
                ["sprite-env", "connectors", "find", "github"],
                capture_output=True, text=True, timeout=30)
            text = out.stdout.strip()
            start = text.find("{")
            if start < 0:
                raise RuntimeError(
                    "sprite-env connectors find github returned no JSON: "
                    f"rc={out.returncode} stdout={text[:200]!r} "
                    f"stderr={out.stderr.strip()[:200]!r}")
            data = json.loads(text[start:])
            conn = data.get("connector") or {}
            if data.get("match") == "connected" and conn.get("gateway_base_url"):
                return conn["gateway_base_url"].rstrip("/")
            raise RuntimeError(f"connector not connected: match={data.get('match')}")
        except FileNotFoundError:
            raise RuntimeError(
                "no GITHUB_GATEWAY_BASE_URL and no sprite-env on PATH "
                "(not inside a Sprite?)")

    def get(self, path):
        req = urllib.request.Request(self.base + path, headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "nana-knits"})
        # Deliberately no Authorization header: the gateway adds it.
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise RateLimited(f"gateway HTTP {e.code} on {path}")
            raise


class LocalTransport:
    name = "local"
    HELPER_DIR = os.path.expanduser("~/workspace/custom-connectors/custom.github/bin")

    def __init__(self):
        sys.path.insert(0, self.HELPER_DIR)
        import github as gh  # custom.github helper; surrogate stays inside it
        self.gh = gh

    def get(self, path):
        try:
            return self.gh.get(path)
        except RuntimeError as e:
            if "HTTP 403" in str(e) or "HTTP 429" in str(e):
                raise RateLimited(str(e)[:200])
            raise

    def graphql(self, query):
        try:
            return self.gh._curl("https://api.github.com/graphql",
                                 method="POST", body={"query": query})[1]
        except RuntimeError as e:
            if "HTTP 403" in str(e) or "HTTP 429" in str(e):
                raise RateLimited(str(e)[:200])
            raise


class PublicTransport:
    name = "public"

    def get(self, path):
        req = urllib.request.Request("https://api.github.com" + path, headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "nana-knits"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise RateLimited(f"api.github.com HTTP {e.code} on {path}")
            raise


def pick_transport(name):
    if name == "gateway":
        return GatewayTransport()
    if name == "local":
        return LocalTransport()
    if name == "public":
        return PublicTransport()
    # auto: gateway inside a Sprite, else local helper if present, else public
    if os.environ.get("GITHUB_GATEWAY_BASE_URL"):
        return GatewayTransport()
    if os.path.exists(os.path.join(LocalTransport.HELPER_DIR, "github.py")):
        try:
            return LocalTransport()
        except Exception:
            pass
    return PublicTransport()


# ---------------- fetch + classify ----------------
def _search(transport, kind, query, spacing=SEARCH_SPACING_S):
    """All pages of a search, deduped by item id/sha. Stops on rate limit.
    Returns (items, total_count, incomplete_results, raw_count).
    raw_count counts duplicates (same SHA in mirror repos) — completeness
    is judged on raw_count, uniqueness on items."""
    items, seen, total, page, incomplete, raw = [], set(), None, 1, False, 0
    while page <= 10:  # search API caps at 1000 results
        q = urllib.parse.quote(query)
        data = transport.get(
            f"/search/{kind}?q={q}&per_page=100&page={page}"
            + ("&sort=author-date&order=desc" if kind == "commits" else ""))
        total = data.get("total_count", 0)
        incomplete = incomplete or bool(data.get("incomplete_results"))
        batch = data.get("items", [])
        raw += len(batch)
        if not batch:
            break
        for it in batch:
            key = it.get("sha") or it.get("id")
            if key not in seen:
                seen.add(key)
                items.append(it)
        if raw >= total or len(batch) < 100:
            break
        page += 1
        time.sleep(spacing)
    return items, total, incomplete, raw


def _search_commits_range(transport, username, start, end, spacing, log,
                          acc, seen):
    """Fetch one date range; if it holds >100 commits, split it in half
    (search pagination overlaps and silently drops results past page 1).
    Returns (total_count, complete). Partial results stay in acc.
    Completeness is raw fetched vs total: duplicate SHAs across mirror
    repos are one commit, not a shortfall."""
    from datetime import timedelta as _td
    q = urllib.parse.quote(
        f"author:{username} is:public author-date:{start}..{end}")
    probe = transport.get(f"/search/commits?q={q}&per_page=1")
    total = probe.get("total_count", 0)
    if total > 100 and start < end:
        mid = start + _td(days=(end - start).days // 2)
        log(f"  {start}..{end}: {total} commits, splitting")
        time.sleep(spacing)
        t1, c1 = _search_commits_range(transport, username, start, mid,
                                       spacing, log, acc, seen)
        time.sleep(spacing)
        t2, c2 = _search_commits_range(transport, username,
                                       mid + _td(days=1), end,
                                       spacing, log, acc, seen)
        return t1 + t2, c1 and c2
    if total == 0:
        log(f"  {start}..{end}: 0")
        return 0, True
    time.sleep(spacing)
    items, total, _inc, raw = _search(
        transport, "commits",
        f"author:{username} is:public author-date:{start}..{end}", spacing)
    fresh = [c for c in items if c["sha"] not in seen]
    seen.update(c["sha"] for c in fresh)
    acc.extend(fresh)
    log(f"  {start}..{end}: {len(fresh)} unique of {total} ({raw} raw)")
    return total or 0, raw >= (total or 0)

def _search_commits_by_month(transport, username, year, spacing, log):
    """Month by month, splitting busy months. On rate limit, returns the
    partial haul with complete=False instead of discarding it."""
    import calendar as _cal
    from datetime import date as _date
    commits, seen, total, complete = [], set(), 0, True
    for month in range(1, 13):
        last = _cal.monthrange(year, month)[1]
        try:
            mtotal, mcomplete = _search_commits_range(
                transport, username, _date(year, month, 1),
                _date(year, month, last), spacing, log, commits, seen)
        except RateLimited as e:
            log(f"  rate limited in {year}-{month:02d}: {e}")
            return commits, total, False
        total += mtotal
        complete = complete and mcomplete
        if month < 12:
            time.sleep(spacing)
    return commits, total, complete

def fetch_year(transport, username, year=None, tz_offset=7, today=None,
               spacing=SEARCH_SPACING_S, log=lambda m: print(m, file=sys.stderr)):
    if not USERNAME_RE.match(username):
        raise ValueError(f"invalid GitHub username: {username!r}")
    today = today or datetime.now(timezone.utc).date()
    year = year or today.year
    events, report = [], {"username": username, "year": year,
                          "transport": transport.name, "complete": True}

    # commits (the whole year; search caps at 1000, we report if truncated)
    commits, total, commits_complete = _search_commits_by_month(
        transport, username, year, spacing, log)
    if not commits_complete:
        report.update(complete=False,
                      stopped="commits: rate limited or pagination shortfall; "
                              "partial haul knitted, next wake dedupes")
    report["commits_total"] = total
    report["commits_fetched_unique"] = len(commits)
    for c in commits:
        author = c["commit"]["author"]
        dt = datetime.fromisoformat(author["date"].replace("Z", "+00:00"))
        local = dt.astimezone(timezone(timedelta(hours=tz_offset)))
        events.append(classify_commit(
            c["sha"], c["repository"]["full_name"],
            c["commit"]["message"].splitlines()[0] if c["commit"]["message"] else "",
            local.hour, local.date().isoformat()))
    log(f"commits: {len(commits)} unique of {total} total")

    # repos created this year (public list; forks are not new buttons)
    try:
        time.sleep(spacing)
        repos = transport.get(
            f"/users/{username}/repos?per_page=100&type=owner&sort=created")
        buttons = [r for r in repos
                   if r["created_at"].startswith(str(year)) and not r.get("fork")]
        report["repos_public_listed"] = len(repos)
        report["buttons"] = len(buttons)
        for r in buttons:
            events.append(repo_button(r["full_name"], r["created_at"][:10]))
        log(f"repos: {len(repos)} public listed, {len(buttons)} buttons")
    except RateLimited as e:
        report.update(complete=False, stopped=f"repos: {e}")

    # pull requests: moth holes, repair patches, stars
    try:
        time.sleep(spacing)
        prs, pr_total, _, _ = _search(
            transport, "issues",
            f"author:{username} is:public type:pr created:{year}-01-01..{year}-12-31",
            spacing)
        report["prs_total"] = pr_total
        report["prs_fetched"] = len(prs)
        for pr in prs:
            events.extend(classify_pr_backfill(pr, today))
        log(f"prs: {len(prs)} of {pr_total}")
    except RateLimited as e:
        report.update(complete=False, stopped=f"prs: {e}")

    # issues opened: knots
    try:
        time.sleep(spacing)
        issues, iss_total, _, _ = _search(
            transport, "issues",
            f"author:{username} is:public type:issue created:{year}-01-01..{year}-12-31",
            spacing)
        report["issues_total"] = iss_total
        for iss in issues:
            repo = iss["repository_url"].split("/repos/")[-1]
            events.append({"id": f"issue:{repo}#{iss['number']}", "type": "issue",
                           "date": iss["created_at"][:10], "repo": repo,
                           "signal": "knot"})
        log(f"issues: {len(issues)} of {iss_total}")
    except RateLimited as e:
        report.update(complete=False, stopped=f"issues: {e}")

    # dedupe events by id, keep first
    uniq = {}
    for e in events:
        uniq.setdefault(e["id"], e)
    return list(uniq.values()), report


def classify_pr_backfill(pr, today):
    """One PR -> 0, 1 or 2 events (moth hole, then repair patch if mended)."""
    repo = pr["repository_url"].split("/repos/")[-1]
    number = pr["number"]
    created = datetime.fromisoformat(
        pr["created_at"].replace("Z", "+00:00")).date()
    updated = datetime.fromisoformat(
        pr["updated_at"].replace("Z", "+00:00")).date()
    merged_at = (pr.get("pull_request") or {}).get("merged_at")
    merged = (datetime.fromisoformat(merged_at.replace("Z", "+00:00")).date()
              if merged_at else None)
    moth_day = created + timedelta(days=14)
    out = []
    if pr["state"] == "open":
        if (today - updated).days > 14:
            out.append({"id": f"pr:{repo}#{number}", "type": "pr",
                        "date": moth_day.isoformat(), "repo": repo,
                        "signal": "moth_hole"})
    elif merged:
        if (merged - created).days > 14:
            out.append({"id": f"pr:{repo}#{number}", "type": "pr",
                        "date": moth_day.isoformat(), "repo": repo,
                        "signal": "moth_hole"})
            out.append({"id": f"pr:{repo}#{number}:repair", "type": "pr",
                        "date": merged.isoformat(), "repo": repo,
                        "signal": "repair_patch"})
        else:
            out.append({"id": f"pr:{repo}#{number}:merged", "type": "pr",
                        "date": merged.isoformat(), "repo": repo,
                        "signal": "star"})
    # closed unmerged: Nana says nothing. Some holes are just closed doors.
    return out


def contributions_crosscheck(transport, username, year=2026):
    """GraphQL contributionsCollection totals, if the transport can POST.
    Cross-check only — the sweater is knitted from search data above."""
    if not hasattr(transport, "graphql"):
        return None
    query = """{ user(login: "%s") { contributionsCollection(
      from: "%d-01-01T00:00:00Z", to: "%d-12-31T23:59:59Z") {
      totalCommitContributions totalPullRequestContributions
      totalIssueContributions totalRepositoryContributions
      contributionCalendar { totalContributions } } } }""" % (
        username, year, year)
    data = transport.graphql(query)
    try:
        return data["data"]["user"]["contributionsCollection"]
    except (KeyError, TypeError):
        return {"error": str(data)[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("username", nargs="?", default="pikyoe")
    ap.add_argument("--year", type=int, default=datetime.now(timezone.utc).year)
    ap.add_argument("--tz-offset", type=float, default=7,
                    help="local hour = UTC + offset (default +7 WIB)")
    ap.add_argument("--transport", default="auto",
                    choices=["auto", "gateway", "local", "public"])
    ap.add_argument("--out", help="write events JSON here (default stdout)")
    ap.add_argument("--report", help="write fetch report JSON here")
    ap.add_argument("--spacing", type=float, default=SEARCH_SPACING_S)
    args = ap.parse_args(argv)

    transport = pick_transport(args.transport)
    events, report = fetch_year(transport, args.username, args.year,
                                args.tz_offset, spacing=args.spacing)
    try:
        report["contributions_collection"] = contributions_crosscheck(
            transport, args.username, args.year)
    except RateLimited as e:
        report["contributions_collection"] = f"rate limited: {e}"
    payload = json.dumps(events, indent=1, sort_keys=True)
    if args.out:
        with open(args.out, "w") as f:
            f.write(payload)
    else:
        print(payload)
    if args.report:
        with open(args.report, "w") as f:
            json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2), file=sys.stderr)
    return 0 if report["complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
