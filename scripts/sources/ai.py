"""AI coding tools: prompts and token counts from files on this computer (and Cursor's usage export)."""
import csv, glob, json, os, platform, sqlite3, sys
from collections import Counter
from datetime import datetime
from pathlib import Path


def fetch_claude(cfg, year, tz):
    """Counts only. Prompt text never leaves this function."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    history = home / "history.jsonl"
    if not history.exists():
        print(f"  claude: no {history}, skipping")
        return None
    local_day = lambda ms: datetime.fromtimestamp(ms / 1000, tz)
    prompts, slash, days, hours, projects = 0, 0, Counter(), Counter(), Counter()
    for line in open(history, errors="replace"):
        try:
            h = json.loads(line)
        except ValueError:
            continue
        text, ts = (h.get("display") or "").strip(), h.get("timestamp")
        if not text or not ts or local_day(ts).year != year:
            continue
        if text.startswith("/"):
            slash += 1
            continue
        t = local_day(ts)
        prompts += 1
        days[t.date().isoformat()] += 1
        hours[t.hour] += 1
        projects[Path(h.get("project") or "unknown").name] += 1

    # Tokens: every API response Claude Code logged in session transcripts still on disk.
    # Streamed responses repeat the same usage on several lines, so each message id counts once.
    kinds = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    tokens, models, seen, token_days, sessions = Counter(), Counter(), set(), set(), set()
    model_tokens, days_tokens = Counter(), Counter()
    for f in glob.glob(str(home / "projects" / "**" / "*.jsonl"), recursive=True):
        for line in open(f, errors="replace"):
            if '"usage"' not in line or '"assistant"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            u, mid, ts = m.get("usage"), m.get("id") or d.get("requestId"), d.get("timestamp")
            if not u or not mid or not ts or mid in seen or m.get("model") == "<synthetic>":
                continue
            seen.add(mid)
            t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz)
            if t.year != year:
                continue
            for k in kinds:
                tokens[k] += u.get(k) or 0
            models[m.get("model")] += 1
            model_tokens[m.get("model")] += sum(u.get(k) or 0 for k in kinds)
            days_tokens[t.date().isoformat()] += sum(u.get(k) or 0 for k in kinds)
            token_days.add(t.date().isoformat())
            sessions.add(d.get("sessionId"))

    # Older Claude Code versions kept running totals for /stats here. Used only when
    # its whole window falls inside this year and before the oldest transcript, so nothing counts twice.
    cache_file = home / "stats-cache.json"
    if cache_file.exists():
        sc = json.load(open(cache_file))
        first, last = (sc.get("firstSessionDate") or "")[:10], sc.get("lastComputedDate") or ""
        if first[:4] == last[:4] == str(year) and (not token_days or last < min(token_days)):
            camel = {"input_tokens": "inputTokens", "output_tokens": "outputTokens",
                     "cache_read_input_tokens": "cacheReadInputTokens", "cache_creation_input_tokens": "cacheCreationInputTokens"}
            for model, usage in sc.get("modelUsage", {}).items():
                for k, ck in camel.items():
                    tokens[k] += usage.get(ck) or 0
            token_days |= {d["date"] for d in sc.get("dailyActivity", [])}
    covered = sum(n for d, n in days.items() if d in token_days)
    print(f"  claude: {prompts} prompts, {sum(tokens.values()):,} tokens logged on {len(token_days)} days")
    return dict(prompts=prompts, slash_commands=slash, days=dict(days), hours={str(h): n for h, n in hours.items()},
                projects=projects.most_common(10), tokens=dict(tokens), models=models.most_common(),
                model_tokens=model_tokens.most_common(), days_tokens=dict(days_tokens),
                token_days=len(token_days), sessions=len(sessions),
                prompt_coverage_pct=round(100 * covered / prompts) if prompts else 0)


# ---------- Other AI agents ----------
# Each returns the same shape, so compute.py can add every agent's tokens together:
#   tokens:  {input, output, cache_read, cache_write}   output includes reasoning tokens
#   models:  [[model, tokens], ...]   days: {"YYYY-MM-DD": tokens}   requests: int
# Agents that keep a prompt history add prompts: int, prompt_days: {"YYYY-MM-DD": prompts}, projects: [[name, prompts], ...].
def agent_totals(rows):
    """rows: (local datetime, model, input, output, cache_read, cache_write) for every response in the year."""
    tokens, models, days = Counter(), Counter(), Counter()
    for t, model, *nums in rows:
        for k, x in zip(("input", "output", "cache_read", "cache_write"), nums):
            tokens[k] += x
        models[model] += sum(nums)
        days[t.date().isoformat()] += sum(nums)
    return dict(tokens=dict(tokens), models=models.most_common(), days=dict(days), requests=len(rows))


def fetch_opencode(cfg, year, tz):
    """OpenCode keeps every response, with its token usage, in a local SQLite database."""
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    db = Path((cfg["opencode"] if isinstance(cfg["opencode"], dict) else {}).get("db") or data_home / "opencode" / "opencode.db").expanduser()
    if not db.exists():
        print(f"  opencode: no {db}, skipping")
        return None
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = []
    for (raw_json,) in con.execute("select data from message"):
        m = json.loads(raw_json)
        tk, created = m.get("tokens") or {}, (m.get("time") or {}).get("created")
        if m.get("role") != "assistant" or not tk or not created:
            continue
        t = datetime.fromtimestamp(created / 1000, tz)
        if t.year == year:
            cache = tk.get("cache") or {}
            rows.append((t, m.get("modelID") or "unknown", tk.get("input") or 0,
                         (tk.get("output") or 0) + (tk.get("reasoning") or 0), cache.get("read") or 0, cache.get("write") or 0))
    con.close()
    out = agent_totals(rows)
    print(f"  opencode: {out['requests']} responses, {sum(out['tokens'].values()):,} tokens")
    return out


def fetch_codex(cfg, year, tz):
    """Codex CLI: prompts from its history, tokens from the running total each session log ends with. Counts only."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if not (home / "history.jsonl").exists():
        print(f"  codex: no {home / 'history.jsonl'}, skipping")
        return None
    rows, session_project = [], {}
    for f in glob.glob(str(home / "sessions" / "**" / "rollout-*.jsonl"), recursive=True):
        model, last = "unknown", None
        for line in open(f, errors="replace"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p = d.get("payload") or {}
            if d.get("type") == "session_meta":
                session_project[p.get("id")] = Path(p.get("cwd") or "unknown").name
            elif d.get("type") == "turn_context":
                model = p.get("model") or model
            elif p.get("type") == "token_count" and p.get("info"):
                last = (d["timestamp"], p["info"]["total_token_usage"])  # a running total, so only the last one counts
        if last:
            t, u = datetime.fromisoformat(last[0].replace("Z", "+00:00")).astimezone(tz), last[1]
            # input_tokens includes the cached ones; output_tokens already includes reasoning.
            if t.year == year:  # shortcut: a session's tokens land on the day it ended, even if it ran past midnight
                rows.append((t, model, u["input_tokens"] - u["cached_input_tokens"], u["output_tokens"], u["cached_input_tokens"], 0))
    prompts, days, projects = 0, Counter(), Counter()
    for line in open(home / "history.jsonl", errors="replace"):
        try:
            h = json.loads(line)
        except ValueError:
            continue
        text, t = (h.get("text") or "").strip(), datetime.fromtimestamp(h.get("ts") or 0, tz)
        if not text or text.startswith("/") or t.year != year:
            continue
        prompts += 1
        days[t.date().isoformat()] += 1
        projects[session_project.get(h.get("session_id"), "unknown")] += 1
    out = agent_totals(rows) | dict(prompts=prompts, prompt_days=dict(days), projects=projects.most_common(10))
    print(f"  codex: {prompts} prompts, {sum(out['tokens'].values()):,} tokens")
    return out


def cursor_db_path():
    if platform.system() == "Darwin":
        return Path.home() / "Library/Application Support/Cursor/User/globalStorage/state.vscdb"
    if platform.system() == "Windows":
        return Path(os.environ.get("APPDATA", "")) / "Cursor/User/globalStorage/state.vscdb"
    return Path.home() / ".config/Cursor/User/globalStorage/state.vscdb"


def cursor_prompts(db, year, tz):
    """Your messages (bubble type 1) in Cursor conversations started in the year, from its local database opened read-only."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    started = {key.split(":", 1)[1]: ms for key, ms in con.execute(
        "select key, json_extract(value, '$.createdAt') from cursorDiskKV where key like 'composerData:%' and json_valid(value)")}
    days = Counter()
    for (key,) in con.execute("select key from cursorDiskKV where key like 'bubbleId:%' and json_valid(value) "
                              "and json_extract(value, '$.type') = 1"):
        ms = started.get(key.split(":")[1])
        if isinstance(ms, (int, float)):
            t = datetime.fromtimestamp(ms / 1000, tz)
            if t.year == year:
                days[t.date().isoformat()] += 1
    con.close()
    return dict(prompts=sum(days.values()), prompt_days=dict(days), projects=[])  # Cursor's database doesn't say which project


def fetch_cursor(cfg, year, tz, root):
    """Prompts from Cursor's local database. Cursor keeps no full token counts on disk, so tokens come from its usage
    export (cursor.com/dashboard, Usage, Export CSV), one row per request, when one is saved here."""
    c = cfg["cursor"] if isinstance(cfg["cursor"], dict) else {}
    db = Path(c.get("db") or cursor_db_path()).expanduser()
    asked = cursor_prompts(db, year, tz) if db.exists() else None
    files = c.get("csv") or "cursor-usage*.csv"
    paths = sorted({p for pat in ([files] if isinstance(files, str) else files) for p in root.glob(pat)})
    if not paths and asked:
        print(f"  cursor: {asked['prompts']} prompts; no usage export, so no tokens")
        return agent_totals([]) | asked
    if not paths:
        sys.exit(f"No Cursor usage export matching {files} in {root.resolve()}. Download it from "
                 "https://cursor.com/dashboard (the Usage tab, not Analytics; set the range to the whole year, Export CSV), save it there, "
                 "or remove the cursor section from config.json.")
    want = {"date": "date", "model": "model", "output": "output tokens", "cache_read": "cache read",
            "cache_write": "input (w/ cache write)", "input": "input (w/o cache write)"}  # two separate amounts, not one inside the other
    rows, seen = [], set()
    for path in paths:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            cols = {h.strip().lower(): h for h in reader.fieldnames or []}
            missing = [label for label in want.values() if label not in cols]
            if missing:
                sys.exit(f"{path.name} has no column {missing} (found {reader.fieldnames}). Cursor may have changed its export format; update fetch_cursor.")
            num = lambda r, k: int(float(r[cols[want[k]]] or 0))
            for r in reader:
                key = tuple(r.values())  # overlapping exports list the same request twice
                if key in seen:
                    continue
                seen.add(key)
                t = datetime.fromisoformat(r[cols["date"]].strip().replace("Z", "+00:00")).astimezone(tz)
                if t.year != year:
                    continue
                row = (t, r[cols["model"]] or "unknown", num(r, "input"), num(r, "output"), num(r, "cache_read"), num(r, "cache_write"))
                if "total tokens" in cols and sum(row[2:]) != int(float(r[cols["total tokens"]] or 0)):
                    sys.exit(f"{path.name}: the token columns don't add up to Total Tokens on the row dated {r[cols['date']]}. "
                             "Cursor may have changed what its columns mean; update fetch_cursor.")
                rows.append(row)
    out = agent_totals(rows) | (asked or {})
    print(f"  cursor: {out.get('prompts', 0)} prompts, {out['requests']} requests, {sum(out['tokens'].values()):,} tokens from {len(paths)} export(s)")
    return out
