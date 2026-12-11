"""Fetch one year of your engineering activity into raw/, one JSON file per source.

Reads config.json in the working folder (see config.example.json). Every source
is optional: a source without a config section is skipped, and its slides are
left out of the page.

  github  the gh CLI, logged in (gh auth status)
  gitlab  the glab CLI, logged in (glab auth status)
  jira      jira.site in config, plus either JIRA_API_TOKEN (and jira.email) or the acli CLI logged in to that site
  claude    Claude Code's own files under ~/.claude (or $CLAUDE_CONFIG_DIR); nothing leaves the machine
  opencode  OpenCode's local database (~/.local/share/opencode/opencode.db); token counts only
  cursor    Cursor's usage export (cursor-usage*.csv in this folder); Cursor keeps no token counts on disk

Usage: python3 fetch.py [--dir FOLDER] [--only github,gitlab,jira,claude,opencode,cursor]
Nothing here writes to any service: every call is a read.
"""
import argparse, json, sys
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's own folder off the path
from sources import ai, asana, azure_devops, bitbucket, github, gitlab, jira, linear, shortcut  # noqa: E402

fetch_github, fetch_gitlab, fetch_jira = github.fetch_github, gitlab.fetch_gitlab, jira.fetch_jira
fetch_claude, fetch_opencode, fetch_cursor = ai.fetch_claude, ai.fetch_opencode, ai.fetch_cursor


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".", help="folder holding config.json (default: here)")
    ap.add_argument("--only", help="comma-separated sources to fetch, e.g. jira,claude")
    a = ap.parse_args()
    root = Path(a.dir)
    cfg = json.load(open(root / "config.json"))
    year, tz = int(cfg.get("year") or date.today().year), ZoneInfo(cfg.get("timezone") or "UTC")
    (root / "raw").mkdir(exist_ok=True)
    steps = {"github": lambda: fetch_github(cfg, year), "gitlab": lambda: fetch_gitlab(cfg, year),
             "bitbucket": lambda: bitbucket.fetch_cloud(cfg, year), "bitbucket_server": lambda: bitbucket.fetch_server(cfg, year),
             "azure_devops": lambda: azure_devops.fetch_repos(cfg, year),
             "jira": lambda: fetch_jira(cfg, year), "linear": lambda: linear.fetch(cfg, year),
             "github_issues": lambda: github.fetch_issues(cfg, year), "azure_boards": lambda: azure_devops.fetch_boards(cfg, year),
             "asana": lambda: asana.fetch(cfg, year), "shortcut": lambda: shortcut.fetch(cfg, year),
             "claude": lambda: fetch_claude(cfg, year, tz),
             "opencode": lambda: fetch_opencode(cfg, year, tz), "cursor": lambda: fetch_cursor(cfg, year, tz, root),
             "codex": lambda: ai.fetch_codex(cfg, year, tz)}
    wanted = set(a.only.split(",")) if a.only else set(steps)
    for name, step in steps.items():
        # Azure Boards rides on the azure_devops section (same token), so it's switched on there; same rule as compute.turned_on.
        enabled = (cfg.get("azure_devops") or {}).get("boards") if name == "azure_boards" else cfg.get(name) not in (None, False)
        if name not in wanted or not enabled:
            continue
        print(f"Fetching {name}…")
        data = step()
        if data is not None:
            json.dump(data, open(root / "raw" / f"{name}.json", "w"))
    print("Done. Next: python3 compute.py")


if __name__ == "__main__":
    main()
