# More sources, AI tools, sharing and a new mark — design

## Why

Code Wrapped started as one engineer's GitHub + GitLab + Jira + Claude Code
recap. It's now a public skill meant for any engineer, so it has to read the
tools other teams actually use, count every AI assistant a person uses, and
let people post the result. Success: an engineer on Bitbucket + Linear +
Cursor gets the same polished page as the original, with honest numbers.

## Goals

1. **Trackers:** Linear, GitHub Issues, Azure Boards, Asana, Shortcut (Jira stays).
2. **Code hosts:** Bitbucket Cloud, Bitbucket Server / Data Center, Azure DevOps Repos (GitHub and GitLab stay).
3. **AI tools:** Codex CLI and Cursor join Claude Code. The prompts slide and the
   tokens slide add up every tool, with a per-tool breakdown when there's more than one.
4. **Sharing:** post to Instagram Stories, Facebook, X, Messages and so on.
5. **A cooler mark** in the top bar.

## Non-goals

- Changing how GitHub, GitLab or Jira are counted. They're verified against
  the owner's real data and must give byte-identical stats.
- Conventional-commit alternatives (the keyword fallback stays; others can improve it).
- GitHub Copilot, Gemini CLI, Windsurf: no reliable local usage data today.
- Hosting or public URLs for the page.

## Anti-goals (failure even if it "works")

- A number on the page that isn't backed by data, or is silently partial.
  Partial data is labeled on the slide or the receipts.
- Any write to any service. Every integration only reads.
- Tokens or prompt text leaving the machine, or landing in raw/ or the page.
- A crash because a person doesn't use some tool: every source stays optional.

## Constraints

- Python 3.9+ standard library only (urllib, sqlite3, csv). No pip installs.
- Secrets come from environment variables only; never written to disk or printed.
- The page stays one self-contained HTML file, motion via CSS transforms/opacity,
  `prefers-reduced-motion` respected.
- No accounts are available to test Linear, Azure DevOps, Asana, Shortcut or
  either Bitbucket. GitHub Issues, Codex and Cursor can be tested on the owner's machine.

## Approaches considered

| | Approach | Trade-off | Pick |
|---|---|---|---|
| A | New sources normalize to shared shapes **in fetch**; GitHub/GitLab/Jira keep their raw dumps and compute's existing code | Two paths in compute, but the verified ones are untouched | ✅ |
| B | Rewrite every source, old ones included, to the shared shapes | One path, but risks the verified numbers | |
| C | Plugin system with discovery and registration | Flexible, far more code than five integrations need | |

| | File layout | Pick |
|---|---|---|
| | Keep one fetch.py (~1,500 lines) | |
| | `scripts/sources/<name>.py`, one per source, fetch.py orchestrates | ✅ |

| | Testing sources without accounts | Pick |
|---|---|---|
| | Ship untested | |
| | `tests/` with stdlib unittest: each fetcher is fed canned responses shaped from the vendor's API docs through a fake HTTP function | ✅ catches parsing/counting bugs, not live-API surprises; README lists what's untested live |

| | Cursor data | Pick |
|---|---|---|
| | Local database only (automatic, undocumented format) | |
| | Dashboard CSV only (accurate, manual export) | |
| | Local database by default; CSV overrides tokens when given | ✅ |

| | Sharing | Pick |
|---|---|---|
| | Facebook/LinkedIn sharer links | Need a public URL; the page is private or local |
| | Canvas-drawn 1080×1920 story image + Web Share API (share sheet), X intent with text, download fallback | ✅ works for Instagram Stories, Facebook, X, Messages |

## Design

### Shared shapes (written by new fetchers to `raw/<source>.json`)

```
{"mrs": [MR], "reviews": [Review], "activity": [iso timestamps], "repos": [repo names]}   # code hosts
{"tickets": [Ticket], "reported_available": bool}                                          # trackers
{"tool": name, "prompts": [...], "tokens": {...}, ...}                                     # AI tools, see below
```

- **MR**: `host, repo, path, title, url, state (merged|closed|open), created, merged,
  add, dele, files, commits` — `add`/`dele`/`files` may be `null` when the host
  doesn't report them (Azure DevOps).
- **Review** (someone else's MR you approved or commented on): `host, url, title,
  repo, author, name, approved, comments, when`.
- **Ticket**: `source, key, title, type, project, epic, created, resolved, done,
  reported_by_me`.

compute.py turns GitHub/GitLab/Jira raw data into the same shapes in memory, then
every stat is computed once over the combined lists.

### Code hosts

| Host | Auth (env) | Authored | Reviews | Lines |
|---|---|---|---|---|
| Bitbucket Cloud | `BITBUCKET_API_TOKEN` + `bitbucket.email` (Atlassian API token, basic auth) | `/2.0/workspaces/{ws}/pullrequests/{me}` | per member repo, PRs created in the year with you as participant; your comments counted from `/comments` | `/diffstat`; merge time from `/activity` |
| Bitbucket Server/DC | `BITBUCKET_SERVER_TOKEN` (HTTP access token, bearer) + `bitbucket_server.url` | `/rest/api/1.0/dashboard/pull-requests?role=AUTHOR` | `role=REVIEWER`, comments from `/activities` | counted from `/diff` segments |
| Azure DevOps | `AZURE_DEVOPS_PAT` + `azure_devops.organization` | `_apis/git/pullrequests?searchCriteria.creatorId=me` | `searchCriteria.reviewerId=me`, vote ≥ 5 = approved, your comments from `/threads` | not available → `null`, left out of line/size stats |

### Trackers

| Tracker | Auth (env) | Done (assigned to you, resolved in the year) | Reported | Type / project / epic |
|---|---|---|---|---|
| Linear | `LINEAR_API_KEY` | GraphQL `viewer.assignedIssues` filtered by `completedAt` | `viewer.createdIssues` | first label or "Issue" / team / project |
| GitHub Issues | gh login, `github_issues: true` | `is:issue assignee:me closed:<year>` in the GitHub orgs | `author:me created:<year>` | "Issue" / repo / milestone |
| Azure Boards | same PAT, `azure_devops.boards: true` | WIQL `AssignedTo = @Me` and `ClosedDate` in the year | WIQL `CreatedBy = @Me` | work item type / team project / parent title |
| Asana | `ASANA_TOKEN` | `/tasks?assignee=me&workspace=..&completed_since=..`, completed in the year | not available on all plans → hidden | "Task" / first project / parent task |
| Shortcut | `SHORTCUT_API_TOKEN` | `/stories/search` owner = me, completed in the year | requested_by = me | story type / team / epic name |

The tickets slides read "On the Linear board" for one source, "Tickets done"
across several, and drop the "You also wrote N tickets" line when no source
reports it.

### AI tools

| Tool | Prompts | Tokens |
|---|---|---|
| Claude Code (unchanged) | `~/.claude/history.jsonl` | session logs + old stats cache |
| Codex CLI (`$CODEX_HOME` or `~/.codex`) | `history.jsonl` (`ts` in seconds), slash commands left out | last `token_count` event per `sessions/**/rollout-*.jsonl`; input minus cached = fresh input, cached = cache read, output |
| Cursor | user messages (bubble type 1) in conversations created in the year, from `state.vscdb` opened read-only | message `tokenCount` sums; `cursor.usage_csv` (dashboard export) replaces tokens when given |

compute.py builds one `ai` block: per-tool prompts, tokens, days covered, plus
totals, busiest day across tools, top project folders (Claude + Codex) with
`exclude` applied. Slides: "You and Claude" for one tool, "You and your AI"
for several with per-tool bars; the tokens slide gets a per-tool breakdown and
a coverage note per tool that's partial.

### Sharing

On the summary slide: **Share image** (builds a 1080×1920 PNG on a canvas from
a JSON blob baked into the page: name, year, status, four headline stats, top
three repos; uses the page fonts once loaded; then `navigator.share({files})`,
falling back to download), **Post on X** (intent URL with the summary text),
**Copy summary** (existing).

### Mark

The top-bar glyph is the Code Wrapped ring logo from the owner's "Code Wrapped Icon"
design: a code tag threaded through the cover's iridescent ring, with a spark that
travels round it (still under reduced motion). The same logo heads the share image.
(Changed from a four-bar "commit equalizer" at the owner's request, 2026-12-11.)
The repo's GitHub social preview is that design's "Social preview: ring" board,
saved as docs/social-preview.png.

### Config additions

`bitbucket {workspaces, email}`, `bitbucket_server {url}`,
`azure_devops {organization, projects?, boards?}`, `linear {teams?}`,
`github_issues: true`, `asana {workspaces?}`, `shortcut {}`, `codex: true`,
`cursor: true | {usage_csv}`. `work_hours` already exists.

## Left to the builder

- Exact pagination parameters per API, within the endpoints above.
- Which fields each test fixture includes (enough to exercise the parser).
- Mark and share-image visuals, within the existing palette and type.

## Calls I made (owner can overrule)

- Merged time on Bitbucket Cloud comes from the PR's activity feed, not `updated_on`.
- Asana "tickets you wrote" is hidden instead of approximated.
- Cursor prompts are dated by their conversation's start, not each message.
- Every untested integration is listed as such in the README until someone runs it live.
