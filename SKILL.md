---
name: code-wrapped
description: Build a swipeable, animated "year in review" page of an engineer's work, in the style of a music streaming year-end recap — merge requests or pull requests merged, lines written, MR sizes, top repos, code reviews given, tickets done, working hours, AI prompts and tokens, and an engineering status, with a shareable story image. Use when someone asks for their wrapped, year in review, year in code, annual engineering recap or stats from GitHub, GitLab, Bitbucket, Azure DevOps, Jira, Linear, GitHub Issues, Asana, Shortcut, Claude Code, Codex, Cursor or OpenCode.
---

# Code Wrapped

Turns a year of someone's code host, ticket tracker and AI tool activity into
one self-contained HTML page: 20–26 full-screen slides with motion, ending in
a shareable summary card (story image, X post, copy) and a "receipts" slide
explaining every number.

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

At least one code host is required; the rest are optional, and a missing
source just drops its slides. Python 3.9+ is required (`python3 --version`).
Tokens are read from environment variables only. Never print, log or write
one anywhere; ask the person to `export` it themselves (suggest `! export NAME=...`).

**Code hosts**

| Source | Check | If missing |
|---|---|---|
| GitHub | `gh auth status` | `gh auth login` (the person runs it: suggest `! gh auth login`) |
| GitLab | `glab auth status` | `glab auth login` |
| Bitbucket Cloud | `BITBUCKET_API_TOKEN` is set | an Atlassian API token with Bitbucket read scopes (repositories, pull requests, users, workspaces) from https://id.atlassian.com/manage-profile/security/api-tokens |
| Bitbucket Server / Data Center | `BITBUCKET_SERVER_TOKEN` is set | Profile, Manage account, HTTP access tokens, read permission |
| Azure DevOps | `AZURE_DEVOPS_PAT` is set | User settings, Personal access tokens, scopes Code (Read) and Work Items (Read). Azure DevOps reports no line counts, so the size slides are left out when it's the only host |

**Ticket trackers** (several add up on one "Tickets done" slide)

| Source | Check | If missing |
|---|---|---|
| Jira Cloud | `acli jira auth status` shows their site, or `JIRA_API_TOKEN` is set | `acli jira auth login --web` (the person runs it), or a token from https://id.atlassian.com/manage-profile/security/api-tokens |
| Linear | `LINEAR_API_KEY` is set | Linear, Settings, Security & access, Personal API keys |
| GitHub Issues | `gh auth status` | as GitHub above |
| Azure Boards | `AZURE_DEVOPS_PAT` is set | as Azure DevOps above |
| Asana | `ASANA_TOKEN` is set | a personal access token from https://app.asana.com/0/my-apps. Asana can't list tickets you wrote on every plan, so that line is left out |
| Shortcut | `SHORTCUT_API_TOKEN` is set | Shortcut, Settings, API Tokens |

For Jira, prefer `acli` when it's already logged in: there's no token to
handle. If both are set, the token wins. With `acli`, each ticket is read one
at a time, so a few hundred tickets take a minute or two.

**AI tools** (prompts and tokens add up across tools)

| Source | Check | If missing |
|---|---|---|
| Claude Code | `~/.claude/history.jsonl` exists | nothing to do; slides are skipped |
| Codex CLI | `~/.codex/history.jsonl` exists (or `$CODEX_HOME`) | nothing to do |
| Cursor | `/Applications/Cursor.app` or `~/.cursor` exists | prompts come from its local database. For tokens the person exports them: https://cursor.com/dashboard, Usage (not Analytics: that export has no tokens), range = the whole year, Export CSV, saved in the working folder as `cursor-usage*.csv`. Without the export Cursor is still on the prompts slide |
| OpenCode | `~/.local/share/opencode/opencode.db` exists | nothing to do; it's left out of the token total |

## 3. Write config.json

Fill in what you can find yourself, then ask the person for the rest in **one**
round of questions:

- `name`: from `gh api user --jq .name` or `glab api user`; confirm the spelling.
- `timezone`: the system zone (`readlink /etc/localtime` on macOS/Linux) or the Jira profile's.
- `github.orgs`: which orgs count as work. Empty list = every repo they touched, personal included.
- `gitlab.groups`: group paths that count as work, e.g. `acme/web`. Set `gitlab.host` for self-hosted GitLab.
- `exclude`: words that drop matching repos, MR titles and Claude project folders (side projects, a repo they don't want shown).
- `jira.site` if they use Jira Cloud (`acli jira auth status` shows it), plus `jira.email` for the token method.
- Other code hosts: `bitbucket: {"workspaces": ["acme"], "email": "you@acme.com"}`,
  `bitbucket_server: {"url": "https://bitbucket.acme.com"}` (add `username` if they review but haven't opened PRs this year),
  `azure_devops: {"organization": "acme", "projects": ["Web"]}` (leave out `projects` for all of them).
- Other trackers: `linear: {}`, `github_issues: true` (uses `github.orgs`), `"boards": true` inside `azure_devops`,
  `asana: {}` (or `{"workspaces": ["Acme"]}`), `shortcut: {}`.
- `company` (optional) appears on the cover.
- `codex: true`, `cursor: true` and `opencode: true` add those tools to the prompts and token slides, next to Claude Code.
  `cursor.csv` takes another file name or glob; overlapping exports are fine, repeated rows count once.
  `cursor.db` points at a Cursor database somewhere other than the usual place.

Optional polish, usually after a first look at the page:

- `repo_labels`: rename a repo on the slides, e.g. `{"infrastructure": "web infra"}`.
- `aliases`: map a login to a real name, e.g. when a GitHub profile has no full name.
- `bots`: extra bot usernames to keep out of review counts.
- `jira.jql_extra`: an extra JQL clause, e.g. `project in (WEB, APP)`.

`config.example.json` is a typical GitHub, GitLab and Jira setup. Add only the
sections for sources the person uses: a configured source without its token stops
the fetch and says which variable to set.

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
- The summary slide has **Share image** (a 1080×1920 story picture for Instagram,
  Facebook, LinkedIn and the rest, through the phone's share sheet; on a computer it
  downloads), **Post on X**, and **Copy text** (the summary as plain text).
- Remind them the page shows teammates' names and MR titles before they share it.
- Claude token counts only include session logs still on disk. Claude Code deletes
  them after 30 days by default, so suggest adding `"cleanupPeriodDays": 400` to
  `~/.claude/settings.json` now, so next year's count covers the whole year.

## What's on the page

Cover · first push of the year · MRs merged · lines written · repos · top repos ·
#1 repo card · busiest month · MR size · biggest MR · smallest MR · time to merge ·
kinds of work · top features (scopes) · code review · who you reviewed most ·
deepest review · tickets done (every tracker added together) · top epics · working hours · active days ·
AI prompts and AI tokens (every tool added together) · engineering status · summary card with sharing · receipts.

The **engineering status** is the first of these whose rule the numbers meet,
checked in this order (rules are in `build.py`, `STATUSES`):

| Status | Rule |
|---|---|
| Force Multiplier | 40+ reviews and 1.5+ reviews per merge |
| Night Owl | 20%+ of activity after 9 PM |
| Two-Way Street | 40+ reviews and 0.75–1.5 reviews per merge |
| Shipping Machine | 250+ merged, or 100+ merged with under 0.75 reviews per merge |
| The Surgeon | 30+ merged and a median MR under 60 lines (needs line counts) |
| The Architect | a 10,000+ line MR, or a mean MR of 1,000+ lines (needs line counts) |
| The Explorer | 15+ repos |
| Early Bird | busiest hour at or before 8 AM |
| Steady Builder | everyone else |
