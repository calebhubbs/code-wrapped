"""End-to-end checks: synthetic raw/ data in a temp folder, then compute.py and build.py as a person runs them."""
import json, re, subprocess, sys, tempfile, unittest, urllib.parse
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def pr(n, created, merged, add=10, dele=2, repo="acme/web"):
    return {"number": n, "title": f"feat(ui): change {n}", "state": "MERGED", "createdAt": created, "mergedAt": merged,
            "closedAt": merged, "url": f"https://github.com/{repo}/pull/{n}", "additions": add, "deletions": dele,
            "changedFiles": 1, "repository": {"nameWithOwner": repo}, "commits": {"totalCount": 1}, "author": {"login": "me"}}


GITHUB = {"login": "me", "names": {}, "reviewed": [],
          "prs": [pr(1, "2026-03-02T15:00:00Z", "2026-03-02T17:00:00Z"), pr(2, "2026-03-04T15:00:00Z", "2026-03-04T16:00:00Z")]}

CLAUDE = {"prompts": 3, "slash_commands": 0, "days": {"2026-03-02": 3}, "hours": {"15": 3}, "projects": [["web", 3]],
          "tokens": {"input_tokens": 5, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
          "models": [["claude-x", 1]], "model_tokens": [["claude-x", 10]],
          "days_tokens": {"2026-03-02": 4, "2026-03-03": 3, "2026-03-05": 3},
          "token_days": 3, "sessions": 1, "prompt_coverage_pct": 100}


def run(config, raw):
    """Write config.json and raw/*.json to a temp folder, run compute.py and build.py, return (stats, html)."""
    d = Path(tempfile.mkdtemp())
    (d / "raw").mkdir()
    (d / "config.json").write_text(json.dumps({"name": "Ada Lovelace", "year": 2026, "timezone": "UTC"} | config))
    for name, data in raw.items():
        (d / "raw" / f"{name}.json").write_text(json.dumps(data))
    for script in ("compute.py", "build.py"):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), "--dir", str(d)], capture_output=True, text=True)
        if done.returncode:
            raise AssertionError(f"{script} failed:\n{done.stderr[-2000:]}")
    return json.loads((d / "stats.json").read_text()), (d / "wrapped.html").read_text()


class AiTokensDoNotTouchWorkStats(unittest.TestCase):
    def test_active_days_come_from_work_not_token_logs(self):
        stats, _ = run({"github": {"orgs": []}, "claude": True}, {"github": GITHUB, "claude": CLAUDE})
        self.assertEqual(stats["time"]["active_days"], 2)  # Mar 2 and Mar 4 from the PRs, not the 3 token days


def mr(n, created, merged, add=None, dele=None, host="Azure DevOps"):
    """A merge request already in the shared shape new code hosts write."""
    return {"host": host, "repo": "web", "path": "acme/web", "title": f"Change {n}", "url": f"https://example.test/pr/{n}",
            "state": "merged", "created": created, "merged": merged, "add": add, "dele": dele, "files": None if add is None else 1, "commits": 1}


def ticket(key, source="Linear", type_="Bug"):
    return {"source": source, "key": key, "title": key, "type": type_, "project": "Platform", "epic": "Q1",
            "created": "2026-02-01T00:00:00Z", "resolved": "2026-02-05T00:00:00Z", "done": True, "reported_by_me": True}


JIRA_ISSUE = {"key": "WEB-1", "fields": {"summary": "x", "status": {"statusCategory": {"key": "done"}}, "issuetype": {"name": "Story"},
                                         "project": {"name": "Web"}, "created": "2026-02-01T10:00:00.000+0000",
                                         "resolutiondate": "2026-02-03T10:00:00.000+0000", "parent": None}}


class SharedShapes(unittest.TestCase):
    def test_host_without_line_counts_skips_size_slides(self):
        azure = {"host": "Azure DevOps", "activity": [],
                 "mrs": [mr(1, "2026-03-02T15:00:00Z", "2026-03-02T17:00:00Z"), mr(2, "2026-03-04T15:00:00Z", "2026-03-05T16:00:00Z")],
                 "reviews": [{"host": "Azure DevOps", "url": "https://example.test/pr/9", "title": "Theirs", "repo": "web",
                              "author": "bob", "name": "Bob Smith", "approved": True, "comments": 2, "when": "2026-03-03T15:00:00Z"}]}
        stats, html = run({"azure_devops": {"organization": "acme"}}, {"azure_devops": azure})
        self.assertEqual(stats["mrs"]["merged"], 2)
        self.assertEqual(stats["lines"]["measured_mrs"], 0)
        self.assertEqual(stats["reviews"]["humans"], 1)
        self.assertNotIn("How big is", html)
        self.assertNotIn("lines of code", html)

    def test_two_trackers_add_up(self):
        linear = {"source": "Linear", "tickets": [ticket("ENG-1"), ticket("ENG-2", type_="Story")], "reported_available": True}
        stats, html = run({"github": {"orgs": []}, "jira": {"site": "x"}, "linear": {}},
                          {"github": GITHUB, "jira": {"me": {}, "done": [JIRA_ISSUE], "reported": []}, "linear": linear})
        self.assertEqual(stats["tickets"]["resolved"], 3)
        self.assertEqual(stats["tickets"]["sources"], ["Jira", "Linear"])
        self.assertEqual(dict(stats["tickets"]["types"])["Story"], 2)
        self.assertIn("Tickets done", html)

    def test_one_tracker_names_its_board_and_hides_unknown_reported(self):
        asana = {"source": "Asana", "tickets": [ticket("T1", "Asana", "Task")], "reported_available": False}
        stats, html = run({"github": {"orgs": []}, "asana": {}}, {"github": GITHUB, "asana": asana})
        self.assertIsNone(stats["tickets"]["reported"])
        self.assertIn("On the Asana board", html)
        self.assertNotIn("You also wrote", html)


def prompts_only(n, day="2026-03-02"):
    return {"prompts": n, "prompt_days": {day: n}, "projects": [["web", n]], "tokens": {}, "models": [], "days": {}, "requests": 0}


class AiTools(unittest.TestCase):
    def test_prompts_add_up_across_tools(self):
        stats, html = run({"github": {"orgs": []}, "claude": True, "codex": True, "cursor": {}},
                          {"github": GITHUB, "claude": CLAUDE, "codex": prompts_only(4), "cursor": prompts_only(2, "2026-03-04")})
        self.assertEqual(stats["ai"]["prompts"], 9)
        self.assertEqual(stats["ai"]["tools"], [["Codex", 4], ["Claude Code", 3], ["Cursor", 2]])
        self.assertEqual(stats["ai"]["active_days"], 2)
        self.assertIn("You and your AI", html)
        self.assertIn("slash commands, not counted", html)

    def test_one_tool_is_named_and_has_no_slash_line(self):
        stats, html = run({"github": {"orgs": []}, "codex": True}, {"github": GITHUB, "codex": prompts_only(4)})
        self.assertIn("You and Codex", html)
        self.assertNotIn("slash commands, not counted", html)
        self.assertIsNone(stats["ai_tokens"])


class Sharing(unittest.TestCase):
    def test_summary_slide_carries_share_data_and_an_x_post(self):
        _, html = run({"github": {"orgs": []}, "claude": True}, {"github": GITHUB, "claude": CLAUDE})
        blob = re.search(r'<script type="application/json" id="share-data">(.*?)</script>', html, re.S)
        data = json.loads(blob.group(1))
        self.assertEqual((data["name"], data["year"]), ("Ada Lovelace", 2026))
        self.assertEqual(len(data["stats"]), 4)
        self.assertEqual(data["stats"][0], ["PRs merged", 2])
        self.assertTrue(data["status"])
        self.assertIn('id="share-img"', html)
        post = re.search(r'id="share-x"[^>]*href="https://x.com/intent/post\?text=([^"]+)"', html)
        text = urllib.parse.unquote(post.group(1))
        self.assertLessEqual(len(text), 270)
        self.assertIn("2 PRs merged", text)

    def test_share_data_cannot_close_its_script_tag(self):
        _, html = run({"name": "</script><b>x", "github": {"orgs": []}}, {"github": GITHUB})
        blob = re.search(r'<script type="application/json" id="share-data">(.*?)</script>', html, re.S)
        self.assertEqual(json.loads(blob.group(1))["name"], "</script><b>x")


class TopBar(unittest.TestCase):
    def test_mark_is_the_ring_logo(self):
        _, html = run({"github": {"orgs": []}}, {"github": GITHUB})
        mark = re.search(r'<span class="mark">(.*?)</span>', html, re.S).group(1)
        self.assertIn('<svg class="ring-logo"', mark)
        self.assertIn("2026 Wrapped", mark)
        self.assertNotIn('class="eq"', html)


if __name__ == "__main__":
    unittest.main()
