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

from dive_theme import ALARM, AMBER, FOAM, MIST, TWILIGHT, W, font_css, gauge, water
from dive_theme import svg as svg_doc
from dive_theme import t as text

USER = os.environ.get("OPS_USER", "computedocean")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "assets" / "ops-board.svg"
README_PATH = ROOT / "README.md"
SYNC_REPO = f"{USER}/fork-sync-agent"
SYNC_WORKFLOW = "sync-forks.yml"
SYNC_ISSUE_TITLE = "Fork sync: forks need attention"
SILT_TEXT = "#6F929B"  # small detail text; lighter than the gauge ticks so it stays readable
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
    could not sync them), or upstream gone. Archived forks are left out.

    fork-sync-agent re-checks every fork right after syncing it and lists the
    ones it could not bring up to date in its tracking issue. So a fork that
    is missing commits now, but was not flagged, simply has newer upstream
    commits than the last run saw. If there is no recent successful run to
    trust, every fork that is missing commits counts as behind.
    """
    q = """query($login:String!,$c:String){user(login:$login){repositories(first:50,after:$c,isFork:true,ownerAffiliations:OWNER,privacy:PUBLIC){
      pageInfo{hasNextPage endCursor} nodes{name isArchived defaultBranchRef{name} parent{nameWithOwner defaultBranchRef{name}}}}}}"""
    forks, cursor = [], None
    while True:
        page = graphql(q, login=USER, c=cursor)["user"]["repositories"]
        # Archived forks are retired on purpose; fork-sync-agent skips them too.
        forks += [f for f in page["nodes"] if not f.get("isArchived")]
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

OK_GREEN = "#5CE0A0"


def fmt_time(iso):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t.strftime("%b %d, %H:%M UTC").replace(" 0", " ")


def reading(y, name, value, detail, value_color=FOAM):
    """One instrument reading on the right: name, value, and a quieter detail line."""
    return "\n".join([
        f'<line x1="480" y1="{y - 26}" x2="850" y2="{y - 26}" stroke="#1B4560"/>',
        text(480, y, name, "strong", 15, MIST),
        text(850, y, value, "mono-medium", 14, value_color, "end"),
        text(480, y + 22, detail, "text", 13, SILT_TEXT),
    ])


def render(fleet, agent, demo, act, now):
    issues = []
    if fleet["unknown"]:
        issues.append("some forks could not be checked")
    if fleet["behind"]:
        issues.append(f"{fleet['behind']} forks need a manual sync")
    if agent and not agent["last_ok"]:
        issues.append("the last sync failed")
    status_color, status = (OK_GREEN, "All systems nominal") if not issues else (AMBER, "Attention: " + ", ".join(issues))

    H = 380
    total = max(fleet["total"], 1)
    tracking = fleet["in_sync"] + fleet["fresh"] + fleet["behind"]
    trouble = fleet["behind"] + fleet["orphaned"] + fleet["unknown"]

    # Fleet bar: identical, new upstream since the last sync, anything needing a look.
    bar_x, bar_y, bar_w = 58, 236, 372
    parts, cx = [f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="8" rx="2" fill="#123247"/>'], bar_x
    for count, color in [(fleet["in_sync"], "#7FD8D2"), (fleet["fresh"], "#2A8FA3"), (trouble, AMBER)]:
        seg = round(bar_w * count / total, 1)
        if seg > 0:
            parts.append(f'<rect x="{cx}" y="{bar_y}" width="{seg}" height="8" fill="{color}"/>')
            cx += seg
    legend, lx = [], bar_x
    for label, color in [(f"{fleet['in_sync']} identical", "#7FD8D2"), (f"{fleet['fresh']} new upstream", "#2A8FA3"),
                         (f"{fleet['behind']} behind", AMBER), (f"{fleet['orphaned']} gone", AMBER)]:
        legend.append(f'<rect x="{lx}" y="{bar_y + 24}" width="8" height="8" fill="{color}"/>')
        legend.append(text(lx + 13, bar_y + 32, label, "mono", 12, MIST))
        lx += 13 + len(label) * 7.3 + 16

    if agent:
        agent_value = ("last run OK" if agent["last_ok"] else "last run FAILED") + ", " + fmt_time(agent["last_at"])
        agent_detail = f"{agent['ok']}/{agent['total']} recent runs succeeded, {agent['streak']} clean in a row"
        agent_color = FOAM if agent["last_ok"] else ALARM
    else:
        agent_value, agent_detail, agent_color = "no completed runs found", "", AMBER
    newest = ", ".join(name for name, _ in demo["latest"]) or "none yet"
    if len(newest) > 58:
        newest = newest[:57].rstrip(", ") + "…"

    body = "\n".join([
        f'<rect width="{W}" height="{H}" fill="url(#bg)"/>',
        text(58, 58, "Ops board", "strong", 19, FOAM),
        text(160, 58, "live numbers from the GitHub API, rebuilt after every sync", "text", 14, MIST),
        f'<circle class="pulse" cx="63" cy="83" r="4.5" fill="{status_color}"/>',
        text(76, 88, status, "text", 14, status_color),
        text(54, 190, str(tracking), "display", 104, FOAM, extra='letter-spacing="-1"'),
        text(54 + len(str(tracking)) * 47 + 12, 190, f"of {fleet['total']}", "display", 44, MIST),
        text(58, 216, "forks tracking their upstream", "text", 15, MIST),
        "\n".join(parts), "\n".join(legend),
        reading(150, "fork-sync-agent", agent_value, agent_detail, agent_color),
        reading(224, "Tech-Demo-BOT", f"{demo['count']} demos shipped", "newest: " + newest),
        reading(298, "Last 30 days", f"{act['commits']} commits, {act['prs']} PRs",
                f"across {act['repos']} repositories, {act['issues']} issues"),
        text(58, H - 24, f"updated {now.strftime('%Y-%m-%d %H:%M')} UTC by GitHub Actions", "mono", 12, SILT_TEXT),
        gauge(H, "200 m", "twilight zone"),
    ])
    css = font_css("display", "text", "strong", "mono", "mono-medium") + """
.pulse { animation: pulse 2.4s ease-in-out infinite; }
@keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.3; } }
@media (prefers-reduced-motion: reduce) { .pulse { animation: none; } }"""
    svg = svg_doc(H, f"Live ops board. {status}. {tracking} of {fleet['total']} forks tracking upstream.",
                  css, body, water("bg", TWILIGHT, "#0A2A40"))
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
