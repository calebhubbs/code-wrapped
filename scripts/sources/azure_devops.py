"""Azure DevOps Repos (pull requests and reviews), written in the shared MR and Review shapes (see compute.py).

Azure DevOps reports no line counts on a pull request, so add/dele/files are null and the size slides are left out.
"""
import base64, urllib.parse

from sources import common

API = "api-version=7.1"
PAGE_SIZE = 100
STATE = {"completed": "merged", "abandoned": "closed", "active": "open"}
APPROVED_VOTE = 5  # 10 = approved, 5 = approved with suggestions, 0 = no vote, negative = waiting or rejected


def connect(cfg):
    """(base URL, get) for the organization in config, authenticated with the personal access token."""
    pat = common.need_env("AZURE_DEVOPS_PAT", "a personal access token with Code (Read) and Work Items (Read), from User settings")
    auth = {"Authorization": "Basic " + base64.b64encode(f":{pat}".encode()).decode()}
    return f"https://dev.azure.com/{cfg['azure_devops']['organization']}", lambda url: common.http_json(url, auth)


def projects(cfg, base, get):
    """Project names from config, or every project in the organization."""
    named = cfg["azure_devops"].get("projects")
    if named:
        return named
    # shortcut: one page of 500 projects; follow the continuation token if an organization ever has more.
    return [p["name"] for p in get(f"{base}/_apis/projects?$top=500&{API}")["value"]]


def pull_requests(base, get, project, criteria):
    """Every pull request in a project matching a search criterion, paged with $top/$skip until a short page."""
    out, skip = [], 0
    while True:
        page = get(f"{base}/{urllib.parse.quote(project)}/_apis/git/pullrequests?searchCriteria.{criteria}"
                   f"&searchCriteria.status=all&$top={PAGE_SIZE}&$skip={skip}&{API}")["value"]
        out += page
        if len(page) < PAGE_SIZE:
            return out
        skip += PAGE_SIZE


def web_url(base, p):
    return f"{base}/{urllib.parse.quote(p['repository']['project']['name'])}/_git/{urllib.parse.quote(p['repository']['name'])}/pullrequest/{p['pullRequestId']}"


def fetch_repos(cfg, year):
    base, get = connect(cfg)
    me = get(f"{base}/_apis/connectionData")["authenticatedUser"]["id"]
    in_year = lambda iso: iso is not None and iso[:4] == str(year)
    mrs, reviews = [], []
    for project in projects(cfg, base, get):
        for p in pull_requests(base, get, project, f"creatorId={me}"):
            if not in_year(p["creationDate"]):
                continue
            state = STATE.get(p["status"], "closed")
            mrs.append(dict(host="Azure DevOps", repo=p["repository"]["name"], path=f"{project}/{p['repository']['name']}",
                            title=p["title"], url=web_url(base, p), state=state, created=p["creationDate"],
                            merged=p.get("closedDate") if state == "merged" else None, add=None, dele=None, files=None, commits=None))
        for p in pull_requests(base, get, project, f"reviewerId={me}"):
            if not in_year(p["creationDate"]) or p["createdBy"]["id"] == me:
                continue
            threads = get(f"{base}/{urllib.parse.quote(project)}/_apis/git/repositories/{p['repository']['id']}"
                          f"/pullRequests/{p['pullRequestId']}/threads?{API}")["value"]
            said = [c for t in threads for c in t.get("comments", [])
                    if c["author"]["id"] == me and c.get("commentType") == "text" and not c.get("isDeleted")]
            approved = any(r["id"] == me and r.get("vote", 0) >= APPROVED_VOTE for r in p.get("reviewers", []))
            if not (approved or said):
                continue  # added as a reviewer but never acted on it
            reviews.append(dict(host="Azure DevOps", url=web_url(base, p), title=p["title"], repo=p["repository"]["name"],
                                author=p["createdBy"].get("uniqueName") or p["createdBy"]["displayName"],
                                name=p["createdBy"]["displayName"], approved=approved, comments=len(said),
                                when=min([c["publishedDate"] for c in said] or [p.get("closedDate") or p["creationDate"]])))
    print(f"  azure devops: {len(mrs)} PRs you opened, {len(reviews)} you reviewed")
    return dict(host="Azure DevOps", mrs=mrs, reviews=reviews, activity=[])
