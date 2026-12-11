"""Source fetchers fed canned API responses (shaped from each vendor's docs) through a fake HTTP layer.

These catch parsing and counting bugs. They can't catch a live API behaving differently from its docs;
README lists which sources have only been checked this way.
"""
import json, os, sqlite3, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from sources import ai, asana, azure_devops, bitbucket, common, github, linear, shortcut  # noqa: E402


class FakeHttp:
    """Stands in for common.http_json: answers by the first matching URL fragment, records every call."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, headers=None, method="GET", body=None):
        self.calls.append((method, url, body))
        for fragment, answer in self.routes:
            if fragment in url:
                return answer(url, body) if callable(answer) else answer
        raise AssertionError(f"unexpected request: {method} {url}")


class Common(unittest.TestCase):
    def test_need_env_names_the_variable_and_where_to_get_it(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit) as stop:
                common.need_env("LINEAR_API_KEY", "Linear settings, API")
        self.assertIn("LINEAR_API_KEY", str(stop.exception))
        self.assertIn("Linear settings, API", str(stop.exception))

    def test_need_env_returns_the_value(self):
        with mock.patch.dict(os.environ, {"X_TOKEN": "abc"}):
            self.assertEqual(common.need_env("X_TOKEN", "anywhere"), "abc")

    def test_page_through_keeps_the_last_page(self):
        pages = {"p1": {"values": [1, 2], "next": "p2"}, "p2": {"values": [3], "next": None}}
        got = common.page_through("p1", lambda url: pages[url], lambda page: page["values"], lambda page: page["next"])
        self.assertEqual(got, [1, 2, 3])


def run_with(routes, env, fn, *args):
    """Call a fetcher with canned HTTP answers and the given environment; return (result, FakeHttp)."""
    fake = FakeHttp(routes)
    with mock.patch.object(common, "http_json", fake), mock.patch.dict(os.environ, env, clear=True):
        return fn(*args), fake


ME = "{me-uuid}"
BB_PR = lambda n, state, author=ME: {"id": n, "title": f"PR {n}", "state": state, "created_on": f"2026-03-0{n}T10:00:00+00:00",
                                       "updated_on": f"2026-03-0{n}T12:00:00+00:00", "links": {"html": {"href": f"https://bitbucket.org/acme/web/pull-requests/{n}"}},
                                       "destination": {"repository": {"full_name": "acme/web"}},
                                       "author": {"uuid": author, "display_name": "Bob Smith", "nickname": "bob"}}


class BitbucketCloud(unittest.TestCase):
    CFG = {"bitbucket": {"workspaces": ["acme"], "email": "ada@example.com"}}
    ROUTES = [
        ("/2.0/user", {"uuid": ME}),
        ("page=2", {"values": [BB_PR(2, "DECLINED")]}),
        ("/workspaces/acme/pullrequests/", {"values": [BB_PR(1, "MERGED")], "next": "https://api.bitbucket.org/2.0/x?page=2"}),
        ("/pullrequests/1/diffstat", {"values": [{"lines_added": 7, "lines_removed": 2}, {"lines_added": 3, "lines_removed": None}]}),
        ("/pullrequests/1/commits", {"values": [{}, {}]}),
        ("/pullrequests/1/activity", {"values": [{"comment": {}}, {"update": {"state": "MERGED", "date": "2026-03-01T15:00:00+00:00"}}]}),
        ("/repositories/acme?role=member", {"values": [{"full_name": "acme/web"}]}),
        ("/repositories/acme/web/pullrequests?", {"values": [
            BB_PR(5, "MERGED", "{bob}") | {"participants": [{"user": {"uuid": ME}, "approved": True, "participated_on": "2026-03-05T11:00:00+00:00"}]},
            BB_PR(6, "OPEN", "{bob}") | {"participants": [{"user": {"uuid": ME}, "approved": False, "participated_on": None}]},
            BB_PR(7, "OPEN") | {"participants": [{"user": {"uuid": ME}, "approved": True}]}]}),
        ("/pullrequests/5/comments", {"values": [{"user": {"uuid": ME}, "created_on": "2026-03-05T10:30:00+00:00"},
                                                 {"user": {"uuid": "{bob}"}, "created_on": "2026-03-05T10:00:00+00:00"}]}),
        ("/pullrequests/6/comments", {"values": []}),
    ]

    def test_authored_reviews_and_lines(self):
        got, _ = run_with(self.ROUTES, {"BITBUCKET_API_TOKEN": "t"}, bitbucket.fetch_cloud, self.CFG, 2026)
        self.assertEqual([(m["state"], m["add"], m["dele"], m["files"], m["commits"]) for m in got["mrs"]],
                         [("merged", 10, 2, 2, 2), ("closed", 0, 0, 0, 0)])
        self.assertEqual(got["mrs"][0]["merged"], "2026-03-01T15:00:00+00:00")
        self.assertEqual([(r["title"], r["approved"], r["comments"], r["when"]) for r in got["reviews"]],
                         [("PR 5", True, 1, "2026-03-05T10:30:00+00:00")])  # 6 was never acted on, 7 is your own

    def test_missing_token_names_it(self):
        with self.assertRaises(SystemExit) as stop:
            run_with([], {}, bitbucket.fetch_cloud, self.CFG, 2026)
        self.assertIn("BITBUCKET_API_TOKEN", str(stop.exception))


MS = lambda day, hour=10: int(__import__("datetime").datetime(2026, 3, day, hour, tzinfo=__import__("datetime").timezone.utc).timestamp() * 1000)
SRV_PR = lambda n, state, author="ada", reviewers=(): {
    "id": n, "title": f"PR {n}", "state": state, "createdDate": MS(n), "closedDate": MS(n, 15) if state != "OPEN" else None,
    "toRef": {"repository": {"slug": "web", "project": {"key": "ACME"}}}, "links": {"self": [{"href": f"https://bb.example.test/pr/{n}"}]},
    "author": {"user": {"name": author, "displayName": author.title()}}, "reviewers": list(reviewers)}


class BitbucketServer(unittest.TestCase):
    CFG = {"bitbucket_server": {"url": "https://bb.example.test/"}}
    ROUTES = [
        ("role=AUTHOR&state=ALL&limit=100&start=0", {"values": [SRV_PR(1, "MERGED")], "isLastPage": False, "nextPageStart": 1}),
        ("role=AUTHOR&state=ALL&limit=100&start=1", {"values": [SRV_PR(2, "DECLINED")], "isLastPage": True}),
        ("/pull-requests/1/diff", {"diffs": [{"hunks": [{"segments": [{"type": "ADDED", "lines": [{}, {}, {}]}, {"type": "REMOVED", "lines": [{}]},
                                                                      {"type": "CONTEXT", "lines": [{}]}]}]}, {"hunks": []}]}),
        ("/pull-requests/1/commits", {"values": [{}], "isLastPage": True}),
        ("role=REVIEWER", {"values": [SRV_PR(5, "MERGED", "bob", [{"user": {"name": "ada"}, "approved": True}]),
                                      SRV_PR(6, "OPEN", "bob", [{"user": {"name": "ada"}, "approved": False}])], "isLastPage": True}),
        ("/pull-requests/5/activities", {"values": [{"action": "COMMENTED", "user": {"name": "ada"}, "createdDate": MS(5, 11)},
                                                    {"action": "APPROVED", "user": {"name": "ada"}, "createdDate": MS(5, 12)}], "isLastPage": True}),
        ("/pull-requests/6/activities", {"values": [], "isLastPage": True}),
    ]

    def test_authored_reviews_and_lines(self):
        got, fake = run_with(self.ROUTES, {"BITBUCKET_SERVER_TOKEN": "t"}, bitbucket.fetch_server, self.CFG, 2026)
        self.assertEqual([(m["state"], m["add"], m["dele"], m["files"], m["commits"]) for m in got["mrs"]],
                         [("merged", 3, 1, 2, 1), ("closed", 0, 0, 0, 0)])
        self.assertEqual([(r["title"], r["approved"], r["comments"]) for r in got["reviews"]], [("PR 5", True, 1)])
        self.assertTrue(fake.calls[0][1].startswith("https://bb.example.test/rest/api/1.0/"))

    def test_missing_token_names_it(self):
        with self.assertRaises(SystemExit) as stop:
            run_with([], {}, bitbucket.fetch_server, self.CFG, 2026)
        self.assertIn("BITBUCKET_SERVER_TOKEN", str(stop.exception))


AZ_PR = lambda n, status, creator="me-id", reviewers=(): {
    "pullRequestId": n, "title": f"PR {n}", "status": status, "creationDate": f"2026-03-0{n}T10:00:00Z",
    "closedDate": f"2026-03-0{n}T15:00:00Z" if status != "active" else None,
    "repository": {"id": "repo-id", "name": "web", "project": {"name": "Acme Web"}},
    "createdBy": {"id": creator, "displayName": "Bob Smith", "uniqueName": "bob@example.test"}, "reviewers": list(reviewers)}


class AzureDevOps(unittest.TestCase):
    CFG = {"azure_devops": {"organization": "acme", "projects": ["Acme Web"]}}
    ROUTES = [
        ("/_apis/connectionData", {"authenticatedUser": {"id": "me-id"}}),
        ("creatorId=me-id&searchCriteria.status=all&$top=1&$skip=0", {"value": [AZ_PR(1, "completed")]}),
        ("creatorId=me-id&searchCriteria.status=all&$top=1&$skip=1", {"value": [AZ_PR(2, "abandoned")]}),
        ("creatorId=me-id&searchCriteria.status=all&$top=1&$skip=2", {"value": []}),
        ("reviewerId=me-id&searchCriteria.status=all&$top=1&$skip=0", {"value": [AZ_PR(5, "completed", "bob-id", [{"id": "me-id", "vote": 5}])]}),
        ("reviewerId=me-id&searchCriteria.status=all&$top=1&$skip=1", {"value": [AZ_PR(6, "active", "bob-id", [{"id": "me-id", "vote": 0}])]}),
        ("reviewerId=me-id&searchCriteria.status=all&$top=1&$skip=2", {"value": []}),
        ("/pullRequests/5/threads", {"value": [{"comments": [{"author": {"id": "me-id"}, "commentType": "text", "publishedDate": "2026-03-05T11:00:00Z"},
                                                             {"author": {"id": "me-id"}, "commentType": "system", "publishedDate": "2026-03-05T09:00:00Z"}]}]}),
        ("/pullRequests/6/threads", {"value": []}),
    ]

    def test_authored_reviews_and_null_lines(self):
        with mock.patch.object(azure_devops, "PAGE_SIZE", 1):
            got, _ = run_with(self.ROUTES, {"AZURE_DEVOPS_PAT": "t"}, azure_devops.fetch_repos, self.CFG, 2026)
        self.assertEqual([(m["state"], m["merged"], m["add"]) for m in got["mrs"]],
                         [("merged", "2026-03-01T15:00:00Z", None), ("closed", None, None)])
        self.assertEqual(got["mrs"][0]["url"], "https://dev.azure.com/acme/Acme%20Web/_git/web/pullrequest/1")
        self.assertEqual([(r["title"], r["approved"], r["comments"], r["when"]) for r in got["reviews"]],
                         [("PR 5", True, 1, "2026-03-05T11:00:00Z")])

    def test_missing_token_names_it(self):
        with self.assertRaises(SystemExit) as stop:
            run_with([], {}, azure_devops.fetch_repos, self.CFG, 2026)
        self.assertIn("AZURE_DEVOPS_PAT", str(stop.exception))


def done_and_reported(got):
    """{key: (done, reported_by_me)} for a tracker's tickets."""
    return {t["key"]: (t["done"], t["reported_by_me"]) for t in got["tickets"]}


def linear_issue(key, completed=None, label=None):
    return {"identifier": key, "title": f"Issue {key}", "createdAt": "2026-02-01T00:00:00Z", "completedAt": completed,
            "labels": {"nodes": [{"name": label}] if label else []}, "team": {"name": "Platform"}, "project": {"name": "Q1 Launch"}}


def linear_answer(url, body):
    q, after = body["query"], body["variables"].get("after")
    if "assignedIssues" in q:
        page = ({"nodes": [linear_issue("ENG-1", "2026-02-03T00:00:00Z", "Bug")], "pageInfo": {"hasNextPage": True, "endCursor": "c1"}}
                if after is None else {"nodes": [linear_issue("ENG-2", "2026-02-04T00:00:00Z")], "pageInfo": {"hasNextPage": False}})
        return {"data": {"viewer": {"assignedIssues": page}}}
    return {"data": {"viewer": {"createdIssues": {"nodes": [linear_issue("ENG-2"), linear_issue("ENG-9")], "pageInfo": {"hasNextPage": False}}}}}


class Linear(unittest.TestCase):
    def test_done_across_pages_and_reported_merged_by_key(self):
        got, fake = run_with([("api.linear.app/graphql", linear_answer)], {"LINEAR_API_KEY": "k"}, linear.fetch, {"linear": {}}, 2026)
        self.assertEqual(done_and_reported(got), {"ENG-1": (True, False), "ENG-2": (True, True), "ENG-9": (False, True)})
        eng1 = got["tickets"][0]
        self.assertEqual((eng1["type"], eng1["project"], eng1["epic"], eng1["resolved"]), ("Bug", "Platform", "Q1 Launch", "2026-02-03T00:00:00Z"))
        self.assertEqual(got["tickets"][1]["type"], "Issue")
        self.assertTrue(got["reported_available"])
        self.assertTrue(all(method == "POST" for method, _, _ in fake.calls))

    def test_missing_key_names_it(self):
        with self.assertRaises(SystemExit) as stop:
            run_with([], {}, linear.fetch, {"linear": {}}, 2026)
        self.assertIn("LINEAR_API_KEY", str(stop.exception))


def wi(n, closed=None, parent=None):
    return {"id": n, "fields": {"System.Title": f"Item {n}", "System.WorkItemType": "User Story", "System.TeamProject": "Acme Web",
                                "System.CreatedDate": "2026-02-01T00:00:00Z", "Microsoft.VSTS.Common.ClosedDate": closed,
                                **({"System.Parent": parent} if parent else {})}}


def wiql_answer(url, body):
    return {"workItems": [{"id": 1}, {"id": 2}]} if "AssignedTo" in body["query"] else {"workItems": [{"id": 2}, {"id": 3}]}


class AzureBoards(unittest.TestCase):
    ROUTES = [
        ("/_apis/wit/wiql", wiql_answer),
        ("workitems?ids=1&", {"value": [wi(1, "2026-02-03T00:00:00Z", parent=50)]}),
        ("workitems?ids=2&", {"value": [wi(2, "2026-02-04T00:00:00Z")]}),
        ("workitems?ids=3&", {"value": [wi(3)]}),
        ("workitems?ids=50&", {"value": [{"id": 50, "fields": {"System.Title": "Checkout epic"}}]}),
    ]

    def test_done_reported_and_parent_titles_in_chunks(self):
        with mock.patch.object(azure_devops, "CHUNK", 1):
            got, _ = run_with(self.ROUTES, {"AZURE_DEVOPS_PAT": "t"}, azure_devops.fetch_boards, {"azure_devops": {"organization": "acme", "boards": True}}, 2026)
        self.assertEqual(done_and_reported(got), {"1": (True, False), "2": (True, True), "3": (False, True)})
        one = got["tickets"][0]
        self.assertEqual((one["source"], one["type"], one["project"], one["epic"]), ("Azure Boards", "User Story", "Acme Web", "Checkout epic"))


class Asana(unittest.TestCase):
    ROUTES = [
        ("/users/me", {"data": {"gid": "u1", "workspaces": [{"gid": "w1", "name": "Acme"}]}}),
        ("offset=o2", {"data": [{"gid": "t3", "name": "Old", "completed": True, "completed_at": "2025-12-30T00:00:00Z", "created_at": "2025-12-01T00:00:00Z",
                                 "projects": [], "parent": None, "permalink_url": "u"}], "next_page": None}),
        ("/tasks?", {"data": [{"gid": "t1", "name": "Ship it", "completed": True, "completed_at": "2026-02-03T00:00:00Z", "created_at": "2026-02-01T00:00:00Z",
                               "projects": [{"name": "Launch"}], "parent": {"name": "Big rock"}, "permalink_url": "u"},
                              {"gid": "t2", "name": "Open", "completed": False, "completed_at": None, "created_at": "2026-02-01T00:00:00Z",
                               "projects": [], "parent": None, "permalink_url": "u"}],
                     "next_page": {"offset": "o2", "uri": "https://app.asana.com/api/1.0/tasks?offset=o2"}}),
    ]

    def test_only_tasks_completed_in_the_year_and_reported_unknown(self):
        got, _ = run_with(self.ROUTES, {"ASANA_TOKEN": "t"}, asana.fetch, {"asana": {}}, 2026)
        self.assertEqual(done_and_reported(got), {"t1": (True, False)})
        t = got["tickets"][0]
        self.assertEqual((t["type"], t["project"], t["epic"]), ("Task", "Launch", "Big rock"))
        self.assertIs(got["reported_available"], False)


def story(n, completed=None, epic=None, group=None):
    return {"id": n, "name": f"Story {n}", "story_type": "feature", "epic_id": epic, "group_id": group, "created_at": "2026-02-01T00:00:00Z",
            "completed_at": completed, "completed": completed is not None, "app_url": f"https://app.shortcut.com/s/{n}"}


class Shortcut(unittest.TestCase):
    ROUTES = [
        ("/member", {"id": "m1"}),
        ("/stories/search", lambda url, body: [story(1, "2026-02-03T00:00:00Z", epic=7, group="g1")] if "owner_id" in body else [story(1, "2026-02-03T00:00:00Z", epic=7, group="g1"), story(2)]),
        ("/epics", [{"id": 7, "name": "Onboarding"}]),
        ("/groups", [{"id": "g1", "name": "Growth"}]),
    ]

    def test_done_reported_epic_and_team_names(self):
        got, _ = run_with(self.ROUTES, {"SHORTCUT_API_TOKEN": "t"}, shortcut.fetch, {"shortcut": {}}, 2026)
        self.assertEqual(done_and_reported(got), {"1": (True, True), "2": (False, True)})
        one = got["tickets"][0]
        self.assertEqual((one["type"], one["project"], one["epic"]), ("feature", "Growth", "Onboarding"))


class GitHubIssues(unittest.TestCase):
    def test_closed_as_completed_counts_not_planned_does_not(self):
        def gh(cmd):
            q = next(a[2:] for a in cmd if a.startswith("q="))
            if "assignee:me" in q and "2026-02" in q:
                nodes = [{"number": 1, "title": "Done", "url": "https://github.com/acme/web/issues/1", "createdAt": "2026-01-20T00:00:00Z",
                          "closedAt": "2026-02-02T00:00:00Z", "stateReason": "COMPLETED", "repository": {"nameWithOwner": "acme/web"},
                          "milestone": {"title": "v2"}},
                         {"number": 2, "title": "Nope", "url": "https://github.com/acme/web/issues/2", "createdAt": "2026-01-20T00:00:00Z",
                          "closedAt": "2026-02-02T00:00:00Z", "stateReason": "NOT_PLANNED", "repository": {"nameWithOwner": "acme/web"}, "milestone": None}]
            else:
                nodes = []
            return {"data": {"search": {"nodes": nodes, "pageInfo": {"hasNextPage": False}}}}

        with mock.patch.object(common, "run_json", gh):
            got = github.fetch_issues({"github": {"orgs": ["acme"], "login": "me"}, "github_issues": True}, 2026)
        self.assertEqual(done_and_reported(got), {"https://github.com/acme/web/issues/1": (True, False)})
        t = got["tickets"][0]
        self.assertEqual((t["source"], t["type"], t["project"], t["epic"]), ("GitHub Issues", "Issue", "web", "v2"))


def jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def secs(day, hour=15):
    return int(datetime(2026, 3, day, hour, tzinfo=timezone.utc).timestamp())


def token_event(ts, inp, cached, out):
    return {"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {
        "input_tokens": inp, "cached_input_tokens": cached, "output_tokens": out, "reasoning_output_tokens": 1, "total_tokens": inp + out}}}}


class Codex(unittest.TestCase):
    def test_prompts_skip_slash_commands_and_last_token_count_wins(self):
        home = Path(tempfile.mkdtemp())
        jsonl(home / "history.jsonl", [{"session_id": "s1", "ts": secs(2), "text": "fix the build"},
                                       {"session_id": "s1", "ts": secs(2, 16), "text": "/review"},
                                       {"session_id": "s2", "ts": secs(4), "text": "add a test"},
                                       {"session_id": "s0", "ts": secs(4) - 400 * 86400, "text": "last year"}])
        jsonl(home / "sessions/2026/03/02/rollout-a.jsonl", [
            {"timestamp": "2026-03-02T15:00:00Z", "type": "session_meta", "payload": {"id": "s1", "cwd": "/code/web"}},
            {"timestamp": "2026-03-02T15:00:01Z", "type": "turn_context", "payload": {"model": "gpt-5"}},
            token_event("2026-03-02T15:01:00Z", 100, 60, 10), {"timestamp": "2026-03-02T15:01:30Z", "type": "event_msg", "payload": {"type": "token_count", "info": None}},
            token_event("2026-03-02T15:02:00Z", 300, 200, 30)])
        jsonl(home / "sessions/2026/03/04/rollout-b.jsonl", [
            {"timestamp": "2026-03-04T15:00:00Z", "type": "session_meta", "payload": {"id": "s2", "cwd": "/code/api"}},
            {"timestamp": "2026-03-04T15:00:01Z", "type": "turn_context", "payload": {"model": "gpt-5"}},
            token_event("2026-03-04T15:02:00Z", 50, 0, 5)])
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(home)}):
            got = ai.fetch_codex({"codex": True}, 2026, timezone.utc)
        self.assertEqual(got["prompts"], 2)
        self.assertEqual(got["prompt_days"], {"2026-03-02": 1, "2026-03-04": 1})
        self.assertEqual(sorted(map(list, got["projects"])), [["api", 1], ["web", 1]])
        self.assertEqual(got["tokens"], {"input": 100 + 50, "cache_read": 200, "output": 35, "cache_write": 0})
        self.assertEqual(list(map(list, got["models"])), [["gpt-5", 385]])

    def test_no_codex_folder_skips(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": "/nonexistent/codex"}):
            self.assertIsNone(ai.fetch_codex({"codex": True}, 2026, timezone.utc))


def cursor_db(rows):
    path = Path(tempfile.mkdtemp()) / "state.vscdb"
    con = sqlite3.connect(path)
    con.execute("create table cursorDiskKV (key text unique on conflict replace, value blob)")
    con.executemany("insert into cursorDiskKV values (?, ?)", [(k, json.dumps(v) if v is not None else None) for k, v in rows])
    con.commit()
    con.close()
    return path


class CursorPrompts(unittest.TestCase):
    def test_user_messages_dated_by_their_conversation_without_a_usage_export(self):
        ms = lambda day: secs(day) * 1000
        db = cursor_db([("composerData:c1", {"createdAt": ms(2)}), ("composerData:c2", {"createdAt": ms(5) - 400 * 86400000}),
                        ("bubbleId:c1:b1", {"type": 1}), ("bubbleId:c1:b2", {"type": 2}), ("bubbleId:c1:b3", {"type": 1}),
                        ("bubbleId:c2:b1", {"type": 1}), ("bubbleId:c9:b1", None)])
        got = ai.fetch_cursor({"cursor": {"db": str(db)}}, 2026, timezone.utc, Path(tempfile.mkdtemp()))
        self.assertEqual((got["prompts"], got["prompt_days"]), (2, {"2026-03-02": 2}))
        self.assertEqual(got["tokens"], {})  # no export: Cursor is left out of the token slide

    def test_no_database_and_no_export_says_where_to_get_one(self):
        with self.assertRaises(SystemExit) as stop:
            ai.fetch_cursor({"cursor": {"db": "/nonexistent.vscdb"}}, 2026, timezone.utc, Path(tempfile.mkdtemp()))
        self.assertIn("cursor.com/dashboard", str(stop.exception))


if __name__ == "__main__":
    unittest.main()
