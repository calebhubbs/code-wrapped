"""GitHub pull requests you authored and reviewed, through the gh CLI."""
from sources import common


PR_FIELDS = ("number title state createdAt mergedAt closedAt url additions deletions changedFiles "
             "repository{nameWithOwner} commits{totalCount} author{login}")


def gh_search(query, fields, kind="PullRequest"):
    gql = ("query($q:String!,$after:String){ search(query:$q, type:ISSUE, first:50, after:$after){ "
           "pageInfo{hasNextPage endCursor} nodes{ ... on %s { %s } } } }" % (kind, fields))
    out, after = [], None
    while True:
        cmd = ["gh", "api", "graphql", "-f", "query=" + gql, "-f", "q=" + query] + (["-f", "after=" + after] if after else [])
        page = common.run_json(cmd)["data"]["search"]
        out += [n for n in page["nodes"] if n]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def fetch_github(cfg, year):
    gh = cfg["github"]
    login = gh.get("login") or common.run_json(["gh", "api", "user"])["login"]
    review_fields = PR_FIELDS + f' reviews(author:"{login}", first:50){{ nodes{{ state submittedAt comments{{totalCount}} }} }}'
    prs, reviewed = {}, {}
    for org in gh.get("orgs") or [None]:
        scope = f"org:{org} " if org else ""
        for rng in common.month_ranges(year):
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
            names[u] = common.run_json(["gh", "api", f"users/{u}"]).get("name") or ""
        except SystemExit:
            names[u] = ""  # deleted or bot accounts have no profile
    return dict(login=login, prs=list(prs.values()), reviewed=list(reviewed.values()), names=names)


ISSUE_FIELDS = "title url createdAt closedAt stateReason repository{nameWithOwner} milestone{title}"


def fetch_issues(cfg, year):
    """GitHub issues assigned to you and closed as completed, and ones you opened, as shared-shape Tickets (see compute.py)."""
    gh = cfg.get("github") or {}
    login = gh.get("login") or common.run_json(["gh", "api", "user"])["login"]
    ticket = lambda i: dict(source="GitHub Issues", key=i["url"], title=i["title"], type="Issue",
                            project=i["repository"]["nameWithOwner"].split("/")[-1], epic=(i.get("milestone") or {}).get("title"),
                            created=i["createdAt"], resolved=i.get("closedAt"))
    done, reported = [], []
    for org in gh.get("orgs") or [None]:
        scope = f"org:{org} " if org else ""
        for rng in common.month_ranges(year):
            # Closed as "not planned" is a decision, not work done, so only completed issues count.
            done += [ticket(i) for i in gh_search(f"{scope}is:issue assignee:{login} closed:{rng}", ISSUE_FIELDS, "Issue")
                     if i.get("stateReason") != "NOT_PLANNED"]
            reported += [ticket(i) for i in gh_search(f"{scope}is:issue author:{login} created:{rng}", ISSUE_FIELDS, "Issue")]
    print(f"  github issues: {len(done)} done, {len(reported)} you opened")
    return dict(source="GitHub Issues", tickets=common.tickets_from(done, reported), reported_available=True)
