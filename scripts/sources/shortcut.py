"""Shortcut stories you own and finished, and stories you requested, as shared-shape Tickets (see compute.py)."""
from sources import common

API = "https://api.app.shortcut.com/api/v3"


def fetch(cfg, year):
    token = common.need_env("SHORTCUT_API_TOKEN", "an API token from Shortcut, Settings, API Tokens")
    call = lambda path, body=None: common.http_json(f"{API}{path}", {"Shortcut-Token": token}, "POST" if body else "GET", body)
    me = call("/member")["id"]
    start, end = f"{year}-01-01T00:00:00Z", f"{year + 1}-01-01T00:00:00Z"
    # shortcut: /stories/search returns up to 1,000 stories per query; split the year if someone closes more than that.
    done = [s for s in call("/stories/search", {"owner_id": me, "completed_at_start": start, "completed_at_end": end}) if s.get("completed")]
    reported = call("/stories/search", {"requested_by_id": me, "created_at_start": start, "created_at_end": end})
    epics = {e["id"]: e["name"] for e in call("/epics")}
    teams = {g["id"]: g["name"] for g in call("/groups")}
    ticket = lambda s: dict(source="Shortcut", key=str(s["id"]), title=s["name"], type=s["story_type"],
                            project=teams.get(s.get("group_id"), "Stories"), epic=epics.get(s.get("epic_id")),
                            created=s["created_at"], resolved=s.get("completed_at"))
    print(f"  shortcut: {len(done)} done, {len(reported)} you requested")
    return dict(source="Shortcut", tickets=common.tickets_from([ticket(s) for s in done], [ticket(s) for s in reported]), reported_available=True)
