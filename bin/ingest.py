#!/usr/bin/env python3
"""Merge X result files into state, rewrite the feed, print the next plan.

  bin/ingest.py --publish-if-done C1=<path> C2=<path>
  bin/ingest.py --rebuild          # retention + fresh generated_at, no X data
  bin/ingest.py --reads-left=MIN/TODAY   # optional, if the result file has no reads line

A result file may be prose plus several JSON objects. Truncated files that say
'Full text: <path>' are read from that path. Linked sites are never opened.
"""
import json
import os
import re
import sys

from common import (Lock, as_int, budget_roll, jst_iso, load_all, load_config, log, now_utc,
                    parse_iso, plan_file, read_raw, report_calls, save_all, snowflake_time,
                    sync_sources)
from feed import build_feed, remember_excluded
from filter import detect_signals, promo_burst_ids, rebuild_quoter_sources, remember_quoter
from textutil import (clean_avatar, display_text, exclusion_reason, external_urls_of,
                      hashtags_of, is_foreign, is_retweet, quoted_id_of)


def err(st, msg):
    log("WARN:", msg)
    st["errors"] = (st.get("errors") or [])[-29:] + [{"at": jst_iso(now_utc()), "msg": msg[:500]}]


def users_of(obj):
    out = {}
    for u in ((obj.get("includes") or {}).get("users") or []):
        if isinstance(u, dict) and u.get("id") is not None:
            out[str(u["id"])] = u
    return out


def _metrics(post):
    m = post.get("public_metrics") or {}
    if not isinstance(m, dict):
        m = {}
    reposts = as_int(m.get("repost_count"))
    if reposts is None:
        reposts = as_int(m.get("retweet_count"))
    return {
        "impressions": as_int(m.get("impression_count")),
        "likes": as_int(m.get("like_count")),
        "reposts": reposts,
        "replies": as_int(m.get("reply_count")),
        "quotes": as_int(m.get("quote_count")),
        "bookmarks": as_int(m.get("bookmark_count")),
    }


def handle_from_url(url):
    m = re.match(r"^https://(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/\d+", str(url or ""))
    return m.group(1) if m else ""


def source_of(sources, source_id):
    rec = (sources or {}).get(str(source_id)) or {}
    snap = rec.get("source") if isinstance(rec.get("source"), dict) else rec
    if not isinstance(snap, dict):
        snap = {}
    return {
        "id": str(source_id),
        "url": snap.get("url") or "",
        "handle": snap.get("handle") or "",
        "name": snap.get("name") or "",
        "posted_at": snap.get("posted_at") or rec.get("posted_at") or "",
        "impressions": as_int(snap.get("impressions")) or 0,
        "quotes": as_int(snap.get("quotes") if snap.get("quotes") is not None else rec.get("last_known_quotes")) or 0,
        "text": snap.get("text") or "",
        "sites": snap.get("sites") or [],
    }


def is_self_quote(handle, author_id, source, cfg):
    if not cfg.get("exclude_self_quotes", True):
        return False
    src_handle = str((source or {}).get("handle") or "").lstrip("@")
    if src_handle and handle and src_handle.casefold() == str(handle).lstrip("@").casefold():
        return True
    src_author = str((source or {}).get("author_id") or "")
    if src_author and author_id and src_author == str(author_id):
        return True
    return False


def build_quote(post, users, source, now, cfg):
    """Return (record, None) or (None, reason). Does not keep text for a safety rejection."""
    if not isinstance(post, dict) or post.get("id") is None:
        return None, "missing"
    if is_retweet(post):
        return None, "retweet"
    text = display_text(post)
    user = users.get(str(post.get("author_id") or "")) or {}
    name = user.get("name") or ""
    handle = user.get("username") or handle_from_url(post.get("url")) or "i"
    extra = "%s\n%s" % (name, handle)
    why = exclusion_reason(text, cfg["exclude_phrases"], extra=extra)
    if why:
        return None, why
    if is_foreign(text, cfg):
        return None, "foreign"
    if is_self_quote(handle, post.get("author_id"), source, cfg):
        return None, "self"
    created = parse_iso(post.get("created_at")) or snowflake_time(post.get("id")) or now
    pid = str(post["id"])
    tags = hashtags_of(post, text)
    rec = {
        "id": pid,
        "url": post.get("url") if isinstance(post.get("url"), str) and post.get("url").startswith("https://x.com/")
        else "https://x.com/%s/status/%s" % (handle, pid),
        "handle": handle,
        "name": name if isinstance(name, str) else "",
        "avatar": clean_avatar(user.get("profile_image_url")),
        "author_id": str(post.get("author_id") or user.get("id") or ""),
        "posted_at": jst_iso(created),
        "ingested_at": jst_iso(now),
        "lang": post.get("lang") if isinstance(post.get("lang"), str) else "",
        "text": text[:25000],
        "hashtags": tags,
        "external_urls": external_urls_of(post, source.get("id")),
        "signals": [],
        "source_id": source.get("id"),
        "source": source,
        "user": {
            "description": user.get("description") if isinstance(user.get("description"), str) else "",
            "url": user.get("url") if isinstance(user.get("url"), str) else "",
        },
        "gone": False,
        "qualified": False,
        "reason": None,
    }
    mets = _metrics(post)
    for k, v in mets.items():
        rec[k] = v if v is not None else 0
    rec["counted_at"] = jst_iso(now)
    return rec, None


def consider(st, sources, quotes, seen, post, users, source, now, cfg):
    pid = str(post.get("id"))
    prev_seen = seen.get(pid)
    if prev_seen in ("minor", "voyeur", "phrase", "foreign", "retweet", "self", "missing", "unresolved"):
        return prev_seen
    rec, why = build_quote(post, users, source, now, cfg)
    if why:
        remember_excluded(st, quotes, seen, pid, why)
        return why
    prev = quotes.get(pid)
    if prev and prev.get("ingested_at"):
        rec["ingested_at"] = prev["ingested_at"]
        if not rec.get("avatar"):
            rec["avatar"] = prev.get("avatar")
    remember_quoter(st, rec, source.get("id"))
    quotes[pid] = rec
    seen[pid] = "pending"
    return "pending"


def reclassify(st, quotes, seen, cfg):
    """Apply affiliate signals, including repeat_quoter and promo_burst across stored quotes."""
    rebuild_quoter_sources(st, quotes)
    candidates = [q for q in quotes.values() if isinstance(q, dict) and q.get("text")]
    burst = promo_burst_ids(candidates, cfg)
    for q in candidates:
        pid = str(q.get("id"))
        if seen.get(pid) in ("minor", "voyeur", "phrase", "foreign", "retweet", "self"):
            continue
        user = q.get("user") or {}
        signals = detect_signals(q, user, st, cfg, burst_ids=burst)
        q["signals"] = signals
        if signals:
            was = bool(q.get("qualified"))
            q["qualified"] = True
            q["reason"] = None
            if seen.get(pid) == "ordinary":
                st["excluded_counts"]["ordinary"] = max(0, int(st["excluded_counts"].get("ordinary") or 0) - 1)
            seen[pid] = "feed"
            if not was and not q.get("ingested_at"):
                q["ingested_at"] = q.get("posted_at")
        else:
            already = seen.get(pid) == "ordinary"
            q["qualified"] = False
            q["reason"] = "ordinary"
            seen[pid] = "ordinary"
            if not already:
                st.setdefault("excluded_counts", {})
                st["excluded_counts"]["ordinary"] = int(st["excluded_counts"].get("ordinary") or 0) + 1


def mark_source_checked(sources, source_id, now):
    rec = sources.get(str(source_id))
    if not rec:
        return
    rec["checked_quotes"] = int(rec.get("last_known_quotes") or 0)
    rec["last_checked_at"] = jst_iso(now)
    rec["checked_count"] = int(rec.get("checked_count") or 0) + 1


def absorb_quoted(st, sources, quotes, seen, obj, now, cfg, spec, run):
    data = [p for p in (obj.get("data") or []) if isinstance(p, dict)]
    users = users_of(obj)
    source_id = str(spec.get("source_id") or (spec.get("arguments") or {}).get("id") or "")
    source = source_of(sources, source_id)
    counts = {}
    before = {qid for qid, q in quotes.items() if isinstance(q, dict) and q.get("qualified")}
    for p in data:
        qid = quoted_id_of(p)
        if qid and source_id and qid != source_id and not is_retweet(p):
            continue
        action = consider(st, sources, quotes, seen, p, users, source, now, cfg)
        counts[action] = counts.get(action, 0) + 1
    reclassify(st, quotes, seen, cfg)
    after = {qid for qid, q in quotes.items() if isinstance(q, dict) and q.get("qualified")}
    run["new_quotes"] = int(run.get("new_quotes") or 0) + len(after - before)
    if source_id:
        mark_source_checked(sources, source_id, now)
    log("quoted %s: %d posts, %s" % (source_id, len(data), counts))
    return counts


def main():
    cfg = load_config()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    rebuild = "--rebuild" in sys.argv
    with Lock():
        st, sources, quotes, seen = load_all(cfg)
        now = now_utc()
        b = budget_roll(st, now)
        run = st.get("run") or {}
        sync_sources(st, sources, cfg, now)
        try:
            plan = json.load(open(plan_file(), encoding="utf-8"))
        except FileNotFoundError:
            plan = {"calls": {}}
        for a in sys.argv[1:]:
            m = re.match(r"--reads-left=(\d+)/(\d+)$", a)
            if m:
                b["reads_left_minute"], b["reads_left_today"] = int(m.group(1)), int(m.group(2))
                b["observed_at"] = jst_iso(now)
        loaded = []
        if not rebuild:
            for a in args:
                if "=" not in a:
                    sys.exit("argument must be CALL_ID=FILE, got %r" % a)
                cid, path = a.split("=", 1)
                spec = (plan.get("calls") or {}).get(cid)
                if not spec:
                    err(st, "unknown call id %s (not in current plan) - skipped" % cid)
                    continue
                if not os.path.exists(path):
                    err(st, "missing file for %s: %s" % (cid, path))
                    continue
                obj, rmin, rday, raw = read_raw(path)
                b["used"] = int(b.get("used") or 0) + 1
                run["used"] = int(run.get("used") or 0) + 1
                if rday is not None:
                    b["reads_left_today"] = rday
                    b["reads_left_minute"] = rmin
                    b["observed_at"] = jst_iso(now)
                if obj is None:
                    err(st, "%s (%s) returned no usable JSON: %s" % (cid, spec.get("kind"), raw[:300].replace("\n", " ")))
                    continue
                loaded.append((cid, spec, obj))
            for cid, spec, obj in loaded:
                absorb_quoted(st, sources, quotes, seen, obj, now, cfg, spec, run)
            if loaded:
                run["round"] = int(run.get("round") or 0) + 1
            st["run"] = run or None
        else:
            # Re-run classification on stored quotes so previously ordinary
            # posts can enter the feed after the rules change. Hard exclusions
            # (minor / voyeur / RT / self / foreign) stay in seen and are kept.
            reclassify(st, quotes, seen, cfg)

        n_quotes, size = build_feed(st, sources, quotes, seen, now, cfg)
        log("summary: files %d, quotes %d (%.1f KB), queued sources with quotes, excluded %s, today %d/%d, reads left today %s"
            % (len(loaded), n_quotes, size / 1024.0,
               json.dumps(st.get("excluded_counts") or {}, ensure_ascii=False),
               b.get("used") or 0, cfg["budget"]["daily_calls"], b.get("reads_left_today")))
        calls = None
        if rebuild or "--no-plan" in sys.argv:
            report_calls(st.get("run"))
        else:
            from plan import print_plan
            calls = print_plan(st, sources, quotes, seen, now, cfg)
        save_all(st, sources, quotes, seen)
    if calls is not None:
        from plan import publish_if_done
        publish_if_done(calls)


if __name__ == "__main__":
    main()
