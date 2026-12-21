#!/usr/bin/env python3
"""Validate data/chatsite-quote-feed.json. Exit 1 on any problem."""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import feed_file, load_config  # noqa: E402
from textutil import exclusion_reason, has_japanese  # noqa: E402

TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00$")
NUM = re.compile(r"^\d+$")
URLP = re.compile(r"^https://x\.com/[A-Za-z0-9_]{1,15}/status/\d+$")
HANDLE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
SECRET = re.compile(r"(gh[pousr]_[A-Za-z0-9]{20,}|AAAAAAAAAAAAAAAAAAAA|auth_token|ct0=|Bearer\s+[A-Za-z0-9])")
PUBLIC = {
    "id", "url", "handle", "name", "posted_at", "ingested_at",
    "impressions", "likes", "reposts", "replies", "quotes", "bookmarks",
    "text", "hashtags", "signals", "gone", "source",
}
SOURCE_KEYS = {"id", "url", "handle", "name", "posted_at", "impressions", "quotes", "text", "sites"}
SITE_KEYS = {"url", "label", "title"}
SIGNALS = {
    "promo_hashtag", "external_link", "repeat_quoter", "promo_burst",
    "promo_profile", "promo_phrase", "bot_handle_jp",
}
SOFT_MAX_BYTES = 300 * 1024
HARD_MAX_BYTES = 20 * 1024 * 1024
PAGES_DATA_URL = "https://zeichi126-dot.github.io/chatsite-quote-feed/data/chatsite-quote-feed.json"
RAW_DATA_URL = "https://raw.githubusercontent.com/zeichi126-dot/chatsite-quote-feed/main/data/chatsite-quote-feed.json"
PAGE_URL = "https://zeichi126-dot.github.io/chatsite-quote-feed/"


def check_lines(text, quotes):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    errs = []
    parsed = json.loads(text)
    if (len(lines) < 5
            or lines[0] != '{"generated_at": %s,' % json.dumps(parsed.get("generated_at"))
            or not lines[4].startswith('"quotes": [')):
        return ["layout: expected generated_at / quoteCount / sourceCount / accountCount / quotes header lines"]
    body = [] if not quotes else lines[5:-1]
    if quotes and lines[-1] != "]}":
        errs.append("layout: last line must be ]}")
    if not quotes and lines[4] != '"quotes": []}':
        errs.append("layout: empty feed must end with quotes: []}")
    if len(body) != len(quotes):
        errs.append("layout: %d quote lines for %d quotes (one quote per line)" % (len(body), len(quotes)))
    for i, line in enumerate(body):
        item = line[:-1] if line.endswith(",") else line
        try:
            obj = json.loads(item)
        except json.JSONDecodeError:
            errs.append("layout: line %d is not one JSON quote" % (i + 6))
            continue
        if i < len(quotes) and obj != quotes[i]:
            errs.append("layout: line %d does not match quotes[%d]" % (i + 6, i))
        if i < len(body) - 1 and not line.endswith(","):
            errs.append("layout: line %d missing comma" % (i + 6))
    return errs


def check_status(size, feed, quotes):
    from feed import parts_dir, status_file
    errs = []
    try:
        st = json.load(open(status_file(), encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return ["status.json missing or invalid: %s" % e]
    if st.get("generatedAt") != feed.get("generated_at"):
        errs.append("status.json generatedAt differs from feed")
    if st.get("quoteCount") != len(quotes):
        errs.append("status.json quoteCount differs from feed")
    if st.get("sourceCount") != feed.get("sourceCount"):
        errs.append("status.json sourceCount differs from feed")
    if st.get("accountCount") != feed.get("accountCount"):
        errs.append("status.json accountCount differs from feed")
    if st.get("dataUrl") != PAGES_DATA_URL or st.get("rawDataUrl") != RAW_DATA_URL or st.get("pageUrl") != PAGE_URL:
        errs.append("status.json URLs wrong")
    parts = st.get("parts")
    if not isinstance(parts, list):
        return errs + ["status.json parts must be a list"]
    if size > SOFT_MAX_BYTES and not parts:
        errs.append("feed is %.1f KB (> 300 KB) but has no split parts" % (size / 1024.0))
    if size <= SOFT_MAX_BYTES and parts:
        errs.append("feed is under 300 KB but status.json lists parts")
    joined = []
    for n, part in enumerate(parts, 1):
        name = "part-%d.json" % n
        if not isinstance(part, dict) or not str(part.get("pages", "")).endswith("data/parts/" + name) \
                or not str(part.get("raw", "")).endswith("data/parts/" + name):
            errs.append("status.json part %d URLs wrong" % n)
            continue
        try:
            pd = json.load(open(os.path.join(parts_dir(), name), encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            errs.append("%s missing or invalid: %s" % (name, e))
            continue
        if pd.get("part") != n or pd.get("parts") != len(parts) or pd.get("quoteCount") != len(pd.get("quotes") or []):
            errs.append("%s header wrong" % name)
        joined.extend(pd.get("quotes") or [])
    if parts and joined != quotes:
        errs.append("split parts do not add up to the feed")
    return errs


def check_muse(feed):
    from common import root_dir
    import muse
    errs = []
    root = root_dir()
    if not os.path.exists(os.path.join(root, "muse.txt")) and not os.path.exists(os.path.join(root, "index.html")):
        return []
    quotes = feed.get("quotes") or []
    top = quotes[:muse.INDEX_TOP]

    def ids_in(text):
        return re.findall(r'<article class="muse-post" id="muse-(\d+)">', text)

    try:
        page = open(os.path.join(root, "index.html"), encoding="utf-8").read()
    except OSError as e:
        return ["index.html missing: %s" % e]
    if page.count(muse.START) != 1 or page.count(muse.END) != 1:
        errs.append("index.html must contain exactly one MUSE-DATA:START/END marker pair")
    else:
        block = page[page.index(muse.START):page.index(muse.END)]
        if ids_in(block) != [q["id"] for q in top]:
            errs.append("index.html MUSE-DATA block does not list the top quotes in feed order")
        if muse.header_line(feed, len(top)) not in html_unescape(block):
            errs.append("index.html MUSE-DATA header is stale")
        if 'getElementById("muse-data").style.display="none"' not in block:
            errs.append("index.html MUSE-DATA block is not hidden when JS runs")
    try:
        txt = open(os.path.join(root, "muse.txt"), encoding="utf-8").read()
    except (OSError, UnicodeError) as e:
        txt = None
        errs.append("muse.txt missing or not UTF-8: %s" % e)
    if txt is not None:
        ranks = re.findall(r"^#(\d+) 引用 ", txt, re.M)
        if ranks != [str(i) for i in range(1, len(quotes) + 1)]:
            errs.append("muse.txt does not list every quote in feed order")
        if not txt.startswith(muse.header_line(feed)):
            errs.append("muse.txt header is stale")
        for q in quotes:
            if (q.get("text") or "") not in txt:
                errs.append("muse.txt is missing text of quote %s" % q.get("id"))
                break
    try:
        mh = open(os.path.join(root, "muse.html"), encoding="utf-8").read()
    except OSError as e:
        mh = None
        errs.append("muse.html missing: %s" % e)
    if mh is not None:
        if ids_in(mh) != [q["id"] for q in quotes]:
            errs.append("muse.html does not list every quote in feed order")
        if re.search(r"<script\b", mh, re.I):
            errs.append("muse.html must not contain scripts")
        if muse.header_line(feed) not in html_unescape(mh):
            errs.append("muse.html header is stale")
    try:
        st = json.load(open(os.path.join(root, "status.json"), encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        st = {}
    for k, v in muse.MUSE_URLS.items():
        if st.get(k) != v:
            errs.append("status.json %s wrong" % k)
    parts = st.get("museParts")
    if not isinstance(parts, list):
        errs.append("status.json museParts must be a list")
    else:
        big = txt is not None and len(txt.encode("utf-8")) > muse.SPLIT_BYTES
        if big and not parts:
            errs.append("muse.txt is over 300 KB but has no muse parts")
        if not big and parts:
            errs.append("muse.txt is under 300 KB but status.json lists muse parts")
        for n, part in enumerate(parts, 1):
            if not os.path.exists(os.path.join(muse.muse_parts_dir(), "part-%d.txt" % n)):
                errs.append("muse/part-%d.txt missing" % n)
    return errs


def html_unescape(s):
    import html
    return html.unescape(s)


def main(path=None):
    path = path or feed_file()
    cfg = load_config()
    raw = open(path, "rb").read()
    errs = []
    if len(raw) > HARD_MAX_BYTES:
        errs.append("file larger than 20MB")
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        errs.append("not utf-8")
        text = ""
    if text and SECRET.search(text):
        errs.append("something that looks like a secret is in the feed")
    try:
        d = json.loads(text) if text else {}
    except json.JSONDecodeError as e:
        print("INVALID: json: %s" % e)
        return 1
    if set(d) != {"generated_at", "quoteCount", "sourceCount", "accountCount", "quotes"}:
        errs.append("top-level keys: %s" % sorted(d))
    if not TS.match(d.get("generated_at", "")):
        errs.append("generated_at format")
    quotes = d.get("quotes") if isinstance(d.get("quotes"), list) else []
    if d.get("quoteCount") != len(quotes):
        errs.append("quoteCount %s != len(quotes) %d" % (d.get("quoteCount"), len(quotes)))
    source_ids = set()
    handles = set()
    for q in quotes:
        sid = str((q.get("source") or {}).get("id") or "") if isinstance(q, dict) else ""
        if sid:
            source_ids.add(sid)
        handle = str(q.get("handle") or "") if isinstance(q, dict) else ""
        if handle:
            handles.add(handle.casefold())
    if d.get("sourceCount") != len(source_ids):
        errs.append("sourceCount %s != distinct sources %d" % (d.get("sourceCount"), len(source_ids)))
    if d.get("accountCount") != len(handles):
        errs.append("accountCount %s != distinct accounts %d" % (d.get("accountCount"), len(handles)))
    if len(quotes) > cfg["max_quotes"]:
        errs.append("more than max_quotes")
    ids = set()
    prev = None
    phrases = cfg["exclude_phrases"]
    for q in quotes:
        e = []
        if not isinstance(q, dict):
            errs.append("quote is not an object")
            continue
        if not (isinstance(q.get("id"), str) and NUM.match(q["id"])):
            e.append("id")
        if q.get("id") in ids:
            e.append("duplicate id")
        ids.add(q.get("id"))
        if not URLP.match(str(q.get("url") or "")):
            e.append("url")
        if not HANDLE.match(str(q.get("handle") or "")):
            e.append("handle")
        if not isinstance(q.get("name"), str):
            e.append("name")
        if not TS.match(str(q.get("posted_at") or "")):
            e.append("posted_at")
        if not TS.match(str(q.get("ingested_at") or "")):
            e.append("ingested_at")
        if not isinstance(q.get("gone"), bool):
            e.append("gone")
        for k in ("impressions", "likes", "reposts", "replies", "quotes", "bookmarks"):
            v = q.get(k)
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                e.append(k)
        if not isinstance(q.get("text"), str) or not q.get("text", "").strip():
            e.append("text")
        elif not q.get("gone"):
            if cfg.get("require_japanese", True) and not has_japanese(q.get("text") or ""):
                e.append("text is not japanese")
            why = exclusion_reason(q.get("text") or "", phrases, extra=(q.get("name") or "") + "\n" + (q.get("handle") or ""))
            if why:
                e.append("excluded (%s)" % why)
        tags = q.get("hashtags")
        if not isinstance(tags, list) or any(not isinstance(t, str) or not t for t in tags):
            e.append("hashtags")
        signals = q.get("signals")
        if not isinstance(signals, list) or not signals:
            e.append("signals")
        elif any(s not in SIGNALS for s in signals):
            e.append("unknown signal")
        src = q.get("source")
        if not isinstance(src, dict) or set(src) != SOURCE_KEYS:
            e.append("source keys")
        else:
            if not (isinstance(src.get("id"), str) and NUM.match(src["id"])):
                e.append("source id")
            if src.get("url") and not URLP.match(str(src.get("url") or "")):
                e.append("source url")
            if src.get("handle") and not HANDLE.match(str(src.get("handle") or "")):
                e.append("source handle")
            if not isinstance(src.get("name"), str):
                e.append("source name")
            if src.get("posted_at") and not TS.match(str(src.get("posted_at") or "")):
                e.append("source posted_at")
            for k in ("impressions", "quotes"):
                v = src.get(k)
                if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                    e.append("source " + k)
            if not isinstance(src.get("text"), str):
                e.append("source text")
            sites = src.get("sites")
            if not isinstance(sites, list):
                e.append("source sites")
            else:
                for s in sites:
                    if not isinstance(s, dict) or set(s) != SITE_KEYS:
                        e.append("site keys")
                        break
        unknown = set(q) - PUBLIC
        if unknown:
            e.append("unknown keys %s" % sorted(unknown))
        key = (q.get("ingested_at") or "", q.get("posted_at") or "", q.get("id") or "")
        if prev is not None and key > prev:
            e.append("not ingested-desc")
        prev = key
        if e:
            errs.append("quote %s: %s" % (q.get("id"), ", ".join(e)))
            if len(errs) > 40:
                break
    errs.extend(check_lines(text, quotes))
    if path == feed_file() or os.path.abspath(path) == os.path.abspath(feed_file()):
        errs.extend(check_status(len(raw), d, quotes))
        errs.extend(check_muse(d))
    for x in errs[:40]:
        print("INVALID:", x)
    if errs:
        print("feed has %d problem(s)" % len(errs))
        return 1
    print("feed OK: %d quotes, %.1f KB" % (len(quotes), len(raw) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
