#!/usr/bin/env python3
"""Shared helpers. These scripts never call X and never open the linked sites.

X data arrives only as result files an agent saved from the x MCP tools.
Source posts are read from the chatsite-feed JSON (local file, or the public
raw URL if that file is missing). No secrets are stored here.
"""
import fcntl
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JST = timezone(timedelta(hours=9))

ROUND_HARD_MAX = 15
BATCH_HARD_MAX = 25

DEFAULTS = {
    "source_feed_path": "/workspace/chatsite-feed/data/chatsite-feed.json",
    "source_feed_url": "https://raw.githubusercontent.com/zeichi126-dot/chatsite-feed/main/data/chatsite-feed.json",
    "require_japanese": True,
    "exclude_self_quotes": True,
    "promo_hashtags": [],
    "promo_profile_keywords": [],
    "promo_phrases": [],
    "exclude_phrases": [],
    "max_results": 25,
    "max_pages_per_post": 1,
    "promo_burst_minutes": 30,
    "promo_burst_long_minutes": 120,
    "promo_burst_long_min_accounts": 3,
    "max_quotes": 5000,
    "max_feed_bytes": 19_500_000,
    "budget": {
        "daily_calls": 150,
        "max_calls_per_round": 15,
        "max_calls_per_run": 15,
        "account_reserve": 300,
    },
}

READS_RE = re.compile(
    r"X reads left for this user:\s*(\d+) of (\d+) this minute.*?(\d+) of (\d+) today",
    re.S,
)
FULL_TEXT_RE = re.compile(r"Full text:\s*(\S+?\.txt)")
TERMINAL_SEEN = {
    "minor", "voyeur", "phrase", "foreign", "retweet", "self", "ordinary",
    "missing", "unresolved", "feed",
}


def root_dir():
    return os.environ.get("CHATSITE_QUOTE_FEED_ROOT") or DEFAULT_ROOT


def p(*parts):
    return os.path.join(root_dir(), *parts)


def state_dir():
    return p("state")


def config_file():
    return p("config.json")


def state_file():
    return p("state", "state.json")


def sources_file():
    return p("state", "sources.json")


def quotes_file():
    return p("state", "quotes.json")


def seen_file():
    return p("state", "seen.json")


def plan_file():
    return p("state", "plan.json")


def feed_file():
    return p("data", "chatsite-quote-feed.json")


def lock_file():
    return p("state", ".lock")


def now_utc():
    return datetime.now(timezone.utc)


def jst_iso(dt):
    return dt.astimezone(JST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def parse_iso(s):
    if not s:
        return None
    s = str(s).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        s2 = re.sub(r"\.\d+", "", s)
        try:
            return datetime.fromisoformat(s2)
        except ValueError:
            return None


def snowflake_time(sid):
    try:
        n = int(sid)
    except (TypeError, ValueError):
        return None
    if n < 10 ** 15:
        return None
    ms = (n >> 22) + 1288834974657
    return datetime.fromtimestamp(ms / 1000.0, timezone.utc)


def as_int(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v)
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    return None


class Lock:
    def __enter__(self):
        os.makedirs(state_dir(), exist_ok=True)
        self.f = open(lock_file(), "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def _atomic_write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def dump_lines(obj_dict):
    keys = sorted(obj_dict.keys(), key=lambda s: int(s) if str(s).isdigit() else str(s))
    if not keys:
        return "{}\n"
    lines = [
        json.dumps(k, ensure_ascii=False) + ": " + json.dumps(obj_dict[k], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for k in keys
    ]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def _str_list(value):
    out = []
    for item in value or []:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
    return out


def normalize_config(raw):
    cfg = dict(DEFAULTS)
    raw = raw or {}
    for k, v in raw.items():
        if k == "budget" and isinstance(v, dict):
            b = dict(DEFAULTS["budget"])
            b.update(v)
            cfg["budget"] = b
        else:
            cfg[k] = v
    cfg["source_feed_path"] = str(cfg.get("source_feed_path") or DEFAULTS["source_feed_path"])
    cfg["source_feed_url"] = str(cfg.get("source_feed_url") or DEFAULTS["source_feed_url"])
    cfg["promo_hashtags"] = _str_list(cfg.get("promo_hashtags"))
    cfg["promo_profile_keywords"] = _str_list(cfg.get("promo_profile_keywords"))
    cfg["promo_phrases"] = _str_list(cfg.get("promo_phrases"))
    cfg["exclude_phrases"] = _str_list(cfg.get("exclude_phrases"))
    cfg["require_japanese"] = bool(cfg.get("require_japanese", True))
    cfg["exclude_self_quotes"] = bool(cfg.get("exclude_self_quotes", True))
    cfg["max_results"] = max(1, min(BATCH_HARD_MAX, int(cfg["max_results"])))
    cfg["max_pages_per_post"] = max(1, int(cfg["max_pages_per_post"]))
    cfg["promo_burst_minutes"] = max(1, float(cfg["promo_burst_minutes"]))
    cfg["promo_burst_long_minutes"] = max(1, float(cfg.get("promo_burst_long_minutes") or 120))
    cfg["promo_burst_long_min_accounts"] = max(2, int(cfg.get("promo_burst_long_min_accounts") or 3))
    cfg["max_quotes"] = max(1, int(cfg["max_quotes"]))
    cfg["max_feed_bytes"] = max(1000, int(cfg["max_feed_bytes"]))
    b = cfg["budget"]
    b["daily_calls"] = max(0, int(b["daily_calls"]))
    b["max_calls_per_round"] = max(1, min(ROUND_HARD_MAX, int(b["max_calls_per_round"])))
    b["max_calls_per_run"] = max(1, int(b["max_calls_per_run"]))
    b["account_reserve"] = max(0, int(b["account_reserve"]))
    return cfg


def load_config():
    return normalize_config(_read_json(config_file(), {}))


def default_state(cfg=None):
    return {
        "version": 1,
        "budget": {
            "utc_day": None,
            "used": 0,
            "reads_left_today": None,
            "reads_left_minute": None,
            "observed_at": None,
            "history": {},
        },
        "run": None,
        "last_sync_at": None,
        "source_feed_origin": None,
        "quoter_sources": {},
        "excluded_counts": {
            "minor": 0, "voyeur": 0, "phrase": 0, "foreign": 0,
            "retweet": 0, "self": 0, "ordinary": 0,
        },
        "errors": [],
        "stats": {"runs": []},
    }


def load_all(cfg=None):
    cfg = cfg or load_config()
    st = _read_json(state_file(), None) or default_state(cfg)
    st.setdefault("errors", [])
    st.setdefault("stats", {"runs": []})
    st.setdefault("excluded_counts", {})
    for k in ("minor", "voyeur", "phrase", "foreign", "retweet", "self", "ordinary"):
        st["excluded_counts"].setdefault(k, 0)
    st.setdefault("quoter_sources", {})
    st.setdefault("budget", default_state(cfg)["budget"])
    st.setdefault("last_sync_at", None)
    sources = _read_json(sources_file(), {})
    quotes = _read_json(quotes_file(), {})
    seen = _read_json(seen_file(), {})
    return st, sources, quotes, seen


def save_all(st, sources, quotes, seen):
    os.makedirs(state_dir(), exist_ok=True)
    _atomic_write(state_file(), json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    _atomic_write(sources_file(), dump_lines(sources))
    _atomic_write(quotes_file(), dump_lines(quotes))
    _atomic_write(seen_file(), dump_lines(seen))


def budget_roll(st, now=None):
    now = now or now_utc()
    day = now.strftime("%Y-%m-%d")
    b = st.setdefault("budget", {})
    if b.get("utc_day") != day:
        if b.get("utc_day"):
            b.setdefault("history", {})[b["utc_day"]] = b.get("used", 0)
            for d in sorted(b["history"])[:-14]:
                del b["history"][d]
        b["utc_day"] = day
        b["used"] = 0
        b["reads_left_today"] = None
        b["reads_left_minute"] = None
    return b


def block_reason(st, cfg, now=None):
    b = budget_roll(st, now)
    left = b.get("reads_left_today")
    if left is not None and int(left) < int(cfg["budget"]["account_reserve"]):
        return "account-reserve"
    if int(cfg["budget"]["daily_calls"]) - int(b.get("used") or 0) <= 0:
        return "budget"
    return None


def budget_remaining_today(st, cfg, now=None):
    if block_reason(st, cfg, now):
        return 0
    b = budget_roll(st, now)
    return max(0, int(cfg["budget"]["daily_calls"]) - int(b.get("used") or 0))


def minute_cap(st, now):
    b = st.get("budget") or {}
    if b.get("reads_left_minute") is None:
        return None
    obs = parse_iso(b.get("observed_at"))
    if obs is None or (now - obs).total_seconds() > 55:
        return None
    return int(b["reads_left_minute"])


def extract_json_values(s):
    dec = json.JSONDecoder()
    vals = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] not in "{[":
            i += 1
            continue
        try:
            obj, end = dec.raw_decode(s, i)
        except json.JSONDecodeError:
            i += 1
            continue
        vals.append(obj)
        i = end
    return vals


def _richness(post):
    score = 0
    if isinstance(post, dict):
        if post.get("entities"):
            score += 4
        if post.get("public_metrics"):
            score += 2
        if post.get("author_id"):
            score += 1
        if post.get("created_at"):
            score += 1
        if post.get("note_post") or post.get("note_tweet"):
            score += 2
        if post.get("text"):
            score += 1
    return score


def _merge_post(a, b):
    if _richness(b) > _richness(a):
        a, b = b, a
    out = dict(a)
    for k, v in b.items():
        if out.get(k) in (None, "", [], {}):
            out[k] = v
    return out


def merge_x_payloads(vals):
    datas, errors, users, tweets, metas = [], [], [], [], []
    saw = False
    for v in vals:
        if isinstance(v, list):
            if v and all(isinstance(x, dict) and "id" in x for x in v):
                datas.append(v)
                saw = True
            continue
        if not isinstance(v, dict):
            continue
        if not any(k in v for k in ("data", "meta", "errors", "includes")):
            continue
        saw = True
        d = v.get("data")
        if isinstance(d, dict):
            datas.append([d])
        elif isinstance(d, list):
            datas.append(d)
        if v.get("errors"):
            err = v["errors"]
            errors.extend(err if isinstance(err, list) else [err])
        inc = v.get("includes") or {}
        if isinstance(inc, dict):
            if inc.get("users"):
                users.extend(inc["users"])
            tweets.extend(inc.get("tweets") or [])
            tweets.extend(inc.get("posts") or [])
        if isinstance(v.get("meta"), dict):
            metas.append(v["meta"])
    if not saw:
        return None
    by_id = {}
    order = []
    for batch in datas:
        for post in batch:
            if not isinstance(post, dict) or "id" not in post:
                continue
            pid = str(post["id"])
            if pid not in by_id:
                order.append(pid)
                by_id[pid] = post
            else:
                by_id[pid] = _merge_post(by_id[pid], post)
    meta = {}
    for m in metas:
        meta.update(m)
    user_by_id = {}
    for u in users:
        if isinstance(u, dict) and u.get("id") is not None:
            user_by_id[str(u["id"])] = u
    tweet_by_id = {}
    for t in tweets:
        if isinstance(t, dict) and t.get("id") is not None:
            tweet_by_id[str(t["id"])] = t
    return {
        "data": [by_id[i] for i in order],
        "errors": errors,
        "includes": {"users": list(user_by_id.values()), "tweets": list(tweet_by_id.values()),
                     "posts": list(tweet_by_id.values())},
        "meta": meta,
    }


def parse_result_text(s):
    rm = READS_RE.search(s or "")
    rmin = int(rm.group(1)) if rm else None
    rday = int(rm.group(3)) if rm else None
    obj = merge_x_payloads(extract_json_values(s or ""))
    return obj, rmin, rday


def read_raw(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        s = f.read()
    seen_paths = {os.path.abspath(path)}
    for _ in range(3):
        m = FULL_TEXT_RE.search(s)
        if not m:
            break
        nxt = m.group(1)
        if not os.path.isabs(nxt):
            nxt = os.path.join(os.path.dirname(os.path.abspath(path)), nxt)
        nxt = os.path.abspath(nxt)
        if nxt in seen_paths or not os.path.exists(nxt):
            break
        seen_paths.add(nxt)
        with open(nxt, encoding="utf-8", errors="replace") as f:
            s = f.read()
    obj, rmin, rday = parse_result_text(s)
    return obj, rmin, rday, s


def log(*a):
    print(*a, file=sys.stderr)


def report_calls(run):
    log("calls this run: %d" % int((run or {}).get("used") or 0))


def source_snapshot(post):
    pid = str(post.get("id") or "")
    handle = post.get("handle") or ""
    url = post.get("url") or (("https://x.com/%s/status/%s" % (handle, pid)) if handle and pid else "")
    sites = []
    for s in post.get("sites") or []:
        if isinstance(s, dict) and s.get("url"):
            sites.append({
                "url": s.get("url"),
                "label": s.get("label") or None,
                "title": s.get("title") or None,
            })
    return {
        "id": pid,
        "url": url,
        "handle": handle,
        "name": post.get("name") if isinstance(post.get("name"), str) else "",
        "posted_at": post.get("posted_at") or "",
        "impressions": as_int(post.get("impressions")) or 0,
        "quotes": as_int(post.get("quotes")) or 0,
        "text": post.get("text") if isinstance(post.get("text"), str) else "",
        "sites": sites,
        "gone": bool(post.get("gone")),
    }


def _read_source_file(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _fetch_source_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "chatsite-quote-feed"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def load_source_feed(cfg):
    """Return (feed_dict or None, origin). Never opens chat sites."""
    path = cfg.get("source_feed_path") or ""
    if path and os.path.exists(path):
        try:
            return _read_source_file(path), "local"
        except (OSError, json.JSONDecodeError, UnicodeError) as e:
            log("WARN: could not read source feed %s: %s" % (path, e))
    url = cfg.get("source_feed_url") or ""
    if url:
        try:
            return _fetch_source_url(url), "remote"
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeError, OSError, ValueError) as e:
            log("WARN: could not fetch source feed %s: %s" % (url, e))
    return None, None


def sync_sources(st, sources, cfg, now):
    """Merge chatsite-feed posts into sources. Returns the number of source posts seen."""
    feed, origin = load_source_feed(cfg)
    st["source_feed_origin"] = origin
    if not feed:
        return 0
    posts = feed.get("posts") if isinstance(feed, dict) else None
    if not isinstance(posts, list):
        return 0
    stamp = jst_iso(now)
    n = 0
    for post in posts:
        if not isinstance(post, dict) or post.get("id") is None:
            continue
        pid = str(post["id"])
        if not pid.isdigit():
            continue
        snap = source_snapshot(post)
        rec = sources.get(pid)
        if rec is None:
            rec = {
                "id": pid,
                "first_seen_at": stamp,
                "posted_at": snap["posted_at"],
                "last_known_quotes": snap["quotes"],
                "checked_quotes": None,
                "last_checked_at": None,
                "checked_count": 0,
                "source": snap,
            }
            sources[pid] = rec
        else:
            rec["posted_at"] = snap["posted_at"] or rec.get("posted_at")
            rec["last_known_quotes"] = snap["quotes"]
            rec["source"] = snap
            rec.setdefault("first_seen_at", stamp)
            rec.setdefault("checked_count", 0)
            rec.setdefault("checked_quotes", None)
            rec.setdefault("last_checked_at", None)
        n += 1
    return n
