"""Helpers every source shares: running a CLI, calling an HTTP API, paging, and reading secrets."""
import calendar, json, os, subprocess, sys, urllib.error, urllib.parse, urllib.request


def run_json(cmd):
    """Run a CLI that prints JSON. glab --paginate prints one array per page back to back, so pages are joined."""
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.PIPE)
    except FileNotFoundError:
        sys.exit(f"'{cmd[0]}' is not installed. Install it, log in, and run fetch again (or remove that source from config.json).")
    except subprocess.CalledProcessError as e:
        sys.exit(f"This command failed:\n  {' '.join(cmd)}\n{e.stderr.strip()}\nCheck that you're logged in ({cmd[0]} auth status) and the config values are right.")
    dec, i, pages = json.JSONDecoder(), 0, []
    while i < len(out):
        if out[i].isspace():
            i += 1
            continue
        page, i = dec.raw_decode(out, i)
        pages.append(page)
    if len(pages) == 1:
        return pages[0]
    return [x for p in pages for x in p]


def month_ranges(year):
    """GitHub search returns at most 1,000 results per query, so queries go one month at a time."""
    return [f"{year}-{m:02d}-01..{year}-{m:02d}-{calendar.monthrange(year, m)[1]}" for m in range(1, 13)]




def need_env(name, where):
    """A secret from the environment, or a stop that says which variable is missing and where to get it."""
    value = os.environ.get(name)
    if not value:
        sys.exit(f"Set {name} first ({where}), or remove that section from config.json.")
    return value


def http_json(url, headers=None, method="GET", body=None):
    """One JSON request. Sources call it as common.http_json so tests can swap in canned answers."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Accept": "application/json", **({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(req) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        parts = urllib.parse.urlparse(url)
        sys.exit(f"{parts.netloc} said {e.code} for {parts.path}: {e.read()[:300]!r}\nCheck the token and the config values for this source.")


def page_through(first_url, get, items_of, next_of):
    """Every item across pages: get(url) fetches a page, items_of(page) lists it, next_of(page) is the next URL or None."""
    out, url = [], first_url
    while url:
        page = get(url)
        out += items_of(page)
        url = next_of(page)
    return out


def tickets_from(done, reported):
    """One shared-shape Ticket per key. `done` holds tickets assigned to you and finished in the year; `reported` holds
    ones you wrote. A ticket in both counts as done and as written by you."""
    by_key = {t["key"]: t | {"done": True, "reported_by_me": False} for t in done}
    for t in reported:
        by_key.setdefault(t["key"], t | {"done": False, "resolved": None})["reported_by_me"] = True
    return list(by_key.values())
