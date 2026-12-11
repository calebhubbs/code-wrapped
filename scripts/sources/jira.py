"""Jira Cloud tickets, through an API token or the acli login."""
import base64, json, os, shutil, subprocess, sys, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

from sources import common


JIRA_FIELDS = "summary,status,issuetype,project,created,resolutiondate,assignee,reporter,parent"


def jira_queries(j, year):
    extra = f" AND ({j['jql_extra']})" if j.get("jql_extra") else ""
    window = lambda field: f'{field} >= "{year}-01-01" AND {field} < "{year + 1}-01-01"'
    return (f"assignee = currentUser() AND {window('resolutiondate')}{extra}",
            f"reporter = currentUser() AND {window('created')}{extra}")


def fetch_jira_acli(j, year):
    """No token: use the Atlassian CLI's own login. Its search only returns a few fields, so each ticket is re-read with view."""
    def search(jql):
        keys = [i["key"] for i in common.run_json(["acli", "jira", "workitem", "search", "--jql", jql, "--paginate", "--json"]) or []]
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(lambda k: common.run_json(["acli", "jira", "workitem", "view", k, "--fields", JIRA_FIELDS, "--json"]), keys))
    done_q, reported_q = jira_queries(j, year)
    done, reported = search(done_q), search(reported_q)
    print(f"  jira (acli): {len(done)} resolved and assigned to you, {len(reported)} you reported")
    return dict(done=done, reported=reported)


def fetch_jira(cfg, year):
    j = cfg["jira"]
    token = os.environ.get("JIRA_API_TOKEN")
    if not token:
        status = subprocess.run(["acli", "jira", "auth", "status"], capture_output=True, text=True) if shutil.which("acli") else None
        site = j["site"].removeprefix("https://").rstrip("/")
        if status and status.returncode == 0 and site in status.stdout:
            return fetch_jira_acli(j, year)
        sys.exit(f"Log in to {site} with the Atlassian CLI (acli jira auth login --web), or set JIRA_API_TOKEN "
                 "(create one at https://id.atlassian.com/manage-profile/security/api-tokens), "
                 "or remove the jira section from config.json.")
    auth = "Basic " + base64.b64encode(f"{j['email']}:{token}".encode()).decode()
    site = j["site"].removeprefix("https://").rstrip("/")

    def get(path, **params):
        url = f"https://{site}/rest/api/3/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={"Authorization": auth, "Accept": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req))
        except urllib.error.HTTPError as e:
            sys.exit(f"Jira said {e.code} for {path}: {e.read()[:300]!r}\nCheck jira.site, jira.email and JIRA_API_TOKEN.")

    def search(jql):
        out, token_ = [], None
        while True:
            params = dict(jql=jql, fields=JIRA_FIELDS, maxResults=100) | ({"nextPageToken": token_} if token_ else {})
            d = get("search/jql", **params)
            out += d["issues"]
            token_ = d.get("nextPageToken")
            if not token_ or d.get("isLast"):
                return out
    done_q, reported_q = jira_queries(j, year)
    done, reported = search(done_q), search(reported_q)
    print(f"  jira: {len(done)} resolved and assigned to you, {len(reported)} you reported")
    return dict(me=get("myself"), done=done, reported=reported)
