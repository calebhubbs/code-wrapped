"""Turn raw/*.json (from fetch.py) into stats.json (read by build.py).

Every number on the page is computed here, and the self-checks at the bottom
must pass before stats.json is written. Sources that weren't fetched come out
as null and their slides are skipped.

Usage: python3 compute.py [--dir FOLDER]
"""
import argparse, json, re, statistics as st, collections as C
from datetime import datetime, timedelta, date
from pathlib import Path
from zoneinfo import ZoneInfo

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--dir", default=".", help="folder holding config.json and raw/ (default: here)")
ROOT = Path(ap.parse_args().dir)
cfg = json.load(open(ROOT / "config.json"))
YEAR = int(cfg.get("year") or date.today().year)
TZ = ZoneInfo(cfg.get("timezone") or "UTC")
WORK_START, WORK_END = cfg.get("work_hours") or (9, 17)  # local clock hours, Monday to Friday
raw = lambda name: json.load(open(ROOT / "raw" / f"{name}.json")) if (ROOT / "raw" / f"{name}.json").exists() else None
GH, GL, JIRA, CLAUDE = raw("github"), raw("gitlab"), raw("jira"), raw("claude")


def turned_on(source):
    """Turned off in config means left out, even if an old raw file from an earlier run is still there."""
    if source == "azure_boards":
        return bool((cfg.get("azure_devops") or {}).get("boards"))
    return cfg.get(source) not in (None, False)


# Same shape: see agent_totals in sources/ai.py.
AGENTS = {name: raw(key) for name, key in (("OpenCode", "opencode"), ("Cursor", "cursor"), ("Codex", "codex")) if turned_on(key)}
# Newer sources write the shared MR/Review and Ticket shapes themselves (see the design doc); GitHub, GitLab and Jira
# keep their raw API dumps and are turned into those shapes below.
CODE_HOSTS = [raw(k) for k in ("bitbucket", "bitbucket_server", "azure_devops") if turned_on(k) and raw(k)]
TRACKERS = [raw(k) for k in ("linear", "github_issues", "azure_boards", "asana", "shortcut") if turned_on(k) and raw(k)]
if not (GH or GL or CODE_HOSTS):
    raise SystemExit("No code host data in raw/. Run fetch.py first; the page needs at least one code host.")

EXCLUDE = [x.lower() for x in cfg.get("exclude", [])]
GH_ORGS = [o.lower() + "/" for o in (cfg.get("github") or {}).get("orgs") or []]
GL_GROUPS = [g.lower().rstrip("/") + "/" for g in (cfg.get("gitlab") or {}).get("groups") or []]
ALIASES = cfg.get("aliases", {})  # login or username -> display name
BOTS = {b.lower() for b in cfg.get("bots", [])} | {"dependabot", "renovate", "renovate-bot", "github-actions"}


def local(ts):
    # Jira writes "+0000"; Python before 3.11 only reads "+00:00".
    return datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", ts.replace("Z", "+00:00"))).astimezone(TZ)


def in_year(ts):
    return ts is not None and local(ts).year == YEAR


def excluded(path, title=""):
    text = f"{path} {title or ''}".lower()
    return any(x in text for x in EXCLUDE)


def in_scope(path, prefixes):
    return (not prefixes or any(path.lower().startswith(p) for p in prefixes)) and not excluded(path)


def is_bot(user):
    u = user.lower()
    return u.endswith("[bot]") or u.endswith("-bot") or u.endswith("_bot") or u in BOTS


def display_name(login, name):
    name = ALIASES.get(login) or name or login
    return name.title() if name.islower() else name  # "ada lovelace" -> "Ada Lovelace", but leave "DeShawn McRae" alone


# ---------- authored MRs / PRs, normalised to one shape ----------
mrs = []
for m in (GL or {}).get("mrs", []):
    path = m["project"]["fullPath"]
    if not in_scope(path, GL_GROUPS) or excluded(path, m["title"]):
        continue
    d = m["diffStatsSummary"] or {"additions": 0, "deletions": 0, "fileCount": 0}
    mrs.append(dict(host="GitLab", repo=path.split("/")[-1], path=path, title=m["title"], url=m["webUrl"],
                    state=m["state"], created=m["createdAt"], merged=m["mergedAt"],
                    add=d["additions"], dele=d["deletions"], files=d["fileCount"], commits=m["commitCount"] or 0))
for p in (GH or {}).get("prs", []):
    path = p["repository"]["nameWithOwner"]
    if not in_scope(path, GH_ORGS) or excluded(path, p["title"]):
        continue
    state = "merged" if p["mergedAt"] else p["state"].lower()
    mrs.append(dict(host="GitHub", repo=path.split("/")[-1], path=path, title=p["title"], url=p["url"],
                    state=state, created=p["createdAt"], merged=p["mergedAt"],
                    add=p["additions"], dele=p["deletions"], files=p["changedFiles"], commits=p["commits"]["totalCount"]))
for h in CODE_HOSTS:
    mrs += [m for m in h["mrs"] if not excluded(m["path"], m["title"])]
mrs = [m for m in mrs if in_year(m["created"])]
for m in mrs:
    m["size"] = None if m["add"] is None else m["add"] + m["dele"]  # Azure DevOps doesn't report line counts
merged = [m for m in mrs if m["state"] == "merged"]
measured = [m for m in merged if m["size"] is not None]
if not merged:
    raise SystemExit(f"No merged MRs/PRs found for {YEAR} in scope. Check github.orgs / gitlab.groups / exclude in config.json.")

# Size stats skip 0-line MRs: they change only binary files (images, fonts), so "0 lines" would misstate their size.
sized = sorted([m for m in measured if m["size"] > 0], key=lambda m: m["size"])
sizes = [m["size"] for m in sized]
pick = lambda m: {k: m[k] for k in ("title", "repo", "url", "add", "dele", "files", "size", "host")} | {"merged": local(m["merged"]).strftime("%b %-d")}

buckets = C.OrderedDict([("XS · under 10", 0), ("S · 10–99", 0), ("M · 100–499", 0), ("L · 500–999", 0), ("XL · 1,000+", 0)])
for s in sizes:
    key = list(buckets)[0 if s < 10 else 1 if s < 100 else 2 if s < 500 else 3 if s < 1000 else 4]
    buckets[key] += 1



def work_hours_between(start, end):
    """Hours between two times that fall inside working hours on weekdays, so a Friday-to-Monday MR isn't charged the weekend.
    shortcut: public holidays still count as workdays; add a holiday list to config if that skews someone's numbers."""
    total, day = 0.0, start.date()
    while day <= end.date():
        if day.weekday() < 5:
            open_ = datetime(day.year, day.month, day.day, WORK_START, tzinfo=TZ)
            close = datetime(day.year, day.month, day.day, WORK_END, tzinfo=TZ)
            total += max(0.0, (min(end, close) - max(start, open_)).total_seconds())
        day += timedelta(days=1)
    return total / 3600


work_hours_to_merge = sorted(work_hours_between(local(m["created"]), local(m["merged"])) for m in merged)
same_day = sum(1 for m in merged if local(m["merged"]).date() == local(m["created"]).date())

# ---------- repos ----------
repo_merged = C.Counter(m["repo"] for m in merged)
repo_lines = C.Counter()
for m in merged:
    repo_lines[m["repo"]] += m["size"] or 0
projects = (GL or {}).get("projects", {})
ev_path = lambda e: projects.get(str(e.get("project_id"))) or ""
ev = [e for e in (GL or {}).get("events", []) if in_year(e["created_at"]) and ev_path(e) and in_scope(ev_path(e), GL_GROUPS)]
pushes = [e for e in ev if e["action_name"] in ("pushed to", "pushed new")]
pushed_repos = {ev_path(e).split("/")[-1] for e in pushes}
all_repos = pushed_repos | {m["repo"] for m in mrs}  # same-named repos on two hosts count once

top_repo = repo_merged.most_common(1)[0][0]
top_repo_mrs = [m for m in merged if m["repo"] == top_repo]

# ---------- kind of work (conventional-commit prefix in the title) ----------
TYPE_NAMES = {"feat": "Features", "fix": "Fixes", "perf": "Performance", "refactor": "Refactors", "test": "Tests",
              "chore": "Chores", "docs": "Docs", "ci": "CI / build", "build": "CI / build", "wip": "Work in progress",
              "revert": "Reverts", "style": "Style"}
TICKET = r"\[?[A-Z][A-Z0-9]+-\d+\]?:?\s*"


def clean_title(title):
    """The title a person would say out loud: no Draft:, ticket key or feat(scope): prefix."""
    t = re.sub(r"^(Draft:\s*|WIP:\s*)+", "", title, flags=re.I).strip()
    t = re.sub(r"^" + TICKET, "", t)
    t = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", t)
    t = re.sub(r"\s*" + TICKET + r"$", "", t)
    return (t.strip() or title).replace(" -> ", " → ")


def work_type(title):
    t = re.sub(r"^(Draft:\s*)+", "", title, flags=re.I).strip()
    t = re.sub(r"^" + TICKET, "", t)
    m = re.match(r"^(\w+)(\([^)]*\))?!?:", t)
    if m and m.group(1).lower() in TYPE_NAMES:
        return TYPE_NAMES[m.group(1).lower()]
    low = t.lower()
    if re.search(r"\b(fix|bug|crash|broken)\b", low): return "Fixes"
    if re.search(r"\b(test|spec)\b", low): return "Tests"
    if re.search(r"\b(bump|upgrade|update|cleanup|clean up|remove|rm)\b", low): return "Chores"
    return "Features"


def scope(title):
    t = re.sub(r"^(Draft:\s*)+", "", title, flags=re.I).strip()
    m = re.match(r"^\w+\(([^)]+)\)!?:", t)
    if not m or re.fullmatch(r"[A-Z]+-\d+", m.group(1)):
        return None
    return m.group(1).split(",")[0].strip().lower()


types = C.Counter(work_type(m["title"]) for m in merged)
scopes = C.Counter(s for s in (scope(m["title"]) for m in merged) if s)

# ---------- code review of other people's work ----------
reviewed = {}  # key -> {author, name, title, url, repo, approved, comments}
me_gl = (GL or {}).get("username")
mine_gl = {(m["project_id"], m["iid"]) for m in (GL or {}).get("rest_authored", [])}
others = {(m["project_id"], m["iid"]): m for m in (GL or {}).get("others", [])}
for e in ev:
    if e["action_name"] == "approved" and e.get("target_type") == "MergeRequest":
        k, kind = (e["project_id"], e["target_iid"]), "approved"
    elif e["action_name"] == "commented on" and (e.get("note") or {}).get("noteable_type") == "MergeRequest":
        k, kind = (e["project_id"], e["note"]["noteable_iid"]), "comment"
    else:
        continue
    if k in mine_gl or k not in others or others[k]["author"]["username"] == me_gl:
        continue
    o = others[k]
    r = reviewed.setdefault(("gl",) + k, dict(author=o["author"]["username"], name=display_name(o["author"]["username"], o["author"]["name"]),
                                             title=o["title"], url=o["web_url"], repo=o["references"]["full"].split("!")[0].split("/")[-1],
                                             approved=False, comments=0))
    if kind == "approved": r["approved"] = True
    else: r["comments"] += 1

me_gh = (GH or {}).get("login")
gh_rev = [p for p in (GH or {}).get("reviewed", []) if p.get("author") and in_scope(p["repository"]["nameWithOwner"], GH_ORGS)]
for p in gh_rev:
    if p["author"]["login"] == me_gh or not in_year(p["createdAt"]):
        continue
    nodes = (p.get("reviews") or {}).get("nodes", [])
    login = p["author"]["login"]
    r = reviewed.setdefault(("gh", p["url"]), dict(author=login, name=display_name(login, GH["names"].get(login)), title=p["title"],
                                                   url=p["url"], repo=p["repository"]["nameWithOwner"].split("/")[-1],
                                                   approved=False, comments=0))
    r["approved"] |= any(n["state"] == "APPROVED" for n in nodes)
    # A review's inline comments count once each; a review with no inline comments counts as one comment.
    r["comments"] += sum(n["comments"]["totalCount"] or (n["state"] in ("COMMENTED", "CHANGES_REQUESTED")) for n in nodes)
    if not nodes:
        r["comments"] += 1  # found through commenter:, so there's at least one comment
shared_reviews = [r for h in CODE_HOSTS for r in h["reviews"] if in_year(r["when"]) and not excluded(r["repo"], r["title"])]
for r in shared_reviews:
    reviewed[(r["host"], r["url"])] = {k: r[k] for k in ("author", "name", "title", "url", "repo", "approved", "comments")}
human = {k: v for k, v in reviewed.items() if not is_bot(v["author"])}
bots = {k: v for k, v in reviewed.items() if is_bot(v["author"])}
people = C.Counter(v["name"] for v in human.values())
most_discussed = max(human.values(), key=lambda v: v["comments"]) if human else None

# ---------- time ----------
stamps = [local(e["created_at"]) for e in ev]
# GitLab's MR times are already in its activity events; every other host's come from the MRs themselves.
stamps += [local(m["created"]) for m in mrs if m["host"] != "GitLab"]
stamps += [local(m["merged"]) for m in merged if m["host"] != "GitLab"]
stamps += [local(r["when"]) for r in shared_reviews]
stamps += [local(ts) for h in CODE_HOSTS for ts in h.get("activity", [])]
for p in gh_rev:
    for r in (p.get("reviews") or {}).get("nodes", []):
        if r["submittedAt"] and in_year(r["submittedAt"]):
            stamps.append(local(r["submittedAt"]))
stamps = [s for s in stamps if s.year == YEAR]
hours = C.Counter(s.hour for s in stamps)
dows = C.Counter(s.strftime("%A") for s in stamps)
days = sorted({s.date() for s in stamps})
# Workday streak: weekends don't break it, a missed weekday does.
wk = [d for d in days if d.weekday() < 5]
wstreak = wbest = 1
wbest_end = wk[0] if wk else days[0]
for a, b in zip(wk, wk[1:]):
    gap = sum(1 for i in range(1, (b - a).days) if (a + timedelta(i)).weekday() < 5)
    wstreak = wstreak + 1 if gap == 0 else 1
    if wstreak > wbest:
        wbest, wbest_end = wstreak, b
late = [s for s in stamps if s.hour >= 21 or s.hour < 5]
weekend = [s for s in stamps if s.weekday() >= 5]
month_merged = C.Counter(local(m["merged"]).month for m in merged)
day_merged = C.Counter(local(m["merged"]).date() for m in merged)
best_day, best_day_n = day_merged.most_common(1)[0]
best_month, best_month_n = month_merged.most_common(1)[0]
best_month_mrs = [m for m in merged if local(m["merged"]).month == best_month]
bm_repo, bm_repo_n = C.Counter(m["repo"] for m in best_month_mrs).most_common(1)[0]
bm_repo_first = min(local(m["merged"]) for m in merged if m["repo"] == bm_repo)

# The year's opening move: first GitLab push if there is one (GitHub keeps no push history), else the first MR opened.
if pushes:
    fp = min(pushes, key=lambda e: e["created_at"])
    t = local(fp["created_at"])
    first = dict(kind="push", when=t.strftime("%B %-d"), time=t.strftime("%-I:%M %p"), repo=ev_path(fp).split("/")[-1],
                 ref=(fp.get("push_data") or {}).get("ref"), title=(fp.get("push_data") or {}).get("commit_title"))
else:
    fm = min(mrs, key=lambda m: m["created"])
    t = local(fm["created"])
    first = dict(kind="mr", when=t.strftime("%B %-d"), time=t.strftime("%-I:%M %p"), repo=fm["repo"], ref=None, title=fm["title"])

# ---------- tickets, every tracker added together ----------
def jira_tickets(data):
    """Jira's raw search results in the shared Ticket shape. `done` means done and assigned to you, as every tracker sets it."""
    by_key = {}
    for i in data["done"]:
        f = i["fields"]
        by_key[i["key"]] = dict(source="Jira", key=i["key"], title=f.get("summary"), type=f["issuetype"]["name"],
                                project=f["project"]["name"], epic=((f.get("parent") or {}).get("fields") or {}).get("summary"),
                                created=f["created"], resolved=f.get("resolutiondate"),
                                done=f["status"]["statusCategory"]["key"] == "done", reported_by_me=False)
    for i in data["reported"]:
        f = i["fields"]
        by_key.setdefault(i["key"], dict(source="Jira", key=i["key"], title=f.get("summary"), type=f["issuetype"]["name"],
                                         project=f["project"]["name"], epic=None, created=f["created"], resolved=None,
                                         done=False))["reported_by_me"] = True
    return list(by_key.values())


boards = ([dict(source="Jira", tickets=jira_tickets(JIRA), reported_available=True)] if JIRA else []) + TRACKERS
tickets = None
if boards:
    every = [t for b in boards for t in b["tickets"]]
    resolved = [t for t in every if t["done"] and in_year(t["resolved"])]
    cycle = sorted((local(t["resolved"]) - local(t["created"])).days for t in resolved)
    tickets = dict(sources=[b["source"] for b in boards], resolved=len(resolved),
                   # None, not 0, when no tracker can say who wrote a ticket: the page then leaves the line out.
                   reported=sum(1 for t in every if t["reported_by_me"] and in_year(t["created"]))
                   if any(b["reported_available"] for b in boards) else None,
                   types=C.Counter(t["type"] for t in resolved).most_common(),
                   projects=C.Counter(t["project"] for t in resolved).most_common(),
                   epics=C.Counter(t["epic"] for t in resolved if t["epic"]).most_common(5),
                   median_cycle_days=st.median(cycle) if cycle else None)

# ---------- AI prompts, every tool added together ----------
asked = {name: a for name, a in AGENTS.items() if a and a.get("prompts")}
if CLAUDE and CLAUDE["prompts"]:
    asked["Claude Code"] = dict(prompts=CLAUDE["prompts"], prompt_days=CLAUDE["days"], projects=CLAUDE["projects"])
ai = None
if asked:
    prompt_days, prompt_projects = C.Counter(), C.Counter()
    for a in asked.values():
        prompt_days.update(a["prompt_days"])
        prompt_projects.update(dict(a["projects"]))
    busiest = max(prompt_days, key=prompt_days.get)
    total_prompts = sum(a["prompts"] for a in asked.values())
    ai = dict(tools=sorted(((name, a["prompts"]) for name, a in asked.items()), key=lambda x: -x[1]), prompts=total_prompts,
              active_days=len(prompt_days), busiest_day=date.fromisoformat(busiest).strftime("%A, %B %-d"),
              busiest_day_n=prompt_days[busiest], projects=[(p, c) for p, c in prompt_projects.most_common() if not excluded(p)][:5],
              per_merge=round(total_prompts / len(merged), 1),
              slash_commands=CLAUDE["slash_commands"] if "Claude Code" in asked else None)  # only Claude Code's history marks them

# ---------- AI tokens, every agent added together ----------
# Claude Code's raw counts use the API's names; the other agents are already in fetch.py's common shape.
per_agent = {}
if CLAUDE and CLAUDE.get("tokens"):
    ct = CLAUDE["tokens"]
    per_agent["Claude Code"] = dict(
        tokens=dict(input=ct.get("input_tokens", 0), output=ct.get("output_tokens", 0),
                    cache_read=ct.get("cache_read_input_tokens", 0), cache_write=ct.get("cache_creation_input_tokens", 0)),
        models=CLAUDE.get("model_tokens", []), days=CLAUDE.get("days_tokens", {}))
per_agent |= {name: a for name, a in AGENTS.items() if a and sum(a["tokens"].values())}
ai_tokens = None
if per_agent:
    kinds, models, agent_days = C.Counter(), C.Counter(), C.Counter()
    for a in per_agent.values():
        kinds.update(a["tokens"])
        models.update(dict(a["models"]))
        agent_days.update(a["days"])
    by_agent = sorted(((name, sum(a["tokens"].values())) for name, a in per_agent.items()), key=lambda x: -x[1])
    ai_tokens = dict(total=sum(kinds.values()), output=kinds["output"], cache_read=kinds["cache_read"],
                     kinds=dict(kinds), by_agent=by_agent, agents=[n for n, _ in by_agent],
                     top_model=next((m for m, _ in models.most_common() if m), None), days=len(agent_days),
                     claude_days=CLAUDE["token_days"] if "Claude Code" in per_agent else None)

uses_gitlab = any(m["host"] == "GitLab" for m in mrs)
stats = dict(
    year=YEAR, name=cfg["name"], company=cfg.get("company"), timezone=str(TZ),
    term=dict(short="MR", long="merge request") if uses_gitlab else dict(short="PR", long="pull request"),
    hosts=sorted({m["host"] for m in mrs}), generated=datetime.now(TZ).strftime("%b %-d, %Y %-I:%M %p %Z"),
    scope=dict(github_orgs=(cfg.get("github") or {}).get("orgs") or [], gitlab_groups=(cfg.get("gitlab") or {}).get("groups") or [],
               gitlab_host=(cfg.get("gitlab") or {}).get("host") or "gitlab.com", jira_site=(cfg.get("jira") or {}).get("site"),
               exclude=cfg.get("exclude", [])),
    repo_labels=cfg.get("repo_labels", {}),
    mrs=dict(opened=len(mrs), merged=len(merged), closed=sum(1 for m in mrs if m["state"] == "closed"),
             open=sum(1 for m in mrs if m["state"] in ("opened", "open")),
             gitlab=sum(1 for m in merged if m["host"] == "GitLab"), github=sum(1 for m in merged if m["host"] == "GitHub"),
             by_host=C.Counter(m["host"] for m in merged).most_common(),
             merge_rate=round(100 * len(merged) / len(mrs))),
    lines=dict(added=sum(m["add"] for m in measured), deleted=sum(m["dele"] for m in measured),
               files=sum(m["files"] for m in measured), commits=sum(m["commits"] or 0 for m in merged), measured_mrs=len(measured)),
    size=None if not sizes else dict(median=int(st.median(sizes)), mean=round(st.mean(sizes)), p90=sizes[int(len(sizes) * 0.9)],
              biggest=pick(sized[-1]) | {"short_title": clean_title(sized[-1]["title"])},
              smallest=[pick(m) for m in sized if m["size"] == sizes[0]][:5], smallest_n=sum(1 for s in sizes if s == sizes[0]),
              runners_up=[pick(m) for m in sized[-4:-1][::-1]],
              buckets=list(buckets.items()), under_100=round(100 * sum(1 for s in sizes if s < 100) / len(sizes)),
              zero_line=sum(1 for m in measured if m["size"] == 0)),
    merge_time=dict(median_work_hours=round(st.median(work_hours_to_merge), 1), same_day_pct=round(100 * same_day / len(merged)),
                    work_hours=[WORK_START, WORK_END]),
    repos=dict(total=len(all_repos),
               top=[dict(repo=r, merged=n, lines=repo_lines[r]) for r, n in repo_merged.most_common(5)],
               top_repo=dict(name=top_repo, merged=len(top_repo_mrs), share=round(100 * len(top_repo_mrs) / len(merged)),
                             lines=sum(m["size"] or 0 for m in top_repo_mrs))),
    types=types.most_common(), scopes=scopes.most_common(8),
    time=dict(peak_hour=hours.most_common(1)[0][0], hours=[hours.get(h, 0) for h in range(24)],
              peak_day=dows.most_common(1)[0][0], active_days=len(days),
              workday_streak=wbest, workday_streak_end=wbest_end.strftime("%b %-d"),
              late_pct=round(100 * len(late) / len(stamps)), weekend_days=len({s.date() for s in weekend}),
              events=len(stamps), first=first,
              months=[month_merged.get(i, 0) for i in range(1, 13)],
              best_month=datetime(YEAR, best_month, 1).strftime("%B"), best_month_n=best_month_n,
              best_month_repo=dict(name=bm_repo, n=bm_repo_n,
                                   arrived=bm_repo_first.strftime("%b %-d") if bm_repo_first.month == best_month else None),
              best_day=best_day.strftime("%A, %B %-d"), best_day_n=best_day_n),
    reviews=dict(humans=len(human), bots=len(bots), bot_names=[n for n, _ in C.Counter(v["author"] for v in bots.values()).most_common(3)],
                 approved=sum(1 for v in human.values() if v["approved"]),
                 comments=sum(v["comments"] for v in human.values()), people=len(people),
                 top_people=people.most_common(5), ratio=round(len(human) / len(merged), 2),
                 most_discussed=most_discussed and {k: most_discussed[k] for k in ("title", "name", "url", "comments")}),
    tickets=tickets, ai=ai, ai_tokens=ai_tokens,
)

# Self-checks: totals that come from different paths must agree before anything is shown.
assert stats["mrs"]["merged"] == sum(n for _, n in stats["mrs"]["by_host"])
assert sum(stats["time"]["months"]) == len(merged)
assert sum(buckets.values()) == len(sizes) == len(measured) - sum(1 for m in measured if m["size"] == 0)
assert sum(n for _, n in stats["types"]) == len(merged)
assert not any(excluded(m["path"], m["title"]) for m in mrs)
assert stats["reviews"]["approved"] <= stats["reviews"]["humans"]
_fri_4pm, _mon_10am = datetime(2026, 1, 9, WORK_START + 7, tzinfo=TZ), datetime(2026, 1, 12, WORK_START + 1, tzinfo=TZ)
assert work_hours_between(_fri_4pm, _mon_10am) == (WORK_END - WORK_START - 7) + 1, "weekend hours leaked into time to merge"
assert not ai or ai["prompts"] == sum(n for _, n in ai["tools"])
assert not ai_tokens or ai_tokens["total"] == sum(n for _, n in ai_tokens["by_agent"])
json.dump(stats, open(ROOT / "stats.json", "w"), indent=1, default=str)
print(json.dumps({k: stats[k] for k in ("mrs", "lines", "repos", "reviews", "tickets", "ai", "ai_tokens")}, indent=1, default=str))
print("Wrote stats.json. Next: python3 build.py")
