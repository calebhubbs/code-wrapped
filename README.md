# Code Wrapped

Your year in code as a swipeable, animated story: merge requests merged, lines
written, your biggest and smallest MRs, top repos, the code reviews you gave,
Jira tickets closed, your working hours, how much you used Claude Code, the AI tokens you burned across Claude Code, Cursor and OpenCode, and
an engineering status. It ends with a shareable summary card and a receipts
slide that explains where every number comes from.

It's a skill for Claude Code (or any coding agent that can read a `SKILL.md`),
but the scripts run fine by hand too.

## Install

```bash
git clone https://github.com/calebhubbs/code-wrapped ~/.claude/skills/code-wrapped
```

Then ask Claude: **"make my code wrapped for this year"**. It checks which
sources you're logged into, asks a few questions (which orgs count as work,
anything to leave out), pulls the data, builds the page and checks it.

## Run it by hand

You need Python 3.9+ and at least one of:

- **GitHub**: the [`gh`](https://cli.github.com) CLI, logged in
- **GitLab**: the [`glab`](https://gitlab.com/gitlab-org/cli) CLI, logged in (gitlab.com or self-hosted)

Optional:

- **Jira Cloud**: the [`acli`](https://developer.atlassian.com/cloud/acli/guides/install-acli/) CLI logged in to your site (`acli jira auth login --web`), or `export JIRA_API_TOKEN=...` ([create one](https://id.atlassian.com/manage-profile/security/api-tokens)). The token is used if both are set.
- **Claude Code**: read from `~/.claude` on your machine; nothing is uploaded
- **OpenCode**: read from its local database; nothing is uploaded
- **Cursor**: Cursor keeps no token counts on your machine, so export them from
  [cursor.com/dashboard](https://cursor.com/dashboard) (the Usage tab, not Analytics; whole year; Export CSV) and save the file in your working folder as `cursor-usage.csv`

```bash
mkdir ~/code-wrapped-2026 && cd ~/code-wrapped-2026
cp ~/.claude/skills/code-wrapped/config.example.json config.json   # then edit it
python3 ~/.claude/skills/code-wrapped/scripts/fetch.py
python3 ~/.claude/skills/code-wrapped/scripts/compute.py
python3 ~/.claude/skills/code-wrapped/scripts/build.py
open wrapped.html
```

`SKILL.md` documents every config key.

## How the numbers work

- Scripts only read from APIs. Nothing is posted, commented or changed anywhere.
- `compute.py` runs self-checks (for example, monthly merges must add up to the
  total) and refuses to write `stats.json` if one fails.
- The last slide of the page lists every definition: what counts as a review,
  how MR size is measured, which repos are in scope.
- Claude Code token totals only cover session logs still on your disk. Claude Code
  deletes them after 30 days by default. Set `"cleanupPeriodDays": 400` in
  `~/.claude/settings.json` to keep a full year.

## Privacy

`raw/` and `wrapped.html` include teammates' names and MR titles from your
company's repos. They stay on your machine unless you share them. Look over
the page before you post it anywhere.

## Credits

Visual style inspired by music-streaming year-end recaps. Not affiliated with
or endorsed by Spotify, GitHub, GitLab, Atlassian or Anthropic.

MIT licensed.
