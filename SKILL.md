---
name: code-wrapped
description: Build a swipeable, animated "year in review" page of an engineer's work, in the style of a music streaming year-end recap — merge requests or pull requests merged, lines written, MR sizes, top repos, code reviews given, Jira tickets, working hours, Claude Code prompts, AI tokens across Claude Code, Cursor and OpenCode, and an engineering status. Use when someone asks for their wrapped, year in review, year in code, annual engineering recap or stats from GitHub, GitLab, Jira, Claude Code, Cursor or OpenCode.
---

# Code Wrapped

Turns a year of someone's GitHub, GitLab, Jira and Claude Code activity into
one self-contained HTML page: 20–26 full-screen slides with motion, ending in
a shareable summary card and a "receipts" slide explaining every number.

The scripts do all the counting and all the rendering, so every person gets
the same experience and the numbers are reproducible. Your job is to set up
`config.json`, run the three scripts, check the result, and hand it over.
**Don't hand-write slides or edit numbers.** If something is wrong for this
person, fix it in config. If it's wrong for everyone, fix the script.

## 1. Pick a working folder

Use a folder outside this skill, such as `~/code-wrapped-<year>`. It will
hold `config.json`, `raw/` (API dumps with teammates' names and MR titles:
private) and the finished `wrapped.html`. Never write data into the skill folder.

## 2. Check the sources

At least one of GitHub or GitLab is required; the rest are optional, and a
missing source just drops its slides.

| Source | Check | If missing |
|---|---|---|
| Python 3.9+ | `python3 --version` | required |
| GitHub | `gh auth status` | `gh auth login` (the person runs it: suggest `! gh auth login`) |
| GitLab | `glab auth status` | `glab auth login` |
| Jira Cloud | `acli jira auth status` shows their site, or `JIRA_API_TOKEN` is set | `acli jira auth login --web` (the person runs it), or a token from https://id.atlassian.com/manage-profile/security/api-tokens |
| Claude Code | `~/.claude/history.jsonl` exists | nothing to do; slides are skipped |
| OpenCode | `~/.local/share/opencode/opencode.db` exists | nothing to do; it's left out of the token total |
| Cursor | `/Applications/Cursor.app` or `~/.cursor` exists | Cursor keeps no token counts on disk. The person exports them: https://cursor.com/dashboard, Usage (not Analytics: that export has no tokens), range = the whole year, Export CSV, saved in the working folder as `cursor-usage*.csv` |

Prefer `acli` when it's already logged in: there's no token to handle. If both
are set, the token wins. With `acli`, each ticket is read one at a time, so a
few hundred tickets take a minute or two. Never print, log or write the Jira
token anywhere. It's read from the environment only.

## 3. Write config.json

Fill in what you can find yourself, then ask the person for the rest in **one**
round of questions:

- `name`: from `gh api user --jq .name` or `glab api user`; confirm the spelling.
- `timezone`: the system zone (`readlink /etc/localtime` on macOS/Linux) or the Jira profile's.
- `github.orgs`: which orgs count as work. Empty list = every repo they touched, personal included.
- `gitlab.groups`: group paths that count as work, e.g. `acme/web`. Set `gitlab.host` for self-hosted GitLab.
- `exclude`: words that drop matching repos, MR titles and Claude project folders (side projects, a repo they don't want shown).
- `jira.site` if they use Jira Cloud (`acli jira auth status` shows it), plus `jira.email` for the token method.
- `company` (optional) appears on the cover.
- `opencode: true` and `cursor: true` add those agents' tokens to the token slide, next to Claude Code's.
  `cursor.csv` takes another file name or glob; overlapping exports are fine, repeated rows count once.

Optional polish, usually after a first look at the page:

- `repo_labels`: rename a repo on the slides, e.g. `{"infrastructure": "web infra"}`.
- `aliases`: map a login to a real name, e.g. when a GitHub profile has no full name.
- `bots`: extra bot usernames to keep out of review counts.
- `jira.jql_extra`: an extra JQL clause, e.g. `project in (WEB, APP)`.

See `config.example.json` for every key.

## 4. Run it

From the working folder (`SKILL` = this skill's folder):

```bash
python3 SKILL/scripts/fetch.py      # minutes: thousands of API reads. Re-run one source with --only gitlab
python3 SKILL/scripts/compute.py    # writes stats.json; stops on any failed self-check
python3 SKILL/scripts/build.py      # writes wrapped.html
```

Every call is a read; nothing is posted anywhere. If a script stops with an
error, it says what to fix: do that and re-run. Don't patch around it.

## 5. Check it before you hand it over

1. Read `stats.json` and sanity-check the headline numbers with the person
   ("312 merged — does that sound right?"). Spot-check one number against the
   source directly, e.g. `gh search prs --author @me --merged --created 2026-01-01..2026-12-31 --limit 1000 --json url | jq length`.
2. Run `SKILL/scripts/screens.sh` (needs Chrome or Chromium) and look at every
   `qa/slide-NN.png` (the slide is the left 390px). Look for text running off the
   slide, overlapping or clipped headings, and empty lists.
3. A layout problem with this person's data (a very long repo name, say) is a
   script bug: fix it in `build.py` or `template.html` so it's fixed for everyone.

## 6. Hand it over

- Open `wrapped.html` in their browser. It works offline, on a phone, by tapping or swiping, and with the arrow keys.
- If you can publish pages (for example as a Claude artifact), offer to. It starts private.
- Remind them the page shows teammates' names and MR titles before they share it.
- Claude token counts only include session logs still on disk. Claude Code deletes
  them after 30 days by default, so suggest adding `"cleanupPeriodDays": 400` to
  `~/.claude/settings.json` now, so next year's count covers the whole year.

## What's on the page

Cover · first push of the year · MRs merged · lines written · repos · top repos ·
#1 repo card · busiest month · MR size · biggest MR · smallest MR · time to merge ·
kinds of work · top features (scopes) · code review · who you reviewed most ·
deepest review · Jira tickets · top epics · working hours · active days ·
Claude prompts · AI tokens (every agent added together) · engineering status · summary card · receipts.

The **engineering status** is the first of these whose rule the numbers meet,
checked in this order (rules are in `build.py`, `STATUSES`):

| Status | Rule |
|---|---|
| Force Multiplier | 40+ reviews and 1.5+ reviews per merge |
| Night Owl | 20%+ of activity after 9 PM |
| Two-Way Street | 40+ reviews and 0.75–1.5 reviews per merge |
| Shipping Machine | 250+ merged, or 100+ merged with under 0.75 reviews per merge |
| The Surgeon | 30+ merged and a median MR under 60 lines |
| The Architect | a 10,000+ line MR, or a mean MR of 1,000+ lines |
| The Explorer | 15+ repos |
| Early Bird | busiest hour at or before 8 AM |
| Steady Builder | everyone else |
