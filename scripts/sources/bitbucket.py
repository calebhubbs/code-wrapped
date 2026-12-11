"""Bitbucket Cloud and Bitbucket Server / Data Center, written in the shared MR and Review shapes (see compute.py)."""
import base64, sys, urllib.parse
from datetime import datetime, timezone

from sources import common

CLOUD = "https://api.bitbucket.org/2.0"
CLOUD_STATE = {"MERGED": "merged", "DECLINED": "closed", "SUPERSEDED": "closed", "OPEN": "open"}
SERVER_STATE = {"MERGED": "merged", "DECLINED": "closed", "OPEN": "open"}


def in_year(iso, year):
    # shortcut: the year in UTC, not the person's timezone; compute.py re-checks in local time, so only a PR opened
    # late on Dec 31 local time (already Jan 1 in UTC) is lost. Pass the timezone in if that ever matters.
    return iso is not None and iso[:4] == str(year)


# ---------- Bitbucket Cloud ----------
def fetch_cloud(cfg, year):
    b = cfg["bitbucket"]
    token = common.need_env("BITBUCKET_API_TOKEN", "an Atlassian API token with Bitbucket scopes, from id.atlassian.com")
    auth = {"Authorization": "Basic " + base64.b64encode(f"{b['email']}:{token}".encode()).decode()}
    get = lambda url: common.http_json(url, auth)
    every = lambda url: common.page_through(url, get, lambda page: page.get("values", []), lambda page: page.get("next"))
    me = get(f"{CLOUD}/user")
    states = "state=MERGED&state=OPEN&state=DECLINED&state=SUPERSEDED"
    created = urllib.parse.quote(f'created_on >= {year}-01-01T00:00:00+00:00 AND created_on < {year + 1}-01-01T00:00:00+00:00')

    mrs = []
    for ws in b["workspaces"]:
        for p in every(f"{CLOUD}/workspaces/{ws}/pullrequests/{urllib.parse.quote(me['uuid'])}?{states}&q={created}&pagelen=50"):
            if not in_year(p["created_on"], year):
                continue
            repo_path = p["destination"]["repository"]["full_name"]
            pr_api = f"{CLOUD}/repositories/{repo_path}/pullrequests/{p['id']}"
            state = CLOUD_STATE.get(p["state"], "closed")
            m = dict(host="Bitbucket", repo=repo_path.split("/")[-1], path=repo_path, title=p["title"],
                     url=p["links"]["html"]["href"], state=state, created=p["created_on"], merged=None,
                     add=0, dele=0, files=0, commits=0)
            if state == "merged":
                files = every(f"{pr_api}/diffstat")
                m.update(add=sum(f.get("lines_added") or 0 for f in files), dele=sum(f.get("lines_removed") or 0 for f in files),
                         files=len(files), commits=len(every(f"{pr_api}/commits")))
                # The PR itself has no merge time; the activity log's first MERGED update does.
                merges = [a["update"]["date"] for a in every(f"{pr_api}/activity")
                          if (a.get("update") or {}).get("state") == "MERGED"]
                m["merged"] = min(merges) if merges else p["updated_on"]
            mrs.append(m)

    reviews = []
    for ws in b["workspaces"]:
        for repo in every(f"{CLOUD}/repositories/{ws}?role=member&pagelen=100"):
            repo_path = repo["full_name"]
            for p in every(f"{CLOUD}/repositories/{repo_path}/pullrequests?{states}&q={created}&fields=%2Bvalues.participants&pagelen=50"):
                if p["author"].get("uuid") == me["uuid"]:
                    continue
                mine = [x for x in p.get("participants", []) if (x.get("user") or {}).get("uuid") == me["uuid"]]
                if not mine:
                    continue
                pr_api = f"{CLOUD}/repositories/{repo_path}/pullrequests/{p['id']}"
                comments = [c for c in every(f"{pr_api}/comments") if (c.get("user") or {}).get("uuid") == me["uuid"] and not c.get("deleted")]
                approved = any(x.get("approved") for x in mine)
                if not (approved or comments):
                    continue  # added as a reviewer but never acted on it
                reviews.append(dict(host="Bitbucket", url=p["links"]["html"]["href"], title=p["title"], repo=repo_path.split("/")[-1],
                                    author=p["author"].get("nickname") or p["author"].get("display_name"),
                                    name=p["author"].get("display_name"), approved=approved, comments=len(comments),
                                    when=min([c["created_on"] for c in comments] + [x["participated_on"] for x in mine if x.get("participated_on")])))
    print(f"  bitbucket: {len(mrs)} PRs you opened, {len(reviews)} you reviewed")
    return dict(host="Bitbucket", mrs=mrs, reviews=reviews, activity=[])


# ---------- Bitbucket Server / Data Center ----------
def from_ms(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if ms else None


def fetch_server(cfg, year):
    s = cfg["bitbucket_server"]
    token = common.need_env("BITBUCKET_SERVER_TOKEN", "an HTTP access token from your Bitbucket profile, Manage account")
    base = s["url"].rstrip("/") + "/rest/api/1.0"
    get = lambda url: common.http_json(url, {"Authorization": f"Bearer {token}"})

    def every(url):
        sep = "&" if "?" in url else "?"
        return common.page_through(f"{url}{sep}limit=100&start=0", get, lambda page: page.get("values", []),
                                   lambda page: None if page.get("isLastPage", True) else f"{url}{sep}limit=100&start={page['nextPageStart']}")

    # shortcut: the dashboard has no date filter, so every PR is paged and the year is picked here; fine for a few thousand PRs.
    authored = [p for p in every(f"{base}/dashboard/pull-requests?role=AUTHOR&state=ALL") if in_year(from_ms(p["createdDate"]), year)]
    me = s.get("username") or (authored[0]["author"]["user"]["name"] if authored else None)
    if not me:
        sys.exit("Bitbucket Server didn't say who you are (no PRs of yours this year). Add bitbucket_server.username to config.json.")
    pr_api = lambda p: f"{base}/projects/{p['toRef']['repository']['project']['key']}/repos/{p['toRef']['repository']['slug']}/pull-requests/{p['id']}"
    path = lambda p: f"{p['toRef']['repository']['project']['key']}/{p['toRef']['repository']['slug']}"

    mrs = []
    for p in authored:
        state = SERVER_STATE.get(p["state"], "closed")
        m = dict(host="Bitbucket", repo=p["toRef"]["repository"]["slug"], path=path(p), title=p["title"],
                 url=p["links"]["self"][0]["href"], state=state, created=from_ms(p["createdDate"]),
                 merged=from_ms(p.get("closedDate")) if state == "merged" else None, add=0, dele=0, files=0, commits=0)
        if state == "merged":
            diffs = get(f"{pr_api(p)}/diff?contextLines=0").get("diffs", [])
            segments = [seg for d in diffs for h in d.get("hunks", []) for seg in h.get("segments", [])]
            m.update(add=sum(len(seg["lines"]) for seg in segments if seg["type"] == "ADDED"),
                     dele=sum(len(seg["lines"]) for seg in segments if seg["type"] == "REMOVED"),
                     files=len(diffs), commits=len(every(f"{pr_api(p)}/commits")))
        mrs.append(m)

    reviews = []
    for p in every(f"{base}/dashboard/pull-requests?role=REVIEWER&state=ALL"):
        if not in_year(from_ms(p["createdDate"]), year) or p["author"]["user"]["name"] == me:
            continue
        said = [a for a in every(f"{pr_api(p)}/activities") if a.get("action") == "COMMENTED" and a["user"]["name"] == me]
        approved = any(r["user"]["name"] == me and r.get("approved") for r in p.get("reviewers", []))
        if not (approved or said):
            continue
        reviews.append(dict(host="Bitbucket", url=p["links"]["self"][0]["href"], title=p["title"], repo=p["toRef"]["repository"]["slug"],
                            author=p["author"]["user"]["name"], name=p["author"]["user"].get("displayName"), approved=approved,
                            comments=len(said), when=from_ms(min([a["createdDate"] for a in said] or [p["createdDate"]]))))
    print(f"  bitbucket server: {len(mrs)} PRs you opened, {len(reviews)} you reviewed")
    return dict(host="Bitbucket", mrs=mrs, reviews=reviews, activity=[])
