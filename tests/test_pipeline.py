"""End-to-end checks: synthetic raw/ data in a temp folder, then compute.py and build.py as a person runs them."""
import json, subprocess, sys, tempfile, unittest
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


if __name__ == "__main__":
    unittest.main()
