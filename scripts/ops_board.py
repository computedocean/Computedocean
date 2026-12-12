"""Build the live ops board for the computedocean profile README.

Collects live numbers from the GitHub API and writes:
  - assets/ops-board.svg: a status panel embedded in the README
  - README.md: the text summary between the OPS-BOARD markers (readable
    without images, and by screen readers)

Standard library only. Configuration comes from environment variables:
  GITHUB_TOKEN  token used for API calls (required; Actions provides one)
  OPS_USER      account to report on (default: computedocean)
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape

USER = os.environ.get("OPS_USER", "computedocean")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "assets" / "ops-board.svg"
README_PATH = ROOT / "README.md"
SYNC_REPO = f"{USER}/fork-sync-agent"
SYNC_WORKFLOW = "sync-forks.yml"
SYNC_ISSUE_TITLE = "Fork sync: forks need attention"
SYNC_MAX_AGE_HOURS = 36  # older than this and the last run no longer vouches for the fleet
DEMO_REPO = f"{USER}/Tech-Demo-BOT"
START, END = "<!-- OPS-BOARD:START -->", "<!-- OPS-BOARD:END -->"


def api(path, body=None, retries=3):
    """GET (or POST when body is given) a GitHub API path; returns parsed JSON or None on 404."""
    url = path if path.startswith("http") else f"https://api.github.com{path}"
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "ops-board",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code < 500 and e.code != 403:
                raise
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GitHub API kept failing for {path}")


def graphql(query, **variables):
    out = api("/graphql", {"query": query, "variables": variables})
    if not out or "errors" in out:
        raise RuntimeError(f"GraphQL error: {out and out.get('errors')}")
    return out["data"]


# ---------------------------------------------------------------- collectors

def fork_fleet(agent=None):
    """Sort forks into: identical to upstream, new upstream commits since the
    last sync (expected, the next run picks them up), behind (fork-sync-agent
    could not sync them), or upstream gone.

    fork-sync-agent re-checks every fork right after syncing it and lists the
    ones it could not bring up to date in its tracking issue. So a fork that
    is missing commits now, but was not flagged, simply has newer upstream
    commits than the last run saw. If there is no recent successful run to
    trust, every fork that is missing commits counts as behind.
    """
    q = """query($login:String!,$c:String){user(login:$login){repositories(first:50,after:$c,isFork:true,ownerAffiliations:OWNER,privacy:PUBLIC){
      pageInfo{hasNextPage endCursor} nodes{name defaultBranchRef{name} parent{nameWithOwner defaultBranchRef{name}}}}}}"""
    forks, cursor = [], None
    while True:
        page = graphql(q, login=USER, c=cursor)["user"]["repositories"]
        forks += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    trusted = bool(agent and agent["last_ok"] and agent["fresh"])
    flagged = flagged_forks() if trusted else set()

    def state(fork):
        parent = fork.get("parent")
        if not parent or not parent.get("defaultBranchRef") or not fork.get("defaultBranchRef"):
            return "orphaned"
        branch = fork["defaultBranchRef"]["name"]
        # fork-sync-agent syncs a fork's branch from the upstream branch with the
        # same name, so compare against that one. Fall back to upstream's default
        # branch when upstream has no branch by that name.
        cmp = None
        for upstream_branch in dict.fromkeys([branch, parent["defaultBranchRef"]["name"]]):
            cmp = api(f"/repos/{parent['nameWithOwner']}/compare/{upstream_branch}...{USER}:{branch}")
            if cmp is not None:
                break
        if cmp is None:
            return "unknown"
        if cmp.get("behind_by", 0) == 0:
            return "in_sync"
        return "behind" if not trusted or fork["name"].lower() in flagged else "fresh"

    with ThreadPoolExecutor(max_workers=8) as pool:
        states = list(pool.map(state, forks))
    counts = {k: states.count(k) for k in ("in_sync", "fresh", "behind", "orphaned", "unknown")}
    counts["total"] = len(forks)
    return counts


def flagged_forks():
    """Names of forks listed in fork-sync-agent's open tracking issue."""
    issues = api(f"/repos/{SYNC_REPO}/issues?state=open&per_page=100") or []
    names = set()
    for issue in issues:
        if issue.get("title") == SYNC_ISSUE_TITLE and not issue.get("pull_request"):
            names |= {m.lower() for m in re.findall(r"\[[^\]/]+/([^\]]+)\]\(", issue.get("body") or "")}
    return names


def sync_agent():
    """Recent scheduled runs of fork-sync-agent: last run, success rate, streak."""
    data = api(f"/repos/{SYNC_REPO}/actions/workflows/{SYNC_WORKFLOW}/runs?per_page=30&status=completed")
    runs = (data or {}).get("workflow_runs", [])
    if not runs:
        return None
    streak = 0
    for r in runs:
        if r["conclusion"] != "success":
            break
        streak += 1
    age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(runs[0]["updated_at"].replace("Z", "+00:00"))
    return {
        "fresh": age < dt.timedelta(hours=SYNC_MAX_AGE_HOURS),
        "last_at": runs[0]["updated_at"],
        "last_ok": runs[0]["conclusion"] == "success",
        "ok": sum(r["conclusion"] == "success" for r in runs),
        "total": len(runs),
        "streak": streak,
    }


def demos():
    """Tech-Demo-BOT apps, newest first by their latest commit."""
    listing = api(f"/repos/{DEMO_REPO}/contents/apps") or []
    names = [x["name"] for x in listing if x.get("type") == "dir"]

    def latest(name):
        commits = api(f"/repos/{DEMO_REPO}/commits?path=apps/{name}&per_page=1") or []
        return (commits[0]["commit"]["committer"]["date"] if commits else "", name)

    with ThreadPoolExecutor(max_workers=8) as pool:
        dated = sorted(pool.map(latest, names), reverse=True)
    return {"count": len(names), "latest": [(n, d[:10]) for d, n in dated[:3]]}


def activity():
    """Contributions in the last 30 days."""
    now = dt.datetime.now(dt.timezone.utc)
    q = """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){contributionsCollection(from:$from,to:$to){
      totalCommitContributions totalPullRequestContributions totalIssueContributions totalRepositoriesWithContributedCommits}}}"""
    c = graphql(q, login=USER, **{"from": (now - dt.timedelta(days=30)).isoformat(), "to": now.isoformat()})
    c = c["user"]["contributionsCollection"]
    return {"commits": c["totalCommitContributions"], "prs": c["totalPullRequestContributions"],
            "issues": c["totalIssueContributions"], "repos": c["totalRepositoriesWithContributedCommits"]}


# ---------------------------------------------------------------- rendering

CYAN, GREEN, AMBER, RED, DIM, TEXT = "#00F7FF", "#2EA043", "#D29922", "#F85149", "#8B949E", "#E6EDF3"
MONO = "'JetBrains Mono','Cascadia Code',Consolas,'SFMono-Regular',Menlo,monospace"


def fmt_time(iso):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t.strftime("%b %d %H:%M UTC").replace(" 0", " ")


def tile(x, y, w, h, title, status_color, lines):
    """One panel tile. lines: list of (text, color, size, weight)."""
    out = [f'<g transform="translate({x},{y})">',
           f'<rect width="{w}" height="{h}" rx="10" fill="#0D1B26" stroke="#1F3A4A"/>',
           f'<circle cx="18" cy="20" r="4" fill="{status_color}"/>',
           f'<text x="30" y="24" fill="{DIM}" font-size="11" letter-spacing="2">{escape(title)}</text>']
    ty = 52
    for text, color, size, weight in lines:
        out.append(f'<text x="16" y="{ty}" fill="{color}" font-size="{size}" font-weight="{weight}">{escape(text)}</text>')
        ty += size + 9
    out.append("</g>")
    return "\n".join(out)


def bar(x, y, w, parts):
    """Stacked horizontal bar. parts: list of (fraction, color)."""
    out, cx = [f'<rect x="{x}" y="{y}" width="{w}" height="6" rx="3" fill="#1F3A4A"/>'], x
    for frac, color in parts:
        seg = round(w * frac, 1)
        if seg > 0:
            out.append(f'<rect x="{cx}" y="{y}" width="{seg}" height="6" rx="3" fill="{color}"/>')
            cx += seg
    return "\n".join(out)


def render(fleet, agent, demo, act, now):
    issues = []
    if fleet["unknown"]:
        issues.append("some forks could not be checked")
    if fleet["behind"]:
        issues.append(f"{fleet['behind']} forks need a manual sync")
    if agent and not agent["last_ok"]:
        issues.append("last sync failed")
    overall_color, overall = (GREEN, "ALL SYSTEMS NOMINAL") if not issues else (AMBER, "ATTENTION: " + ", ".join(issues).upper())

    W, H = 820, 360
    total = max(fleet["total"], 1)
    fleet_color = GREEN if fleet["unknown"] == 0 and fleet["behind"] == 0 else AMBER
    tracking = fleet["in_sync"] + fleet["fresh"] + fleet["behind"]
    t1 = tile(20, 64, 380, 134, "FORK FLEET", fleet_color, [
        (f"{tracking}/{fleet['total']} tracking upstream", TEXT, 20, 700),
        (f"{fleet['in_sync']} identical · {fleet['fresh']} new upstream · {fleet['behind']} behind", DIM, 12, 400),
    ]) + bar(36, 168, 348, [(fleet["in_sync"] / total, CYAN), (fleet["fresh"] / total, "#0E7490"),
                            ((fleet["behind"] + fleet["orphaned"] + fleet["unknown"]) / total, AMBER)])

    if agent:
        agent_color = GREEN if agent["last_ok"] else RED
        t2 = tile(420, 64, 380, 134, "FORK-SYNC-AGENT", agent_color, [
            (f"{'✔ last run OK' if agent['last_ok'] else '✖ last run FAILED'} · {fmt_time(agent['last_at'])}", TEXT, 16, 700),
            (f"{agent['ok']}/{agent['total']} recent runs succeeded", DIM, 12, 400),
            (f"streak: {agent['streak']} clean runs in a row", CYAN, 12, 400),
        ])
    else:
        t2 = tile(420, 64, 380, 134, "FORK-SYNC-AGENT", AMBER, [("no completed runs found", DIM, 14, 400)])

    demo_lines = [(f"{demo['count']} demos shipped", TEXT, 20, 700)]
    demo_lines += [(f"▸ {name}  {date}", DIM, 12, 400) for name, date in demo["latest"]]
    t3 = tile(20, 210, 380, 134, "TECH-DEMO-BOT · NEWEST BUILDS", GREEN, demo_lines)

    t4 = tile(420, 210, 380, 134, "ACTIVITY · LAST 30 DAYS", GREEN, [
        (f"{act['commits']} commits · {act['prs']} PRs", TEXT, 20, 700),
        (f"across {act['repos']} repositories · {act['issues']} issues", DIM, 12, 400),
        (f"updated {now.strftime('%Y-%m-%d %H:%M')} UTC by GitHub Actions", CYAN, 12, 400),
    ])

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Live ops board: {escape(overall.lower())}" font-family="{MONO}">
  <style>
    .pulse {{ animation: pulse 2.4s ease-in-out infinite; }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.25; }} }}
    @media (prefers-reduced-motion: reduce) {{ .pulse {{ animation: none; }} }}
  </style>
  <rect width="{W}" height="{H}" rx="14" fill="#0D1117" stroke="#1F3A4A"/>
  <text x="20" y="38" fill="{CYAN}" font-size="15" font-weight="700" letter-spacing="3">OPS BOARD</text>
  <text x="140" y="38" fill="{DIM}" font-size="12">// live from the GitHub API, refreshed daily</text>
  <circle class="pulse" cx="{W - 24 - len(overall) * 8.3 - 12}" cy="33" r="5" fill="{overall_color}"/>
  <text x="{W - 24}" y="38" fill="{overall_color}" font-size="12" font-weight="700" text-anchor="end" letter-spacing="1">{escape(overall)}</text>
  {t1}
  {t2}
  {t3}
  {t4}
</svg>
"""
    summary = (f"_Fork fleet: {tracking}/{fleet['total']} tracking upstream "
               f"({fleet['in_sync']} identical, {fleet['fresh']} with new upstream commits since the last sync, "
               f"{fleet['behind']} behind) · "
               f"fork-sync-agent: {agent['ok'] if agent else 0}/{agent['total'] if agent else 0} recent runs OK · "
               f"Tech-Demo-BOT: {demo['count']} demos · last 30 days: {act['commits']} commits, {act['prs']} PRs · "
               f"updated {now.strftime('%Y-%m-%d')}._")
    return svg, summary


def update_readme(summary):
    text = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        sys.exit(f"README is missing the {START} ... {END} markers")
    README_PATH.write_text(pattern.sub(f"{START}\n{summary}\n{END}", text), encoding="utf-8", newline="\n")


def main():
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is not set.")
    now = dt.datetime.now(dt.timezone.utc)
    agent = sync_agent()
    fleet, demo, act = fork_fleet(agent), demos(), activity()
    svg, summary = render(fleet, agent, demo, act, now)
    SVG_PATH.write_text(svg, encoding="utf-8", newline="\n")
    update_readme(summary)
    print(summary)


if __name__ == "__main__":
    main()
