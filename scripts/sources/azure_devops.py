"""Azure DevOps Repos (pull requests and reviews), written in the shared MR and Review shapes (see compute.py).

Azure DevOps reports no line counts on a pull request, so add/dele/files are null and the size slides are left out.
"""
import base64, urllib.parse

from sources import common

API = "api-version=7.1"
PAGE_SIZE = 100
CHUNK = 200  # the work items endpoint takes at most 200 ids per call
STATE = {"completed": "merged", "abandoned": "closed", "active": "open"}
APPROVED_VOTE = 5  # 10 = approved, 5 = approved with suggestions, 0 = no vote, negative = waiting or rejected


def connect(cfg):
    """(base URL, auth headers) for the organization in config, from the personal access token."""
    pat = common.need_env("AZURE_DEVOPS_PAT", "a personal access token with Code (Read) and Work Items (Read), from User settings")
    auth = {"Authorization": "Basic " + base64.b64encode(f":{pat}".encode()).decode()}
    return f"https://dev.azure.com/{cfg['azure_devops']['organization']}", auth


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
    base, auth = connect(cfg)
    get = lambda url: common.http_json(url, auth)
    me = get(f"{base}/_apis/connectionData")["authenticatedUser"]["id"]
    in_year = lambda iso: iso is not None and iso[:4] == str(year)  # shortcut: UTC year, same trade-off as bitbucket.in_year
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


def fetch_boards(cfg, year):
    """Azure Boards work items assigned to you and closed in the year, and ones you created, as shared-shape Tickets."""
    base, auth = connect(cfg)
    get = lambda url: common.http_json(url, auth)
    span = lambda field: f"[{field}] >= '{year}-01-01' AND [{field}] < '{year + 1}-01-01'"

    def wiql(where):
        found = common.http_json(f"{base}/_apis/wit/wiql?{API}", auth, "POST", {"query": f"SELECT [System.Id] FROM WorkItems WHERE {where}"})
        return [w["id"] for w in found["workItems"]]

    def items(ids, fields):
        out = []
        for i in range(0, len(ids), CHUNK):
            out += get(f"{base}/_apis/wit/workitems?ids={','.join(map(str, ids[i:i + CHUNK]))}&fields={','.join(fields)}&{API}")["value"]
        return out

    fields = ["System.Title", "System.WorkItemType", "System.TeamProject", "System.CreatedDate",
              "Microsoft.VSTS.Common.ClosedDate", "System.Parent"]
    done_ids = wiql(f"[System.AssignedTo] = @Me AND {span('Microsoft.VSTS.Common.ClosedDate')}")
    reported_ids = wiql(f"[System.CreatedBy] = @Me AND {span('System.CreatedDate')}")
    found = {w["id"]: w["fields"] for w in items(sorted(set(done_ids) | set(reported_ids)), fields)}
    parents = sorted({f["System.Parent"] for f in found.values() if f.get("System.Parent")})
    parent_titles = {w["id"]: w["fields"]["System.Title"] for w in items(parents, ["System.Title"])}
    ticket = lambda n: dict(source="Azure Boards", key=str(n), title=found[n]["System.Title"], type=found[n]["System.WorkItemType"],
                            project=found[n]["System.TeamProject"], epic=parent_titles.get(found[n].get("System.Parent")),
                            created=found[n]["System.CreatedDate"], resolved=found[n].get("Microsoft.VSTS.Common.ClosedDate"))
    print(f"  azure boards: {len(done_ids)} done, {len(reported_ids)} you created")
    return dict(source="Azure Boards", tickets=common.tickets_from([ticket(n) for n in done_ids], [ticket(n) for n in reported_ids]),
                reported_available=True)
