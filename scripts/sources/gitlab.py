"""GitLab merge requests, activity events and teammates' MRs you reviewed, through the glab CLI."""
import sys
from concurrent.futures import ThreadPoolExecutor

from sources import common


MR_FIELDS = ("iid title state createdAt mergedAt closedAt webUrl draft sourceBranch project{fullPath} "
             "diffStatsSummary{additions deletions fileCount} commitCount")


def fetch_gitlab(cfg, year):
    host = cfg["gitlab"].get("host") or "gitlab.com"
    glab = lambda path, paginate=False: common.run_json(["glab", "api", "--hostname", host] + (["--paginate"] if paginate else []) + [path])
    graphql = lambda q, **v: common.run_json(["glab", "api", "--hostname", host, "graphql", "-f", "query=" + q]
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
