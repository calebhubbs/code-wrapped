"""Render stats.json into wrapped.html: one self-contained, swipeable story page.

Numbers are baked into the HTML at build time, so the page reads fully even if
its script fails; the script adds only navigation and motion. Slides whose data
is missing (no Jira, no reviews, no Claude Code) are left out.

Usage: python3 build.py [--dir FOLDER]
"""
import argparse, json, urllib.parse
from html import escape as e
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--dir", default=".", help="folder holding stats.json (default: here)")
ROOT = Path(ap.parse_args().dir)
HERE = Path(__file__).resolve().parent
S = json.load(open(ROOT / "stats.json"))

n = lambda x: f"{x:,}"
plural = lambda k, word, many=None: f"{n(k)} {word if k == 1 else many or word + 's'}"
label = lambda r: S["repo_labels"].get(r, r)
YEAR, NAME = S["year"], S["name"]
FIRST = NAME.split()[0]
MR, MRS, MR_LONG = S["term"]["short"], S["term"]["short"] + "s", S["term"]["long"]
MONTHS = "J F M A M J J A S O N D".split()
fmt_hour = lambda h: f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}"


def num(x, suffix=""):
    """A count-up number; the final value is already in the text."""
    return f'<b class="n" data-n="{x}">{n(x)}</b>{suffix}'


def big_num(x):
    """Huge counts shortened (12.9 billion -> 12.9B) so they fit one line; still counts up."""
    for div, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if x >= div:
            # Three whole digits are already precise enough, and a decimal there runs off the slide.
            v, d = (round(x / div), 0) if x / div >= 100 else (round(x / div, 1), 1)
            return f'<b class="n" data-n="{v}" data-d="{d}">{v:,.{d}f}</b><small>{unit}</small>'
    return num(x)


def and_list(items):
    """"A", "A and B", "A, B and C"."""
    return " and ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def short(x):
    for div, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if x >= div:
            return f"{x / div:,.1f}{unit}"
    return n(x)


def bars(rows, accent_first=True, fmt=n):
    top = max(v for _, v in rows)
    out = []
    for i, (k, v) in enumerate(rows, 1):
        out.append(f'<li class="rise" style="--i:{i}"><span class="rk">{i}</span><span class="nm">{e(str(k))}</span>'
                   f'<span class="vl">{fmt(v)}</span><i style="width:{100 * v / top:.1f}%"{" class=hot" if accent_first and i == 1 else ""}></i></li>')
    return f'<ol class="bars">{"".join(out)}</ol>'


def columns(values, labels, hot):
    top = max(values) or 1
    cols = "".join(f'<div class="col{" hot" if i == hot else ""}"><i style="height:{max(2, 100 * v / top):.1f}%;--k:{i}"></i><span>{e(l)}</span></div>'
                   for i, (v, l) in enumerate(zip(values, labels)))
    return f'<div class="cols">{cols}</div>'


def link(url, text):
    return f'<a class="pill" href="{e(url)}" target="_blank" rel="noopener">{text} ↗</a>'


mrs, lines, size, rep, t, rv, tix, ai, tok = S["mrs"], S["lines"], S["size"], S["repos"], S["time"], S["reviews"], S["tickets"], S["ai"], S.get("ai_tokens")
# size is null when no host reported line counts (Azure DevOps): the line and size slides are left out.
big, tr = size and size["biggest"], rep["top_repo"]
slides = []
add = lambda theme, fx, body, cls="": slides.append((theme, fx, body, cls))

ai_tools = sorted({name for name, _ in (ai or {}).get("tools", [])} | set((tok or {}).get("agents", [])))
ai_name = "AI agents" if len(ai_tools) > 1 else ai_tools[0].replace("Claude Code", "Claude") if ai_tools else ""
where = f" at {e(S['company'])}" if S.get("company") else ""
sources = [MR_LONG + "s", "code review"] + (["tickets"] if tix else []) + ([ai_name] if ai or tok else [])
add("holo", "ring", f"""
  <div class="disc rise" style="--i:0"><span>{YEAR}</span></div>
  <h1 class="rise" style="--i:1">Your {YEAR}<br>Wrapped</h1>
  <p class="rise" style="--i:2">A year of {", ".join(sources[:-1])} and {sources[-1]}{where}, for {e(NAME)}.</p>
  <p class="hint rise" style="--i:3">Tap, swipe or press → to start</p>""", "cover")

fp = t["first"]
opener = (f'Your first push of {YEAR} went to <b>{e(fp["ref"] or "")}</b> in {e(fp["repo"])}:' if fp["kind"] == "push"
          else f"Your first {MR_LONG} of {YEAR} went to <b>{e(fp['repo'])}</b>:")
add("salmon", "none", f"""
  <p class="kicker rise" style="--i:0">Let's start at the very beginning</p>
  <h2 class="huge rise" style="--i:1">{e(fp["when"])}<br>{e(fp["time"])}</h2>
  <p class="rise" style="--i:2">{opener}</p>
  <p class="quote rise" style="--i:3">{e(fp["title"] or "")}</p>""", "bottom")

host_split = ": " + ", ".join(f"{n(c)} on {h}" for h, c in mrs["by_host"]) if len(mrs["by_host"]) > 1 else ""
add("teal", "corners", f"""
  <p class="kicker rise" style="--i:0">Good job</p>
  <h2 class="mega rise" style="--i:1">{num(mrs["merged"])}</h2>
  <h3 class="rise" style="--i:2">{MR_LONG}s merged</h3>
  <p class="rise" style="--i:3">You opened {n(mrs["opened"])} and {mrs["merge_rate"]}% of them made it in{host_split}.</p>""")

pages = round(lines["added"] / 50)
if lines["measured_mrs"]:
    add("lime", "top", f"""
  <p class="kicker rise" style="--i:0">You wrote</p>
  <h2 class="mega{" long" if lines["added"] >= 10000 else ""} rise" style="--i:1">+{num(lines["added"])}</h2>
  <h3 class="rise" style="--i:2">lines of code</h3>
  <div class="trio rise" style="--i:3">
    <div><b>−{n(lines["deleted"])}</b><span>lines deleted</span></div>
    <div><b>{n(lines["files"])}</b><span>files touched</span></div>
    <div><b>{n(lines["commits"])}</b><span>commits</span></div>
  </div>
  <p class="rise" style="--i:4">Printed at 50 lines a page, that's a {n(pages)}-page {"novel" if pages >= 150 else "book"}.</p>""")

if rep["total"] > 1:
    add("lav", "violet", f"""
  <h2 class="big rise" style="--i:0">You shipped across<br>{num(rep["total"])} repos</h2>
  <p class="rise" style="--i:1">Your top {min(5, len(rep["top"]))} are sealed inside.</p>""")
    add("lav", "violet", f"""
  <h2 class="title rise" style="--i:0">Your top repos</h2>
  <p class="sub rise" style="--i:1">{MR_LONG.capitalize()}s merged</p>
  {bars([(label(r["repo"]), r["merged"]) for r in rep["top"]])}""")

add("lav", "violet", f"""
  <p class="kicker center rise" style="--i:0">#1</p>
  <div class="holo rise" style="--i:1">
    <div class="strip"><span>{YEAR} WRAPPED</span><span>TOP REPO</span></div>
    <div class="holo-art"><span>{e(label(tr["name"]))}</span></div>
    <div class="holo-name">{e(label(tr["name"]))}</div>
    <div class="holo-stats">
      <div><small>Merged</small><b>{n(tr["merged"])}</b></div>
      <div><small>Of all your merges</small><b>{tr["share"]}%</b></div>
      {f'<div><small>Lines changed</small><b>{n(tr["lines"])}</b></div>' if lines["measured_mrs"] else f'<div><small>Your repos</small><b>{n(rep["total"])}</b></div>'}
    </div>
  </div>""")

bm = t["best_month_repo"]
bm_line = (f"{e(label(bm['name']))} arrived on {e(bm['arrived'])} and took {bm['n']} of them." if bm["arrived"]
           else f"{bm['n']} of them landed in {e(label(bm['name']))}.")
add("salmon", "bottomring", f"""
  <h2 class="big rise" style="--i:0">{e(t["best_month"])} had<br>so much going on</h2>
  <p class="rise" style="--i:1">You merged <b>{n(t["best_month_n"])}</b> {MRS} that month. {bm_line}</p>
  {columns(t["months"], MONTHS, t["months"].index(max(t["months"])))}
  <p class="small rise" style="--i:3">Merged {MRS} per month. Biggest single day: {e(t["best_day"])}, with {plural(t["best_day_n"], "merge")}.</p>""")

if size:
    top_bucket = max(c for _, c in size["buckets"]) or 1
    add("salmon", "top", f"""
  <h2 class="title rise" style="--i:0">How big is a {e(FIRST)} {MR}?</h2>
  <h2 class="mega rise" style="--i:1">{num(size["median"])}</h2>
  <h3 class="rise" style="--i:2">lines, median</h3>
  <div class="hist rise" style="--i:3">{"".join(f'<div><span>{e(k)}</span><i style="width:{100 * v / top_bucket:.1f}%;--k:{k_i}"></i><b>{v}</b></div>' for k_i, (k, v) in enumerate(size["buckets"]))}</div>
  <p class="small rise" style="--i:4">Lines added plus deleted. Mean {n(size["mean"])}, 90th percentile {n(size["p90"])}. {size["under_100"]}% came in under 100 lines.</p>""")

    ru = "".join(f'<li><a href="{e(m["url"])}" target="_blank" rel="noopener">{e(m["title"])}</a><span>{n(m["size"])} lines · {e(label(m["repo"]))}</span></li>' for m in size["runners_up"])
    add("salmon", "top", f"""
  <p class="kicker rise" style="--i:0">Your heaviest lift</p>
  <h2 class="{"big" if len(big["short_title"]) <= 40 else "title"} rise" style="--i:1">{e(big["short_title"])}</h2>
  <div class="trio rise" style="--i:2">
    <div><b class="plus">+{n(big["add"])}</b><span>added</span></div>
    <div><b class="minus">−{n(big["dele"])}</b><span>deleted</span></div>
    <div><b>{n(big["files"])}</b><span>files</span></div>
  </div>
  <p class="rise" style="--i:3">{e(label(big["repo"]))}, merged {e(big["merged"])}. {link(big["url"], "Open it")}</p>
  {f'<p class="sub rise" style="--i:4">Runners-up</p><ol class="links rise" style="--i:5">{ru}</ol>' if ru else ""}""")

    sm = size["smallest"]
    tied = (f"{size['smallest_n']} {MRS} tied for smallest. Sometimes one line is the whole job." if size["smallest_n"] > 1
            else "Small and precise.")
    add("teal", "corners", f"""
  <p class="kicker rise" style="--i:0">And your lightest touch</p>
  <h2 class="mega rise" style="--i:1">{n(sm[0]["size"])}</h2>
  <h3 class="rise" style="--i:2">{"line" if sm[0]["size"] == 1 else "lines"}</h3>
  <p class="rise" style="--i:3">{tied}</p>
  <ol class="links rise" style="--i:4">{"".join(f'<li><a href="{e(m["url"])}" target="_blank" rel="noopener">{e(m["title"])}</a><span>{e(label(m["repo"]))} · merged {e(m["merged"])}</span></li>' for m in sm[:3])}</ol>""")

mt = S["merge_time"]
work_start, work_end = mt["work_hours"]
workday = work_end - work_start
clock = lambda h: fmt_hour(h).replace(" ", "\u00a0")
# Past two full workdays, hours stop meaning much to a reader, so switch to workdays.
if mt["median_work_hours"] < 2 * workday:
    merge_txt, merge_unit = f'{mt["median_work_hours"]:g}<small>h</small>', "work hours, median"
else:
    merge_txt, merge_unit = f'{round(mt["median_work_hours"] / workday, 1):g}<small>d</small>', "workdays, median"
add("lime", "bottomring", f"""
  <p class="kicker rise" style="--i:0">Open to merged in</p>
  <h2 class="mega rise" style="--i:1">{merge_txt}</h2>
  <h3 class="rise" style="--i:2">{merge_unit}</h3>
  <p class="rise" style="--i:3">Counting only {clock(work_start)}–{clock(work_end)} on weekdays, so nights and weekends don't count against you. <b>{mt["same_day_pct"]}%</b> of your {MR_LONG}s merged the same day you opened them.</p>""")

add("salmon", "top", f"""
  <h2 class="title rise" style="--i:0">Your top kinds of work</h2>
  <p class="sub rise" style="--i:1">From the conventional-commit prefix on each merged {MR} title</p>
  <ol class="genres">{"".join(f'<li class="rise{" first" if i == 1 else ""}" style="--i:{i + 1}"><span>{i}</span><b>{e(k)}</b><em>{v}</em></li>' for i, (k, v) in enumerate(S["types"][:5], 1))}</ol>""")

if len(S["scopes"]) >= 3:
    add("lav", "violet", f"""
  <h2 class="title rise" style="--i:0">Your top features</h2>
  <p class="sub rise" style="--i:1">The scope in feat(…) and fix(…), by merged {MRS}</p>
  <ol class="genres lav">{"".join(f'<li class="rise{" first" if i == 1 else ""}" style="--i:{i + 1}"><span>{i}</span><b>{e(k)}</b><em>{v}</em></li>' for i, (k, v) in enumerate(S["scopes"][:5], 1))}</ol>""")

if rv["humans"]:
    add("lav", "shapes", f"""
  <h2 class="big rise" style="--i:0">You and your teammates had chemistry</h2>
  <p class="rise" style="--i:1">You reviewed <b>{n(rv["humans"])}</b> {MR_LONG}s for <b>{plural(rv["people"], "teammate")}</b>. Code that wasn't yours, made better.</p>""")
    bot_note = (f'<p class="small rise" style="--i:7">Plus {plural(rv["bots"], "bot " + MR)} ({e(", ".join(rv["bot_names"]))}) you reviewed, kept out of these numbers.</p>'
                if rv["bots"] else "")
    add("lav", "violet", f"""
  <h2 class="title rise" style="--i:0">Who you reviewed most</h2>
  {bars(rv["top_people"])}
  <div class="duo rise" style="--i:6">
    <div><b>{num(rv["approved"])}</b><span>approvals</span></div>
    <div><b>{num(rv["comments"])}</b><span>review comments</span></div>
  </div>
  {bot_note}""")
    md = rv["most_discussed"]
    if md["comments"] >= 5:
        quip = "That's not a review, that's a pairing session." if md["comments"] >= 25 else "Thorough."
        add("salmon", "bottomring", f"""
  <p class="kicker rise" style="--i:0">Your deepest review</p>
  <h2 class="mega rise" style="--i:1">{num(md["comments"])}</h2>
  <h3 class="rise" style="--i:2">comments on one {MR}</h3>
  <p class="rise" style="--i:3">{e(md["name"])}'s <b>{e(md["title"])}</b>. {quip}</p>
  <p class="rise" style="--i:4">{link(md["url"], "See the thread")}</p>""")

if tix and tix["resolved"]:
    proj = tix["projects"]
    board = f"On the {e(tix['sources'][0])} board" if len(tix["sources"]) == 1 else "Tickets done"
    # Some trackers can't say who wrote a ticket (reported is null): then the line is left out rather than showing 0.
    wrote = f"You also wrote {plural(tix['reported'], 'ticket')} yourself." if tix["reported"] is not None else ""
    proj_line = (f" {proj[0][1]} in {e(proj[0][0])}, {proj[1][1]} in {e(proj[1][0])}." if len(proj) > 1 else "")
    cycle = f" Median of {tix['median_cycle_days']:g} days from created to done." if tix["median_cycle_days"] is not None else ""
    add("lime", "top", f"""
  <p class="kicker rise" style="--i:0">{board}</p>
  <h2 class="mega rise" style="--i:1">{num(tix["resolved"])}</h2>
  <h3 class="rise" style="--i:2">tickets done</h3>
  {bars(tix["types"][:5], False)}
  <p class="small rise" style="--i:7">{wrote}{cycle}{proj_line}</p>""")
    if len(tix["epics"]) >= 3:
        add("lav", "violet", f"""
  <h2 class="title rise" style="--i:0">Your top epics</h2>
  <p class="sub rise" style="--i:1">Tickets you closed under each epic</p>
  <ol class="albums">{"".join(f'<li class="rise" style="--i:{i + 1}"><span>{i}</span><div><b>{e(k)}</b><em>{plural(v, "ticket")}</em></div></li>' for i, (k, v) in enumerate(tix["epics"], 1))}</ol>""")

hour_labels = [{0: "12a", 6: "6a", 12: "12p", 18: "6p"}.get(h, "") for h in range(24)]
wellbeing = " Healthy." if t["late_pct"] <= 5 and t["weekend_days"] <= 10 else ""
add("teal", "corners", f"""
  <p class="kicker rise" style="--i:0">Your working hours</p>
  <h2 class="big rise" style="--i:1">{e(t["peak_day"])}s,<br>{fmt_hour(t["peak_hour"])}</h2>
  {columns(t["hours"], hour_labels, t["peak_hour"])}
  <p class="rise" style="--i:3">Your busiest day and hour across {n(t["events"])} {"pushes, comments, approvals and merges" if "GitLab" in S["hosts"] else MRS + ", merges and reviews"}. {t["late_pct"]}% landed after 9 PM, and you worked {plural(t["weekend_days"], "weekend day")} all year.{wellbeing}</p>""")

add("salmon", "top", f"""
  <h2 class="mega rise" style="--i:0">{num(t["active_days"])}</h2>
  <h3 class="rise" style="--i:1">days you showed up</h3>
  <p class="rise" style="--i:2">Your longest run: <b>{t["workday_streak"]} workdays in a row</b>, ending {e(t["workday_streak_end"])}.</p>""")

if ai:
    projects = "".join(f'<li><b>{e(p)}</b> · {n(c)}</li>' for p, c in ai["projects"][:3])
    one_tool = ai["tools"][0][0] if len(ai["tools"]) == 1 else None
    short_name = one_tool.replace("Claude Code", "Claude") if one_tool else "AI"
    add("teal", "corners", f"""
  <p class="kicker rise" style="--i:0">You and {"" if one_tool else "your "}{e(short_name)}</p>
  <h2 class="mega{" long" if ai["prompts"] >= 10000 else ""} rise" style="--i:1">{num(ai["prompts"])}</h2>
  <h3 class="rise" style="--i:2">prompts{" to " + e(one_tool) if one_tool else ""}</h3>
  <div class="trio rise" style="--i:3">
    <div><b>{n(ai["active_days"])}</b><span>days with {e(short_name)}</span></div>
    <div><b>{n(ai["busiest_day_n"])}</b><span>prompts on your busiest day</span></div>
    <div><b>{ai["per_merge"]:g}</b><span>prompts per merged {MR}</span></div>
  </div>
  {"" if one_tool else bars(ai["tools"], False)}
  <p class="rise" style="--i:4">Your busiest day was {e(ai["busiest_day"])}.{" Most of your asking happened in:" if projects else ""}</p>
  {f'<ol class="links rise" style="--i:5">{projects}</ol>' if projects else ""}
  {f'<p class="small rise" style="--i:6">Plus {n(ai["slash_commands"])} slash commands, not counted as prompts.</p>' if ai["slash_commands"] is not None else ""}""")

if tok:
    cache_pct = round(100 * tok["cache_read"] / tok["total"])
    top_model = (tok["top_model"] or "").removeprefix("claude-")
    breakdown = bars(tok["by_agent"], fmt=short) if len(tok["by_agent"]) > 1 else ""
    claude_note = (f" Claude Code's count covers the {plural(tok['claude_days'], 'day')} of session logs still on this computer; "
                   "it deletes old logs (after 30 days by default), so the real total is higher.") if tok["claude_days"] is not None else ""
    add("lav", "shapes", f"""
  <p class="kicker rise" style="--i:0">{"Your AI agents" if len(tok["agents"]) > 1 else e(tok["agents"][0])} read and wrote</p>
  <h2 class="mega rise" style="--i:1">{big_num(tok["total"])}</h2>
  <h3 class="rise" style="--i:2">tokens</h3>
  <div class="trio rise" style="--i:3">
    <div><b>{short(tok["output"])}</b><span>tokens written back</span></div>
    <div><b>{cache_pct}%</b><span>re-read from cache</span></div>
    {f'<div><b>{e(top_model)}</b><span>your most-used model</span></div>' if top_model else ""}
  </div>
  {breakdown}
  <p class="small rise" style="--i:9">Input, output and cache tokens from {e(and_list(tok["agents"]))}, added together.{claude_note}</p>""")


# ---------- engineering status: the first archetype whose test passes ----------
def svg(paths, dots=()):
    faint = "".join(f'<path d="{p}" stroke="url(#ir)" stroke-width="30" opacity=".18"/>' for p in paths)
    solid = "".join(f'<path class="draw" pathLength="1" d="{p}" stroke="url(#ir)" stroke-width="14"/>' for p in paths)
    circles = "".join(f'<circle cx="{x}" cy="{y}" r="11" fill="{"#b9b1ff" if y < 100 else "#e8473b"}"/>' for x, y in dots)
    return f"""<svg class="merge rise" style="--i:2" viewBox="0 0 200 200" aria-hidden="true">
    <defs><linearGradient id="ir" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#e8473b"/><stop offset=".35" stop-color="#2fb24c"/><stop offset=".65" stop-color="#3a7bea"/><stop offset="1" stop-color="#b9b1ff"/></linearGradient></defs>
    <g fill="none" stroke-linecap="round" stroke-linejoin="round">{faint}{solid}</g>{circles}</svg>"""


ratio, reviews_n, merged_n = rv["ratio"], rv["humans"], mrs["merged"]
STATUSES = [
    ("Force Multiplier", reviews_n >= 40 and ratio >= 1.5,
     f"You reviewed {n(reviews_n)} teammates' {MR_LONG}s and merged {n(merged_n)} of your own: <b>{ratio} reviews for every merge</b>. A lot of your best work shipped under other people's names.",
     svg(["M100 185 V15", "M100 185 V125 C100 95 40 95 40 60 V15", "M100 185 V125 C100 95 160 95 160 60 V15"], [(100, 185), (40, 15), (100, 15), (160, 15)])),
    ("Night Owl", t["late_pct"] >= 20,
     f"<b>{t['late_pct']}%</b> of your activity landed after 9 PM. The best ideas show up when everyone else logs off.",
     svg(["M120 30 A72 72 0 1 0 175 135 A58 58 0 0 1 120 30 Z"], [(45, 45), (75, 20)])),
    ("Two-Way Street", reviews_n >= 40 and 0.75 <= ratio < 1.5,
     f"Why only ship when you can also unblock? You reviewed {n(reviews_n)} teammates' {MR_LONG}s and merged {n(merged_n)} of your own: <b>{ratio} reviews for every merge</b>.",
     svg(["M70 185 V120 C70 90 130 95 130 65 V15", "M130 185 V120 C130 90 70 95 70 65 V15"], [(70, 15), (130, 15), (70, 185), (130, 185)])),
    ("Shipping Machine", merged_n >= 250 or (merged_n >= 100 and ratio < 0.75),
     f"<b>{n(merged_n)}</b> {MR_LONG}s merged, {mt['same_day_pct']}% of them the same day you opened them. You don't wait for the train, you are the train.",
     svg(["M40 160 L100 115 L160 160", "M40 115 L100 70 L160 115", "M40 70 L100 25 L160 70"])),
    *([("The Surgeon", merged_n >= 30 and size["median"] < 60,
     f"Your median {MR} was just <b>{size['median']} lines</b>. Small, precise cuts that reviewers love.",
     svg(["M30 100 H85", "M140 45 V155", "M115 100 H170"])),
    ("The Architect", big["size"] >= 10000 or size["mean"] >= 1000,
     f"Your biggest {MR} changed <b>{n(big['size'])} lines</b> across {n(big['files'])} files. Some people fix things; you move foundations.",
     svg(["M20 185 V125 H60 V70 H100 V20 H140 V95 H180 V185"]))] if size else []),
    ("The Explorer", rep["total"] >= 15,
     f"You left fingerprints on <b>{rep['total']} repos</b>. There's no corner of the codebase you won't walk into.",
     svg(["M100 100 L35 40", "M100 100 L165 40", "M100 100 L30 150", "M100 100 L170 150", "M100 100 L100 185"], [(35, 40), (165, 40), (30, 150), (170, 150), (100, 185)])),
    ("Early Bird", t["peak_hour"] <= 8,
     f"Your busiest hour was <b>{fmt_hour(t['peak_hour'])}</b>. The codebase is quietest at dawn, and you know it.",
     svg(["M15 150 H185", "M45 150 A55 55 0 0 1 155 150", "M100 60 V30", "M45 85 L28 68", "M155 85 L172 68"])),
    ("Steady Builder", True,
     f"{n(merged_n)} {MR_LONG}s merged over {t['active_days']} active days. No drama, just a year of showing up and shipping.",
     svg(["M30 170 H170", "M50 130 H150", "M70 90 H130", "M90 50 H110"])),
]
earned = [s for s in STATUSES if s[1]]
status, _, status_line, status_art = earned[0]
also = [s[0] for s in earned[1:] if s[0] != "Steady Builder"][:2]
add("lav", "violet", f"""
  <p class="kicker center rise" style="--i:0">Your engineering status</p>
  <h2 class="big center rise" style="--i:1">{e(status)}</h2>
  {status_art}
  <p class="center rise" style="--i:3">{status_line}</p>
  {f'<p class="small center rise" style="--i:4">Also in the running: {e(" and ".join(also))}.</p>' if also else ""}""")

summary_text = "\n".join([
    f"{NAME} · {YEAR} Wrapped" + (f" ({S['company']} engineering)" if S.get("company") else ""),
    f"{n(merged_n)} {MR_LONG}s merged ({n(mrs['opened'])} opened)",
    *([f"+{n(lines['added'])} / −{n(lines['deleted'])} lines · median {MR} {size['median']} lines"] if size else []),
    *([f"{n(reviews_n)} teammates' {MRS} reviewed · {n(rv['approved'])} approvals · {n(rv['comments'])} comments"] if reviews_n else []),
    *([f"{n(tix['resolved'])} {' and '.join(tix['sources'])} tickets done"] if tix else []),
    *([f"{n(ai['prompts'])} prompts to {and_list([name for name, _ in ai['tools']])}"] if ai else []),
    *([f"{short(tok['total'])} AI tokens ({', '.join(tok['agents'])})"] if tok else []),
    "Top repos: " + ", ".join(label(r["repo"]) for r in rep["top"][:3]),
    *([f"Biggest {MR}: {big['title']} ({n(big['size'])} lines)"] if size else []),
    f"Engineering status: {status}",
])
cells = [(f"{MRS} merged", merged_n), (f"{MRS} reviewed", reviews_n)]
cells += [("Lines written", lines["added"])] if lines["measured_mrs"] else []
cells += [("Tickets done", tix["resolved"])] if tix else []
cells += [(f"{ai_name.removesuffix(' agents')} prompts", ai["prompts"])] if ai else []
if len(cells) % 2:
    cells.append(("Active days", t["active_days"]))  # fills the two-column grid's empty spot
# The share image (drawn by drawStory in template.html) and the X post reuse the card's numbers.
share_stats = cells[:4]
lower = lambda label: label if label[:2].isupper() else label.lower()  # "PRs merged" stays, "Lines written" -> "lines written"
x_post = (f"My {YEAR} Wrapped: " + ", ".join(f"{n(v)} {lower(k)}" for k, v in share_stats) + f". Engineering status: {status}.")[:270]
share_data = dict(name=NAME, year=YEAR, status=status, stats=share_stats, repos=[label(r["repo"]) for r in rep["top"][:3]])
share_json = json.dumps(share_data).replace("</", "<\\/")  # a name containing </script> must not end the tag early
# Top three, not five: the card has to fit one phone screen along with the share buttons.
second_list = (("Top features", [k for k, _ in S["scopes"][:3]]) if len(S["scopes"]) >= 3
               else ("Top people reviewed", [k for k, _ in rv["top_people"][:3]]) if rv["top_people"] else ("Kinds of work", [k for k, _ in S["types"][:3]]))
add("salmon", "none", f"""
  <h2 class="title center rise" style="--i:0">Your year in code</h2>
  <div class="card rise" style="--i:1">
    <div class="card-art"><div class="disc small-disc"><span>{YEAR}</span></div></div>
    <div class="card-grid">
      <div><small>Top repos</small><ol>{"".join(f"<li>{e(label(r['repo']))}</li>" for r in rep["top"][:3])}</ol></div>
      <div><small>{e(second_list[0])}</small><ol>{"".join(f"<li>{e(k)}</li>" for k in second_list[1])}</ol></div>
      {"".join(f"<div><small>{e(k)}</small><b>{n(v)}</b></div>" for k, v in cells)}
    </div>
    <div class="card-foot"><span>{e(NAME)}</span><span>{e(status.upper())}</span></div>
  </div>
  <div class="share-row rise" style="--i:2">
    <button id="share-img" class="share" type="button">Share image</button>
    <a id="share-x" class="share alt" href="https://x.com/intent/post?text={e(urllib.parse.quote(x_post))}" target="_blank" rel="noopener">Post on X</a>
    <button id="copy" class="share alt" type="button" data-text="{e(summary_text)}">Copy text</button>
  </div>
  <script type="application/json" id="share-data">{share_json}</script>""", "scrolly")

sc = S["scope"]
scope_bits = ([f"GitHub repos in {e(', '.join(sc['github_orgs']))}" if sc["github_orgs"] else "all your GitHub repos"] if "GitHub" in S["hosts"] else []) \
    + ([f"GitLab projects under {e(', '.join(sc['gitlab_groups']))}" if sc["gitlab_groups"] else f"all your projects on {e(sc['gitlab_host'])}"] if "GitLab" in S["hosts"] else []) \
    + [e(h) for h in S["hosts"] if h not in ("GitHub", "GitLab")] \
    + ([f"Jira on {e(sc['jira_site'])}" if b == "Jira" else e(b) for b in tix["sources"]] if tix else [])
excl = f" Anything matching {e(', '.join(sc['exclude']))} is left out." if sc["exclude"] else ""
receipts = [
    f"<b>Scope.</b> {'; '.join(scope_bits)}.{excl}",
    f"<b>{MR_LONG.capitalize()}s.</b> Ones you authored and opened in {YEAR}: {n(mrs['opened'])} opened, {n(merged_n)} merged, {mrs['closed']} closed without merging, {mrs['open']} still open. Lines, files and commits count merged ones only.",
    *([f"<b>{MR} size.</b> Lines added plus deleted." + (f" {plural(size['zero_line'], 'merged ' + MR)} changed only binary files and {'is' if size['zero_line'] == 1 else 'are'} left out of the size stats." if size["zero_line"] else "")] if size else []),
    f"<b>Repos.</b> Distinct repos you {'pushed to or ' if 'GitLab' in S['hosts'] else ''}opened {'an' if MR == 'MR' else 'a'} {MR} in. Repos with the same name on two hosts count once.",
    f"<b>Code review.</b> {MRS} by someone else that you approved or commented on, opened in {YEAR} (GitLab: activity during {YEAR}). Bot {MRS} are counted apart.",
    f"<b>Time to merge.</b> Working hours between opening and merging: {clock(work_start)}–{clock(work_end)}, Monday to Friday, in {e(S['timezone'])}. Public holidays still count as workdays.",
    f"<b>Kinds of work.</b> The conventional-commit prefix in each merged {MR} title (feat, fix, perf…). Titles without one are sorted by keyword.",
    f"<b>Working hours.</b> {'GitLab activity events plus ' if 'GitLab' in S['hosts'] else ''}{MR}, merge and review times. The streak skips weekends; a missed weekday breaks it.",
    f"<b>Engineering status.</b> The first of {len(STATUSES)} archetypes whose rule your numbers meet, checked in a fixed order.",
]
if tix:
    receipts.insert(-3, f"<b>Tickets.</b> Tickets assigned to you and moved to done in {YEAR}, from {e(' and '.join(tix['sources']))}."
                    + (f" \"Wrote\" means you reported it in {YEAR}." if tix["reported"] is not None else ""))
if ai:
    asked_from = {"Claude Code": "Claude Code's local history (slash commands left out)", "Codex": "Codex's local history (slash commands left out)",
                  "Cursor": "messages you sent in Cursor conversations started that year, from its local database"}
    receipts.append(f"<b>Prompts.</b> What you typed into your AI tools in {YEAR}: " + "; ".join(asked_from[name] for name, _ in ai["tools"]) + ".")
if tok:
    sources_ = {"Claude Code": "its session logs still on this computer", "OpenCode": "its local database",
                "Cursor": "your usage export from cursor.com (Cursor keeps no token counts on disk)",
                "Codex": "the running totals in its session logs"}
    receipts.append(f"<b>AI tokens.</b> Input, output, reasoning and cache tokens for every response in {YEAR}, added across agents: "
                    + "; ".join(f"{e(a)} from {sources_[a]}" for a in tok["agents"]) + ".")
add("dark", "none", f"""
  <h2 class="title rise" style="--i:0">The receipts</h2>
  <p>Every number here comes straight from the APIs, pulled {e(S["generated"])}. Times are in {e(S["timezone"])}.</p>
  <ul class="receipts">{"".join(f"<li>{r}</li>" for r in receipts)}</ul>""", "scrolly")

FX = {"none": "", "ring": '<i class="b ring"></i>', "top": '<i class="b wash"></i>', "bottomring": '<i class="b wash low"></i>',
      "corners": '<i class="b blob c1"></i><i class="b blob c2"></i>', "violet": '<i class="b glow"></i>',
      "shapes": '<i class="b glow"></i><i class="b ring mini r1"></i><i class="b ring mini r2"></i>'}
html_slides = "\n".join(
    f'<section class="slide t-{th} {cls}" aria-label="Slide {i + 1} of {len(slides)}"><div class="fx">{FX[fx]}</div><div class="in">{body}</div></section>'
    for i, (th, fx, body, cls) in enumerate(slides))
segs = "".join(f'<button type="button" aria-label="Go to slide {i + 1}"><i></i></button>' for i in range(len(slides)))
page = (open(HERE / "template.html").read()
        .replace("{{TITLE}}", e(f"{NAME}'s {YEAR} Wrapped")).replace("{{YEAR}}", str(YEAR))
        .replace("{{SLIDES}}", html_slides).replace("{{SEGS}}", segs).replace("{{COUNT}}", str(len(slides))))
open(ROOT / "wrapped.html", "w").write(page)
print(f"Wrote {ROOT / 'wrapped.html'}: {len(slides)} slides, status \"{status}\". Open it in a browser.")
