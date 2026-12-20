"""Build data/chatsite-quote-feed.json from qualified affiliate quote posts."""
import json

from common import _atomic_write, as_int, feed_file, jst_iso
from textutil import exclusion_reason, has_japanese, is_foreign

PUBLIC_QUOTE_KEYS = [
    "id", "url", "handle", "name", "posted_at", "ingested_at",
    "impressions", "likes", "reposts", "replies", "quotes", "bookmarks",
    "text", "hashtags", "signals", "gone", "source",
]
PUBLIC_SOURCE_KEYS = [
    "id", "url", "handle", "name", "posted_at", "impressions", "quotes", "text", "sites",
]

PAGES_DATA_URL = "https://zeichi126-dot.github.io/chatsite-quote-feed/data/chatsite-quote-feed.json"
RAW_DATA_URL = "https://raw.githubusercontent.com/zeichi126-dot/chatsite-quote-feed/main/data/chatsite-quote-feed.json"
PAGE_URL = "https://zeichi126-dot.github.io/chatsite-quote-feed/"
SPLIT_BYTES = 300 * 1024
PART_QUOTES = 80


def public_source(src):
    src = src or {}
    sites = []
    for s in src.get("sites") or []:
        if not isinstance(s, dict) or not s.get("url"):
            continue
        sites.append({
            "url": s.get("url"),
            "label": s.get("label") or None,
            "title": s.get("title") or None,
        })
    return {
        "id": str(src.get("id") or ""),
        "url": src.get("url") or "",
        "handle": src.get("handle") or "",
        "name": src.get("name") if isinstance(src.get("name"), str) else "",
        "posted_at": src.get("posted_at") or "",
        "impressions": as_int(src.get("impressions")) or 0,
        "quotes": as_int(src.get("quotes")) or 0,
        "text": src.get("text") if isinstance(src.get("text"), str) else "",
        "sites": sites,
    }


def public_quote(q):
    out = {k: q.get(k) for k in PUBLIC_QUOTE_KEYS}
    out["gone"] = bool(q.get("gone"))
    out["hashtags"] = [t for t in (q.get("hashtags") or []) if isinstance(t, str) and t]
    out["signals"] = [s for s in (q.get("signals") or []) if isinstance(s, str) and s]
    out["source"] = public_source(q.get("source"))
    for k in ("impressions", "likes", "reposts", "replies", "quotes", "bookmarks"):
        v = out.get(k)
        out[k] = v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
    if not out.get("ingested_at"):
        out["ingested_at"] = out.get("posted_at") or ""
    return out


def remember_excluded(st, quotes, seen, pid, reason):
    already = seen.get(pid) == reason
    quotes.pop(pid, None)
    seen[pid] = reason
    if already:
        return
    bucket = reason if reason in ("minor", "voyeur", "phrase", "foreign", "retweet", "self", "ordinary") else "phrase"
    st.setdefault("excluded_counts", {})
    st["excluded_counts"][bucket] = int(st["excluded_counts"].get(bucket) or 0) + 1


def refresh_source_snapshots(sources, quotes):
    for q in quotes.values():
        if not isinstance(q, dict):
            continue
        sid = str(q.get("source_id") or (q.get("source") or {}).get("id") or "")
        rec = sources.get(sid) or {}
        snap = rec.get("source") if isinstance(rec.get("source"), dict) else None
        if snap:
            q["source"] = {
                "id": snap.get("id") or sid,
                "url": snap.get("url") or "",
                "handle": snap.get("handle") or "",
                "name": snap.get("name") or "",
                "posted_at": snap.get("posted_at") or "",
                "impressions": as_int(snap.get("impressions")) or 0,
                "quotes": as_int(snap.get("quotes")) or 0,
                "text": snap.get("text") or "",
                "sites": snap.get("sites") or [],
            }
            q["source_id"] = sid


def apply_retention(st, quotes, seen, now, cfg):
    phrases = cfg["exclude_phrases"]
    for pid in list(quotes):
        q = quotes[pid]
        extra = (q.get("name") or "") + "\n" + (q.get("handle") or "")
        reason = exclusion_reason(q.get("text") or "", phrases, extra=extra)
        if reason:
            remember_excluded(st, quotes, seen, pid, reason)
            continue
        if q.get("qualified") and (is_foreign(q.get("text") or "", cfg) or (
                cfg.get("require_japanese", True) and not has_japanese(q.get("text") or ""))):
            remember_excluded(st, quotes, seen, pid, "foreign")
            continue
        if q.get("qualified") and not (q.get("signals") or []):
            q["qualified"] = False
            q["reason"] = "ordinary"
            seen[pid] = "ordinary"

    feed_ids = [pid for pid in quotes if quotes[pid].get("qualified")]
    if len(feed_ids) > cfg["max_quotes"]:
        feed_ids.sort(key=lambda pid: (
            quotes[pid].get("ingested_at") or "",
            quotes[pid].get("posted_at") or "",
            pid,
        ))
        for pid in feed_ids[:len(feed_ids) - cfg["max_quotes"]]:
            quotes[pid]["qualified"] = False
            seen[pid] = "capped"


def render(generated_at, quotes_list, source_count, account_count):
    body = ",\n".join(json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in quotes_list)
    inner = ("\n" + body + "\n") if body else ""
    return (
        '{"generated_at": %s,\n"quoteCount": %d,\n"sourceCount": %d,\n"accountCount": %d,\n"quotes": [%s]}\n'
        % (json.dumps(generated_at), len(quotes_list), source_count, account_count, inner)
    )


def counts_of(quotes_list):
    sources = set()
    accounts = set()
    for q in quotes_list:
        sid = str((q.get("source") or {}).get("id") or "")
        if sid:
            sources.add(sid)
        handle = str(q.get("handle") or "")
        if handle:
            accounts.add(handle.casefold())
    return len(sources), len(accounts)


def build_feed(st, sources, quotes, seen, now, cfg):
    refresh_source_snapshots(sources, quotes)
    apply_retention(st, quotes, seen, now, cfg)
    ordered = [q for q in quotes.values() if q.get("qualified")]
    ordered.sort(key=lambda q: (
        q.get("ingested_at") or "",
        q.get("posted_at") or "",
        q.get("id") or "",
    ), reverse=True)
    out = [public_quote(q) for q in ordered]
    source_count, account_count = counts_of(out)
    gen = jst_iso(now)
    text = render(gen, out, source_count, account_count)
    while len(text.encode("utf-8")) > cfg["max_feed_bytes"] and out:
        cut = max(1, len(out) // 50)
        for q in out[-cut:]:
            if q["id"] in quotes:
                quotes[q["id"]]["qualified"] = False
            seen[q["id"]] = "capped"
        out = out[:-cut]
        source_count, account_count = counts_of(out)
        text = render(gen, out, source_count, account_count)
    _atomic_write(feed_file(), text)
    write_status_and_parts(gen, out, text, source_count, account_count)
    import muse
    muse.status_update(muse.generate())
    return len(out), len(text.encode("utf-8"))


def parts_dir():
    import os
    from common import root_dir
    return os.path.join(root_dir(), "data", "parts")


def status_file():
    import os
    from common import root_dir
    return os.path.join(root_dir(), "status.json")


def write_status_and_parts(generated_at, quotes_list, text, source_count, account_count):
    import glob
    import os
    size = len(text.encode("utf-8"))
    pdir = parts_dir()
    parts = []
    if size > SPLIT_BYTES:
        os.makedirs(pdir, exist_ok=True)
        chunks = [quotes_list[i:i + PART_QUOTES] for i in range(0, len(quotes_list), PART_QUOTES)] or [[]]
        for n, chunk in enumerate(chunks, 1):
            name = "part-%d.json" % n
            sc, ac = counts_of(chunk)
            body = render(generated_at, chunk, sc, ac)
            body = body.replace('"quotes": [', '"part": %d,\n"parts": %d,\n"quotes": [' % (n, len(chunks)), 1)
            _atomic_write(os.path.join(pdir, name), body)
            parts.append({
                "pages": PAGES_DATA_URL.replace("data/chatsite-quote-feed.json", "data/parts/" + name),
                "raw": RAW_DATA_URL.replace("data/chatsite-quote-feed.json", "data/parts/" + name),
            })
        keep = {"part-%d.json" % n for n in range(1, len(chunks) + 1)}
    else:
        keep = set()
    for old in glob.glob(os.path.join(pdir, "part-*.json")):
        if os.path.basename(old) not in keep:
            os.remove(old)
    if os.path.isdir(pdir) and not os.listdir(pdir):
        os.rmdir(pdir)
    status = {
        "generatedAt": generated_at,
        "quoteCount": len(quotes_list),
        "sourceCount": source_count,
        "accountCount": account_count,
        "bytes": size,
        "dataUrl": PAGES_DATA_URL,
        "rawDataUrl": RAW_DATA_URL,
        "pageUrl": PAGE_URL,
        "parts": parts,
    }
    _atomic_write(status_file(), json.dumps(status, ensure_ascii=False, indent=1) + "\n")
