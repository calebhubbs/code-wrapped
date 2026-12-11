"""GitHub pull requests you authored and reviewed, through the gh CLI."""
from sources import common


PR_FIELDS = ("number title state createdAt mergedAt closedAt url additions deletions changedFiles "
             "repository{nameWithOwner} commits{totalCount} author{login}")


def gh_search(query, fields):
    gql = ("query($q:String!,$after:String){ search(query:$q, type:ISSUE, first:50, after:$after){ "
           "pageInfo{hasNextPage endCursor} nodes{ ... on PullRequest { %s } } } }" % fields)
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
