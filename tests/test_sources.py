"""Source fetchers fed canned API responses (shaped from each vendor's docs) through a fake HTTP layer.

These catch parsing and counting bugs. They can't catch a live API behaving differently from its docs;
README lists which sources have only been checked this way.
"""
import os, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from sources import common  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
