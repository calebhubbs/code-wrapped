# More sources, AI tools, sharing and a new mark — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Bitbucket (Cloud and Server), Azure DevOps, Linear, GitHub Issues, Azure Boards, Asana, Shortcut, Codex and Cursor prompts, a share-image flow and a new top-bar mark, on top of Tommy's PR #3 (Cursor CSV + OpenCode tokens).

**Architecture:** fetch.py becomes a thin runner over `scripts/sources/<name>.py`. New code hosts and trackers write shared shapes to `raw/<name>.json`; compute.py folds them in next to the existing GitHub/GitLab/Jira paths, which stay untouched. AI tools reuse PR #3's `agent_totals` shape for tokens and add a prompts list.

**Tech Stack:** Python 3.9+ standard library (urllib, sqlite3, csv, unittest), one static HTML page with vanilla JS and canvas.

**Spec:** `docs/superpowers/specs/2026-12-11-more-sources-and-sharing-design.md`

## Global Constraints

- Standard library only; no pip installs.
- Every API call is a read. Secrets come from env vars only and are never printed or written.
- Each source is optional; a source missing from config.json is skipped, a configured source with missing credentials stops with a message naming the env var and where to create it.
- GitHub, GitLab and Jira numbers must not change: the owner's `~/code/wrapped-2026` run must give the same numbers before and after (compare `stats.json` values, keys may move).
- Page motion uses transforms/opacity only and respects `prefers-reduced-motion`.
- Commit with `user.name="Caleb Hubbs"` and the `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` trailer.

## Review Focus

1. A configured source whose env var is unset → one clear error line naming the variable, no traceback. (Task 3, 4 tests.)
2. A person whose only host reports no line counts (Azure DevOps) → size and line slides are skipped, no ZeroDivisionError. (Task 2 pipeline test.)
3. An API that pages: the last page must stop the loop, not refetch forever or drop the final page. (Each source test feeds two pages.)
4. Two trackers at once (Jira + Linear) → counts add, slide reads "Tickets done", type bars merge. (Task 2 pipeline test.)
5. Sharing on a desktop browser without `navigator.share` → the PNG downloads instead of nothing happening. (Task 6 manual check.)

---

### Task 0: Land Tommy's PR #3

**Files:** Modify: `scripts/fetch.py`, `scripts/compute.py` (conflicts with PR #1 and the work-hours commit)

- [ ] **Step 1:** `git merge --no-ff pr-3`; resolve: keep PR #1's `jira_queries`/`fetch_jira_acli`, keep `WORK_START`/`work_hours_between`, keep PR #3's `agent_totals`, `fetch_opencode`, `fetch_cursor`, `AGENTS`, `ai_tokens`.
- [ ] **Step 2:** Run `compute.py` and `build.py` in `~/code/wrapped-2026`; numbers equal the pre-merge `stats.json`; new `ai_tokens.total` equals old `claude.tokens_total` (12,939,170,690 on the old raw).
- [ ] **Step 3:** Commit the merge ("Merge PR #3 from tcg: count AI tokens across agents").

### Task 1: Split fetch.py into sources, add the test harness

**Files:**
- Create: `scripts/sources/__init__.py`, `scripts/sources/common.py`, `scripts/sources/{github,gitlab,jira,ai}.py`, `tests/test_sources.py`
- Modify: `scripts/fetch.py` (runner only)

**Interfaces — Produces:**
- `common.run_json(cmd: list[str]) -> Any` (moved as is)
- `common.month_ranges(year: int) -> list[str]` (moved)
- `common.http_json(url: str, headers: dict | None = None, method: str = "GET", body: dict | None = None) -> Any` — urllib; on HTTPError exits with `"<host> said <code> for <path>: <first 300 bytes>"`. Sources call it as `common.http_json(...)` so tests can replace it.
- `common.need_env(name: str, where: str) -> str` — returns the value or exits with `f"Set {name} first ({where}), or remove that section from config.json."`
- `common.page_through(first_url, get_items, get_next) -> list` — follows next links until `get_next` returns falsy.
- fetch.py: `SOURCES = {"github": github.fetch, ...}` each `fetch(cfg, year, tz, root) -> dict | None`; puts its own folder on `sys.path` (python -I drops it).

- [ ] **Step 1:** Write `tests/test_sources.py` with `FakeHttp` (records calls, returns canned JSON by URL substring, raises on unknown URL) and `test_need_env_message` asserting `SystemExit` text contains the var name.
- [ ] **Step 2:** `python3 -m unittest discover -s tests` → fails (no module).
- [ ] **Step 3:** Move code; no behavior change.
- [ ] **Step 4:** Tests pass; `python3 scripts/fetch.py --only claude` in `~/code/wrapped-2026` gives the same `raw/claude.json` as before (`cmp`).
- [ ] **Step 5:** Commit.

### Task 2: Shared shapes in compute and build

**Files:** Modify `scripts/compute.py`, `scripts/build.py`; Create `tests/test_pipeline.py`

**Shapes (raw files written by Tasks 3–4):**
- Code host `raw/<source>.json`: `{"host": str, "mrs": [MR], "reviews": [Review], "activity": [iso]}`; MR keys `host repo path title url state created merged add dele files commits` (`add/dele/files` may be null); Review keys `host url title repo author name approved comments when`.
- Tracker `raw/<source>.json`: `{"source": str, "tickets": [Ticket], "reported_available": bool}`; Ticket keys `source key title type project epic created resolved done reported_by_me`.

**Interfaces — Produces (stats.json):** `tickets = {sources: [str], resolved: int, reported: int|null, types: [[str,int]], projects: [[str,int]], epics: [[str,int]], median_cycle_days: float|null}` replacing `jira`; `lines.measured_mrs: int` (merged MRs with line counts).

- [ ] **Step 1:** `tests/test_pipeline.py::test_azure_only_skips_size_slides` (temp dir, config with `azure_devops`, raw with two merged MRs with null lines) → `compute.py` and `build.py` exit 0, no "How big is" in the HTML.
- [ ] **Step 2:** `test_two_trackers_add_up` (Jira-shaped raw + Linear tracker raw) → `stats["tickets"]["resolved"] == 3`, HTML contains "Tickets done".
- [ ] **Step 3:** Run → both fail.
- [ ] **Step 4:** compute: load `CODE_HOSTS = ("bitbucket", "bitbucket_server", "azure_devops")` and `TRACKERS = ("linear", "github_issues", "azure_boards", "asana", "shortcut")` when enabled in config; normalize Jira into Ticket in memory; size/lines stats over MRs with numbers only; term stays MR only when GitLab is present. build: tickets slides from `tickets`, title "On the {source} board" for one source else "Tickets done"; "You also wrote" only when `reported` is not null; skip lines/size/biggest/smallest slides when `lines.measured_mrs == 0`.
- [ ] **Step 5:** Tests pass; owner parity check (Global Constraints).
- [ ] **Step 6:** Commit.

### Task 3: Code hosts

**Files:** Create `scripts/sources/bitbucket.py` (`fetch_cloud`, `fetch_server`), `scripts/sources/azure_devops.py` (`fetch_repos`); tests in `tests/test_sources.py`

| Source key | Env | Calls (all via `common.http_json`) |
|---|---|---|
| `bitbucket` {workspaces, email} | `BITBUCKET_API_TOKEN` | `/2.0/user`; `/2.0/workspaces/{ws}/pullrequests/{uuid}?state=MERGED&state=OPEN&state=DECLINED`; per merged PR `/diffstat`, `/activity` (merge date = first `update.state == "MERGED"`), `/commits`; reviews: `/2.0/repositories/{ws}?role=member`, per repo `/pullrequests?state=...&q=created_on>=...` with `fields=+values.participants`, keep PRs where you're a participant and not the author, count your comments from `/comments` |
| `bitbucket_server` {url} | `BITBUCKET_SERVER_TOKEN` | `/rest/api/1.0/users/~` not needed: `/rest/api/1.0/dashboard/pull-requests?role=AUTHOR&state=ALL` and `role=REVIEWER` (paged by `start`/`isLastPage`); lines from `/diff?contextLines=0` (count lines in ADDED/REMOVED segments); comments from `/activities` where `action == "COMMENTED"` and user is you |
| `azure_devops` {organization, projects?} | `AZURE_DEVOPS_PAT` | `/_apis/connectionData` → your id; `/_apis/git/pullrequests?searchCriteria.creatorId=..&searchCriteria.status=all` and `reviewerId=..` (`$top=100`, `$skip`); approved = your reviewer `vote >= 5`; comments from `/threads`; lines null |

- [ ] **Step 1:** Tests per source: two-page authored list → 2 MRs with correct state mapping (`MERGED→merged`, `DECLINED/abandoned→closed`, `OPEN/active→open`), line sums from the fixture, a review with `approved` and `comments` from the fixture; missing env var → SystemExit naming it.
- [ ] **Step 2:** Run → fail. **Step 3:** Implement. **Step 4:** Pass.
- [ ] **Step 5:** Commit.

### Task 4: Trackers

**Files:** Create `scripts/sources/{linear,asana,shortcut}.py`, add `fetch_issues` to `github.py`, `fetch_boards` to `azure_devops.py`; tests in `tests/test_sources.py`

| Source key | Env | Done / reported | type · project · epic |
|---|---|---|---|
| `linear` {teams?} | `LINEAR_API_KEY` (header `Authorization: <key>`) | GraphQL `viewer { assignedIssues(filter:{completedAt:{gte,lt}}) createdIssues(filter:{createdAt:{gte,lt}}) }`, `pageInfo` paging | first label or "Issue" · team.name · project.name |
| `github_issues: true` | gh login | `gh_search("is:issue assignee:{login} closed:{rng}")`, `author:{login} created:{rng}` per org/month | "Issue" · repo · milestone.title |
| `azure_devops.boards: true` | `AZURE_DEVOPS_PAT` | WIQL POST `/_apis/wit/wiql` (`[System.AssignedTo] = @Me AND [Microsoft.VSTS.Common.ClosedDate] >= 'Y-01-01' AND < 'Y+1-01-01'`, and `CreatedBy = @Me` on CreatedDate), `/_apis/wit/workitems?ids=` in chunks of 200 | System.WorkItemType · System.TeamProject · parent's System.Title |
| `asana` {workspaces?} | `ASANA_TOKEN` (bearer) | `/users/me` → workspaces; `/tasks?assignee=me&workspace=..&completed_since=Y-01-01T00:00:00Z&opt_fields=...`, keep `completed_at` in the year; `reported_available=False` | "Task" · first project name · parent.name |
| `shortcut` {} | `SHORTCUT_API_TOKEN` (header `Shortcut-Token`) | `/member` → id; POST `/stories/search` `{owner_id, completed_at_start, completed_at_end}` and `{requested_by_id, created_at_start, created_at_end}`; epic names from `/epics` | story_type · team name (from `group_id` via `/groups`) or "Stories" · epic name |

- [ ] **Step 1:** Tests per tracker: fixture → Tickets with the right `done`, `resolved`, `type/project/epic`; Linear and Azure two pages; Asana `reported_available is False`.
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass. **Step 5:** live check `github_issues` on the owner's machine (`--only github_issues`). **Step 6:** commit.

### Task 5: Codex and Cursor prompts, one AI block

**Files:** Modify `scripts/sources/ai.py`, `scripts/compute.py`, `scripts/build.py`; tests in `tests/test_sources.py`

**Interfaces — Produces:** every AI source returns PR #3's `agent_totals` keys plus `prompts: int`, `prompt_days: {date: n}`, `projects: [[name, n]]`. compute `ai = {tools: [[name, prompts]], prompts, active_days, busiest_day, busiest_day_n, projects, per_merge}` (replaces `claude`); `ai_tokens` unchanged from PR #3.

- [ ] **Step 1:** Tests: Codex fixture dir (history.jsonl with one slash command, two rollout files, last `token_count` wins) → prompts 2, tokens `input = input_tokens - cached_input_tokens`, `cache_read = cached_input_tokens`, `output = output_tokens`; Cursor fixture SQLite (`composerData`, `bubbleId` rows, type 1 = user) → prompts dated by the conversation's `createdAt`.
- [ ] **Step 2:** fail. **Step 3:** `fetch_codex(cfg, year, tz, root)` reading `$CODEX_HOME` or `~/.codex`; Cursor prompts added to `fetch_cursor` (DB read-only via `file:...?mode=ro`, path `~/Library/Application Support/Cursor/User/globalStorage/state.vscdb` on macOS, `~/.config/Cursor/User/globalStorage/state.vscdb` on Linux, `%APPDATA%/Cursor/...` on Windows); a missing CSV no longer stops the run when the DB gives prompts (tokens then come from nowhere and the tool is left out of `ai_tokens`). Prompts slide: one tool → "You and {tool}", several → "You and your AI" with per-tool bars; slash-command line only when Claude is present.
- [ ] **Step 4:** pass; live: `--only codex` with `year: 2025` in a scratch config shows 36-ish prompts.
- [ ] **Step 5:** commit.

### Task 6: Share image and buttons

**Files:** Modify `scripts/build.py` (share data blob + buttons), `scripts/template.html` (JS + CSS)

- [ ] **Step 1:** build writes `<script type="application/json" id="share-data">{name, year, status, stats: [[label, value]]×4, repos: [3], text}</script>` (values from the summary card) and buttons `#share-img` "Share image", `#share-x` "Post on X" (href `https://x.com/intent/post?text=` + 270-char summary), existing `#copy`.
- [ ] **Step 2:** template `drawStory(data) -> Promise<Blob>`: 1080×1920 canvas, `#1b1b1b` background, the ring/blob gradients, `await document.fonts.ready`, Archivo headings, the stats and repos, "Made with Code Wrapped" footer. Click: `navigator.canShare?.({files:[file]})` → `navigator.share({files:[file], title})`; else download `wrapped-<year>.png`.
- [ ] **Step 3:** Check: headless Chrome evaluates `drawStory` and writes the PNG via `toDataURL`; open it and look. Click path in headless without share → a download link is created.
- [ ] **Step 4:** commit.

### Task 7: The mark

**Files:** Modify `scripts/template.html`

- [ ] **Step 1:** Replace the `.mark svg` with `<span class="eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span>`: 28×28 rounded square, four bars in `--salmon --lime --teal --lav`, `transform-origin: bottom`, `animation: eq 1.1s ease-in-out infinite alternate` with staggered delays and different scale ranges; static heights under reduced motion.
- [ ] **Step 2:** Motion frame check with `motion.sh`-style frozen frames at 0/300/600ms. **Step 3:** commit.

### Task 8: Docs, final run, publish

**Files:** Modify `SKILL.md`, `README.md`, `config.example.json`

- [ ] **Step 1:** Source table in SKILL.md and README covers every key above with its env var; README lists "tested with sample responses only" for Bitbucket Cloud, Bitbucket Server, Azure DevOps, Azure Boards, Linear, Asana, Shortcut.
- [ ] **Step 2:** Full owner run (`compute.py`, `build.py`, `screens.sh`), look at every slide; parity check.
- [ ] **Step 3:** All tests pass: `python3 -m unittest discover -s tests`.
- [ ] **Step 4:** Commit, push, republish the owner's artifact.
