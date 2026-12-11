# Code Wrapped

![Code Wrapped: your year in code as a swipeable, animated story](docs/social-preview.png)

Your year in code as a swipeable, animated story: merge requests merged, lines
written, your biggest and smallest MRs, top repos, the code reviews you gave,
tickets closed, your working hours, the prompts you typed and the AI tokens you
burned across Claude Code, Codex, Cursor and OpenCode, and an engineering status.
It ends with a summary card you can share as a story image or an X post, and a
receipts slide that explains where every number comes from.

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

You need Python 3.9+ (no packages to install) and at least one code host:

- **GitHub**: the [`gh`](https://cli.github.com) CLI, logged in
- **GitLab**: the [`glab`](https://gitlab.com/gitlab-org/cli) CLI, logged in (gitlab.com or self-hosted)
- **Bitbucket Cloud**: `export BITBUCKET_API_TOKEN=...`, an [Atlassian API token](https://id.atlassian.com/manage-profile/security/api-tokens) with Bitbucket read scopes
- **Bitbucket Server / Data Center**: `export BITBUCKET_SERVER_TOKEN=...`, an HTTP access token
- **Azure DevOps**: `export AZURE_DEVOPS_PAT=...`, a personal access token with Code (Read) and Work Items (Read)

Optional ticket trackers (several add up):

- **Jira Cloud**: the [`acli`](https://developer.atlassian.com/cloud/acli/guides/install-acli/) CLI logged in to your site (`acli jira auth login --web`), or `export JIRA_API_TOKEN=...` ([create one](https://id.atlassian.com/manage-profile/security/api-tokens)). The token is used if both are set.
- **Linear** (`LINEAR_API_KEY`), **GitHub Issues** (your `gh` login), **Azure Boards** (`AZURE_DEVOPS_PAT`),
  **Asana** (`ASANA_TOKEN`), **Shortcut** (`SHORTCUT_API_TOKEN`)

Optional AI tools, all read from files on your machine; nothing is uploaded:

- **Claude Code** (`~/.claude`), **Codex CLI** (`~/.codex`), **OpenCode** (its local database)
- **Cursor**: prompts from its local database. Cursor keeps no full token counts on your machine, so for tokens export them from
  [cursor.com/dashboard](https://cursor.com/dashboard) (the Usage tab, not Analytics; whole year; Export CSV) and save the file in your working folder as `cursor-usage.csv`

**Checked against real accounts:** GitHub, GitLab, Jira, GitHub Issues, Claude Code, Codex, Cursor, OpenCode.
**Checked only with sample responses shaped from each vendor's API docs:** Bitbucket Cloud,
Bitbucket Server, Azure DevOps, Azure Boards, Linear, Asana, Shortcut. If one of those
misbehaves with your account, please open an issue with the error (not your data).

```bash
mkdir ~/code-wrapped-2026 && cd ~/code-wrapped-2026
cp ~/.claude/skills/code-wrapped/config.example.json config.json   # then edit it
python3 ~/.claude/skills/code-wrapped/scripts/fetch.py
python3 ~/.claude/skills/code-wrapped/scripts/compute.py
python3 ~/.claude/skills/code-wrapped/scripts/build.py
open wrapped.html
```

`SKILL.md` documents every config key and where to create each token.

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
or endorsed by Spotify, GitHub, GitLab, Atlassian, Microsoft, Linear, Asana, Shortcut, OpenAI, Cursor or Anthropic.

MIT licensed.
