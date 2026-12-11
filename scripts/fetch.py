"""Fetch one year of your engineering activity into raw/, one JSON file per source.

Reads config.json in the working folder (see config.example.json). Every source
is optional: a source without a config section is skipped, and its slides are
left out of the page.

  github  the gh CLI, logged in (gh auth status)
  gitlab  the glab CLI, logged in (glab auth status)
  jira    jira.site in config, plus either JIRA_API_TOKEN (and jira.email) or the acli CLI logged in to that site
  claude  Claude Code's own files under ~/.claude (or $CLAUDE_CONFIG_DIR); nothing leaves the machine

Usage: python3 fetch.py [--dir FOLDER] [--only github,gitlab,jira,claude]
Nothing here writes to any service: every call is a read.
"""
import argparse, base64, calendar, glob, json, os, shutil, subprocess, sys, urllib.error, urllib.parse, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def run_json(cmd):
    """Run a CLI that prints JSON. glab --paginate prints one array per page back to back, so pages are joined."""
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.PIPE)
    except FileNotFoundError:
        sys.exit(f"'{cmd[0]}' is not installed. Install it, log in, and run fetch again (or remove that source from config.json).")
    except subprocess.CalledProcessError as e:
        sys.exit(f"This command failed:\n  {' '.join(cmd)}\n{e.stderr.strip()}\nCheck that you're logged in ({cmd[0]} auth status) and the config values are right.")
    dec, i, pages = json.JSONDecoder(), 0, []
    while i < len(out):
        if out[i].isspace():
            i += 1
            continue
        page, i = dec.raw_decode(out, i)
        pages.append(page)
    if len(pages) == 1:
        return pages[0]
    return [x for p in pages for x in p]


def month_ranges(year):
    """GitHub search returns at most 1,000 results per query, so queries go one month at a time."""
    return [f"{year}-{m:02d}-01..{year}-{m:02d}-{calendar.monthrange(year, m)[1]}" for m in range(1, 13)]


# ---------- GitHub ----------
PR_FIELDS = ("number title state createdAt mergedAt closedAt url additions deletions changedFiles "
             "repository{nameWithOwner} commits{totalCount} author{login}")


def gh_search(query, fields):
    gql = ("query($q:String!,$after:String){ search(query:$q, type:ISSUE, first:50, after:$after){ "
           "pageInfo{hasNextPage endCursor} nodes{ ... on PullRequest { %s } } } }" % fields)
    out, after = [], None
    while True:
        cmd = ["gh", "api", "graphql", "-f", "query=" + gql, "-f", "q=" + query] + (["-f", "after=" + after] if after else [])
        page = run_json(cmd)["data"]["search"]
        out += [n for n in page["nodes"] if n]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def fetch_github(cfg, year):
    gh = cfg["github"]
    login = gh.get("login") or run_json(["gh", "api", "user"])["login"]
    review_fields = PR_FIELDS + f' reviews(author:"{login}", first:50){{ nodes{{ state submittedAt comments{{totalCount}} }} }}'
    prs, reviewed = {}, {}
    for org in gh.get("orgs") or [None]:
        scope = f"org:{org} " if org else ""
        for rng in month_ranges(year):
            for p in gh_search(f"{scope}is:pr author:{login} created:{rng}", PR_FIELDS):
                prs[p["url"]] = p
            for p in gh_search(f"{scope}is:pr reviewed-by:{login} -author:{login} created:{rng}", review_fields):
                reviewed[p["url"]] = p
            # PRs you only left comments on (no formal review) show up under commenter:.
            for p in gh_search(f"{scope}is:pr commenter:{login} -author:{login} -reviewed-by:{login} created:{rng}", PR_FIELDS):
                reviewed.setdefault(p["url"], p)
        print(f"  github {org or '(all repos)'}: {len(prs)} authored, {len(reviewed)} reviewed so far")
    logins = sorted({p["author"]["login"] for p in reviewed.values() if p.get("author")})
    names = {}
    for u in logins:
        try:
            names[u] = run_json(["gh", "api", f"users/{u}"]).get("name") or ""
        except SystemExit:
            names[u] = ""  # deleted or bot accounts have no profile
    return dict(login=login, prs=list(prs.values()), reviewed=list(reviewed.values()), names=names)


# ---------- GitLab ----------
MR_FIELDS = ("iid title state createdAt mergedAt closedAt webUrl draft sourceBranch project{fullPath} "
             "diffStatsSummary{additions deletions fileCount} commitCount")


def fetch_gitlab(cfg, year):
    host = cfg["gitlab"].get("host") or "gitlab.com"
    glab = lambda path, paginate=False: run_json(["glab", "api", "--hostname", host] + (["--paginate"] if paginate else []) + [path])
    graphql = lambda q, **v: run_json(["glab", "api", "--hostname", host, "graphql", "-f", "query=" + q]
                                      + [a for k, x in v.items() if x for a in ("-f", f"{k}={x}")])
    me = glab("user")
    start, end = f"{year}-01-01T00:00:00Z", f"{year + 1}-01-01T00:00:00Z"

    rest_authored = glab(f"merge_requests?scope=created_by_me&state=all&per_page=100&created_after={start}&created_before={end}", True)
    q = ('query($after:String){ currentUser{ authoredMergeRequests(createdAfter:"%s", createdBefore:"%s", first:40, after:$after){ '
         'pageInfo{hasNextPage endCursor} nodes{ %s } } } }' % (start, end, MR_FIELDS))
    mrs, after = [], None
    while True:
        d = graphql(q, after=after)
        if "errors" in d:
            sys.exit(f"GitLab GraphQL error: {d['errors']}")
        page = d["data"]["currentUser"]["authoredMergeRequests"]
        mrs += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    # authoredMergeRequests skips MRs in archived projects; REST doesn't, so fetch those one by one.
    have = {m["webUrl"] for m in mrs}
    for m in rest_authored:
        if m["web_url"] not in have:
            path = m["references"]["full"].split("!")[0]
            got = graphql('query{ project(fullPath:"%s"){ mergeRequest(iid:"%s"){ %s } } }' % (path, m["iid"], MR_FIELDS))
            if got["data"]["project"]:
                mrs.append(got["data"]["project"]["mergeRequest"])
    print(f"  gitlab: {len(mrs)} authored MRs")

    events = glab(f"users/{me['id']}/events?after={year - 1}-12-31&before={year + 1}-01-01&per_page=100", True)
    print(f"  gitlab: {len(events)} activity events")

    mine = {(m["project_id"], m["iid"]) for m in rest_authored}
    touched = set()
    for e in events:
        if e["action_name"] == "approved" and e.get("target_type") == "MergeRequest":
            touched.add((e["project_id"], e["target_iid"]))
        elif e["action_name"] == "commented on" and (e.get("note") or {}).get("noteable_type") == "MergeRequest":
            touched.add((e["project_id"], e["note"]["noteable_iid"]))
    touched -= mine

    def get_mr(key):
        try:
            return glab(f"projects/{key[0]}/merge_requests/{key[1]}")
        except SystemExit:
            return None  # deleted, or a project you've since lost access to
    with ThreadPoolExecutor(8) as pool:
        others = [m for m in pool.map(get_mr, sorted(touched)) if m]
    print(f"  gitlab: {len(others)} teammates' MRs you approved or commented on")

    projects = {m["project_id"]: m["references"]["full"].split("!")[0] for m in rest_authored + others}
    def get_project(pid):
        try:
            return pid, glab(f"projects/{pid}")["path_with_namespace"]
        except SystemExit:
            return pid, None
    with ThreadPoolExecutor(8) as pool:
        missing = {e["project_id"] for e in events if e.get("project_id")} - set(projects)
        projects.update(dict(pool.map(get_project, missing)))
    return dict(username=me["username"], name=me.get("name"), mrs=mrs, rest_authored=rest_authored,
                events=events, others=others, projects={str(k): v for k, v in projects.items()})


# ---------- Jira ----------
JIRA_FIELDS = "summary,status,issuetype,project,created,resolutiondate,assignee,reporter,parent"


def jira_queries(j, year):
    extra = f" AND ({j['jql_extra']})" if j.get("jql_extra") else ""
    window = lambda field: f'{field} >= "{year}-01-01" AND {field} < "{year + 1}-01-01"'
    return (f"assignee = currentUser() AND {window('resolutiondate')}{extra}",
            f"reporter = currentUser() AND {window('created')}{extra}")


def fetch_jira_acli(j, year):
    """No token: use the Atlassian CLI's own login. Its search only returns a few fields, so each ticket is re-read with view."""
    def search(jql):
        keys = [i["key"] for i in run_json(["acli", "jira", "workitem", "search", "--jql", jql, "--paginate", "--json"]) or []]
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(lambda k: run_json(["acli", "jira", "workitem", "view", k, "--fields", JIRA_FIELDS, "--json"]), keys))
    done_q, reported_q = jira_queries(j, year)
    done, reported = search(done_q), search(reported_q)
    print(f"  jira (acli): {len(done)} resolved and assigned to you, {len(reported)} you reported")
    return dict(done=done, reported=reported)


def fetch_jira(cfg, year):
    j = cfg["jira"]
    token = os.environ.get("JIRA_API_TOKEN")
    if not token:
        status = subprocess.run(["acli", "jira", "auth", "status"], capture_output=True, text=True) if shutil.which("acli") else None
        site = j["site"].removeprefix("https://").rstrip("/")
        if status and status.returncode == 0 and site in status.stdout:
            return fetch_jira_acli(j, year)
        sys.exit(f"Log in to {site} with the Atlassian CLI (acli jira auth login --web), or set JIRA_API_TOKEN "
                 "(create one at https://id.atlassian.com/manage-profile/security/api-tokens), "
                 "or remove the jira section from config.json.")
    auth = "Basic " + base64.b64encode(f"{j['email']}:{token}".encode()).decode()
    site = j["site"].removeprefix("https://").rstrip("/")

    def get(path, **params):
        url = f"https://{site}/rest/api/3/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={"Authorization": auth, "Accept": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req))
        except urllib.error.HTTPError as e:
            sys.exit(f"Jira said {e.code} for {path}: {e.read()[:300]!r}\nCheck jira.site, jira.email and JIRA_API_TOKEN.")

    def search(jql):
        out, token_ = [], None
        while True:
            params = dict(jql=jql, fields=JIRA_FIELDS, maxResults=100) | ({"nextPageToken": token_} if token_ else {})
            d = get("search/jql", **params)
            out += d["issues"]
            token_ = d.get("nextPageToken")
            if not token_ or d.get("isLast"):
                return out
    done_q, reported_q = jira_queries(j, year)
    done, reported = search(done_q), search(reported_q)
    print(f"  jira: {len(done)} resolved and assigned to you, {len(reported)} you reported")
    return dict(me=get("myself"), done=done, reported=reported)


# ---------- Claude Code ----------
def fetch_claude(cfg, year, tz):
    """Counts only. Prompt text never leaves this function."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    history = home / "history.jsonl"
    if not history.exists() and not (home / "projects").exists():
        print(f"  claude: no {history} or session logs, skipping")
        return None
    local_day = lambda ms: datetime.fromtimestamp(ms / 1000, tz)
    prompts, slash, days, hours, projects = 0, 0, Counter(), Counter(), Counter()
    hist, logged, seen_prompts = Counter(), Counter(), set()  # keyed (day, hour, folder)
    for line in (open(history, errors="replace") if history.exists() else []):
        try:
            h = json.loads(line)
        except ValueError:
            continue
        text, ts = (h.get("display") or "").strip(), h.get("timestamp")
        if not text or not ts or local_day(ts).year != year:
            continue
        if text.startswith("/"):
            slash += 1
            continue
        t = local_day(ts)
        hist[(t.date().isoformat(), t.hour, Path(h.get("project") or "unknown").name)] += 1

    # The desktop app's Code tab doesn't write history.jsonl, so prompts are also read from the session logs.
    def log_prompt(line):
        try:
            d = json.loads(line)
        except ValueError:
            return
        if d.get("type") != "user" or d.get("isSidechain") or d.get("isMeta") or not d.get("timestamp") or d.get("uuid") in seen_prompts:
            return
        c = (d.get("message") or {}).get("content")
        if isinstance(c, list):
            if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                return
            c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
        c = c.strip() if isinstance(c, str) else ""
        if not c or c[0] in "/<":  # slash commands and harness wrappers
            return
        seen_prompts.add(d.get("uuid"))
        t = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).astimezone(tz)
        if t.year == year:
            logged[(t.date().isoformat(), t.hour, Path(d.get("cwd") or "unknown").name)] += 1

    # Tokens: every API response Claude Code logged in session transcripts still on disk.
    # Streamed responses repeat the same usage on several lines, so each message id counts once.
    kinds = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    tokens, models, seen, token_days, sessions = Counter(), Counter(), set(), set(), set()
    for f in glob.glob(str(home / "projects" / "**" / "*.jsonl"), recursive=True):
        for line in open(f, errors="replace"):
            if '"usage"' not in line or '"assistant"' not in line:
                if '"user"' in line:
                    log_prompt(line)
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            u, mid, ts = m.get("usage"), m.get("id") or d.get("requestId"), d.get("timestamp")
            if not u or not mid or not ts or mid in seen or m.get("model") == "<synthetic>":
                continue
            seen.add(mid)
            t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz)
            if t.year != year:
                continue
            for k in kinds:
                tokens[k] += u.get(k) or 0
            models[m.get("model")] += 1
            token_days.add(t.date().isoformat())
            sessions.add(d.get("sessionId"))

    # Older Claude Code versions kept running totals for /stats here. Used only when
    # its whole window falls inside this year and before the oldest transcript, so nothing counts twice.
    cache_file = home / "stats-cache.json"
    if cache_file.exists():
        sc = json.load(open(cache_file))
        first, last = (sc.get("firstSessionDate") or "")[:10], sc.get("lastComputedDate") or ""
        if first[:4] == last[:4] == str(year) and (not token_days or last < min(token_days)):
            camel = {"input_tokens": "inputTokens", "output_tokens": "outputTokens",
                     "cache_read_input_tokens": "cacheReadInputTokens", "cache_creation_input_tokens": "cacheCreationInputTokens"}
            for model, usage in sc.get("modelUsage", {}).items():
                for k, ck in camel.items():
                    tokens[k] += usage.get(ck) or 0
            token_days |= {d["date"] for d in sc.get("dailyActivity", [])}
    # A prompt can be in both sources; taking the larger count per day, hour and folder never counts one twice.
    for k in set(hist) | set(logged):
        n = max(hist[k], logged[k])
        prompts += n; days[k[0]] += n; hours[k[1]] += n; projects[k[2]] += n
    assert sum(hist.values()) <= prompts <= sum(hist.values()) + sum(logged.values())
    covered = sum(n for d, n in days.items() if d in token_days)
    print(f"  claude: {prompts} prompts, {sum(tokens.values()):,} tokens logged on {len(token_days)} days")
    return dict(prompts=prompts, slash_commands=slash, days=dict(days), hours={str(h): n for h, n in hours.items()},
                projects=projects.most_common(10), tokens=dict(tokens), models=models.most_common(),
                token_days=len(token_days), sessions=len(sessions),
                prompt_coverage_pct=round(100 * covered / prompts) if prompts else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".", help="folder holding config.json (default: here)")
    ap.add_argument("--only", help="comma-separated sources to fetch, e.g. jira,claude")
    a = ap.parse_args()
    root = Path(a.dir)
    cfg = json.load(open(root / "config.json"))
    year, tz = int(cfg.get("year") or date.today().year), ZoneInfo(cfg.get("timezone") or "UTC")
    (root / "raw").mkdir(exist_ok=True)
    wanted = set(a.only.split(",")) if a.only else {"github", "gitlab", "jira", "claude"}
    steps = {"github": lambda: fetch_github(cfg, year), "gitlab": lambda: fetch_gitlab(cfg, year),
             "jira": lambda: fetch_jira(cfg, year), "claude": lambda: fetch_claude(cfg, year, tz)}
    for name, step in steps.items():
        enabled = cfg.get(name) not in (None, False)
        if name not in wanted or not enabled:
            continue
        print(f"Fetching {name}…")
        data = step()
        if data is not None:
            json.dump(data, open(root / "raw" / f"{name}.json", "w"))
    print("Done. Next: python3 compute.py")


if __name__ == "__main__":
    main()
