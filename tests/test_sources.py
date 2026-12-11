"""Source fetchers fed canned API responses (shaped from each vendor's docs) through a fake HTTP layer.

These catch parsing and counting bugs. They can't catch a live API behaving differently from its docs;
README lists which sources have only been checked this way.
"""
import os, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from sources import azure_devops, bitbucket, common  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
