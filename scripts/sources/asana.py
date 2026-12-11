"""Asana tasks assigned to you and completed in the year, as shared-shape Tickets (see compute.py).

Asana can't search by creator on every plan, so "tickets you wrote" is left out (reported_available is false).
"""
import urllib.parse

from sources import common

API = "https://app.asana.com/api/1.0"
FIELDS = "name,completed,completed_at,created_at,projects.name,parent.name,permalink_url"


def fetch(cfg, year):
    token = common.need_env("ASANA_TOKEN", "a personal access token from the Asana developer console")
    get = lambda url: common.http_json(url, {"Authorization": f"Bearer {token}"})
    me = get(f"{API}/users/me")["data"]
    wanted = (cfg.get("asana") or {}).get("workspaces")
    done = []
    for ws in me["workspaces"]:
        if wanted and ws["name"] not in wanted and ws["gid"] not in wanted:
            continue
        # completed_since also returns every task that's still open, so finished-in-the-year is picked out here.
        first = f"{API}/tasks?" + urllib.parse.urlencode(dict(assignee="me", workspace=ws["gid"], completed_since=f"{year}-01-01T00:00:00Z",
                                                                opt_fields=FIELDS, limit=100))
        tasks = common.page_through(first, get, lambda page: page["data"], lambda page: (page.get("next_page") or {}).get("uri"))
        done += [dict(source="Asana", key=t["gid"], title=t["name"], type="Task",
                      project=(t.get("projects") or [{"name": "No project"}])[0]["name"], epic=(t.get("parent") or {}).get("name"),
                      created=t["created_at"], resolved=t["completed_at"])
                 for t in tasks if t.get("completed") and (t.get("completed_at") or "")[:4] == str(year)]
    print(f"  asana: {len(done)} done")
    return dict(source="Asana", tickets=common.tickets_from(done, []), reported_available=False)
