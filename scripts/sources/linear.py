"""Linear issues assigned to you and finished, and issues you wrote, as shared-shape Tickets (see compute.py)."""
from sources import common

URL = "https://api.linear.app/graphql"
FIELDS = "identifier title createdAt completedAt labels(first: 1) { nodes { name } } team { name } project { name }"


def fetch(cfg, year):
    key = common.need_env("LINEAR_API_KEY", "a personal API key from Linear, Settings, Security & access")
    span = f'gte: "{year}-01-01T00:00:00Z", lt: "{year + 1}-01-01T00:00:00Z"'

    def issues(connection, date_field):
        query = (f"query($after: String) {{ viewer {{ {connection}(first: 100, after: $after, filter: {{ {date_field}: {{ {span} }} }}) "
                 f"{{ pageInfo {{ hasNextPage endCursor }} nodes {{ {FIELDS} }} }} }} }}")
        out, after = [], None
        while True:
            answer = common.http_json(URL, {"Authorization": key}, "POST", {"query": query, "variables": {"after": after}})
            if answer.get("errors"):
                raise SystemExit(f"Linear said: {answer['errors'][0].get('message')}. Check LINEAR_API_KEY.")
            page = answer["data"]["viewer"][connection]
            out += page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                return out
            after = page["pageInfo"]["endCursor"]

    ticket = lambda i: dict(source="Linear", key=i["identifier"], title=i["title"],
                            type=(i["labels"]["nodes"] or [{"name": "Issue"}])[0]["name"], project=(i.get("team") or {}).get("name"),
                            epic=(i.get("project") or {}).get("name"), created=i["createdAt"], resolved=i.get("completedAt"))
    done, reported = issues("assignedIssues", "completedAt"), issues("createdIssues", "createdAt")
    print(f"  linear: {len(done)} done, {len(reported)} you wrote")
    return dict(source="Linear", tickets=common.tickets_from([ticket(i) for i in done], [ticket(i) for i in reported]), reported_available=True)
