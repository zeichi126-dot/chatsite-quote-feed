"""Affiliate / promo detection for quote posts.

A quote is kept when it matches at least one signal. Hard safety exclusions
run before this module and cannot be turned off from config.json.
"""
from textutil import (external_urls_of, hashtags_of, nfkc, parse_external,
                      symbol_only_name)

SIGNAL_ORDER = (
    "promo_hashtag",
    "external_link",
    "repeat_quoter",
    "promo_burst",
    "promo_profile",
)


def _fold(s):
    return nfkc(s or "").casefold()


def promo_hashtag_hit(tags, cfg):
    want = {_fold(t) for t in (cfg.get("promo_hashtags") or []) if t}
    if not want:
        return False
    for tag in tags or []:
        if _fold(tag) in want:
            return True
    return False


def profile_blob(user):
    if not isinstance(user, dict):
        return ""
    parts = []
    for key in ("description", "url"):
        v = user.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    ents = user.get("entities") or {}
    if isinstance(ents, dict):
        url_ents = ((ents.get("url") or {}).get("urls") or []) if isinstance(ents.get("url"), dict) else []
        for u in url_ents:
            if isinstance(u, dict):
                for key in ("expanded_url", "display_url", "url"):
                    if isinstance(u.get(key), str):
                        parts.append(u[key])
    return "\n".join(parts)


def promo_profile_hit(user, cfg):
    blob = _fold(profile_blob(user))
    if not blob:
        return False
    for kw in cfg.get("promo_profile_keywords") or []:
        needle = _fold(kw)
        if needle and needle in blob:
            return True
    url = ""
    if isinstance(user, dict) and isinstance(user.get("url"), str):
        url = user.get("url")
    parsed = parse_external(url) if url else None
    if parsed:
        host = parsed.split("/")[2] if parsed.startswith("https://") else ""
        for kw in cfg.get("promo_profile_keywords") or []:
            if _fold(kw) and _fold(kw) in _fold(host + " " + parsed):
                return True
    return False


def author_key(quote):
    aid = str(quote.get("author_id") or "").strip()
    if aid:
        return aid
    handle = str(quote.get("handle") or "").strip().lstrip("@")
    return ("h:" + handle.casefold()) if handle else ""


def remember_quoter(st, quote, source_id):
    key = author_key(quote)
    if not key or not source_id:
        return
    bucket = st.setdefault("quoter_sources", {}).setdefault(key, [])
    sid = str(source_id)
    if sid not in bucket:
        bucket.append(sid)


def is_repeat_quoter(st, quote):
    key = author_key(quote)
    if not key:
        return False
    sources = (st.get("quoter_sources") or {}).get(key) or []
    return len(set(str(s) for s in sources)) >= 2


def has_promo_trait(quote):
    if symbol_only_name(quote.get("name") or ""):
        return True
    tags = quote.get("hashtags") or []
    return len(tags) >= 1


def _posted_ts(quote):
    from common import parse_iso, snowflake_time
    dt = parse_iso(quote.get("posted_at"))
    if dt is None:
        dt = snowflake_time(quote.get("id"))
    return dt.timestamp() if dt is not None else None


def promo_burst_ids(quotes, cfg):
    """Quote ids that sit in a 15-minute window with another promo-trait account."""
    window = float(cfg.get("promo_burst_minutes") or 15) * 60.0
    by_source = {}
    for q in quotes:
        if not isinstance(q, dict) or not q.get("id"):
            continue
        sid = str((q.get("source") or {}).get("id") or q.get("source_id") or "")
        if not sid:
            continue
        by_source.setdefault(sid, []).append(q)
    hit = set()
    for group in by_source.values():
        timed = []
        for q in group:
            ts = _posted_ts(q)
            if ts is None:
                continue
            timed.append((ts, q))
        timed.sort(key=lambda t: t[0])
        n = len(timed)
        for i in range(n):
            ts_i, qi = timed[i]
            if not has_promo_trait(qi):
                continue
            authors = {author_key(qi)}
            members = {str(qi["id"])}
            for j in range(n):
                if i == j:
                    continue
                ts_j, qj = timed[j]
                if abs(ts_j - ts_i) > window:
                    continue
                if not has_promo_trait(qj):
                    continue
                authors.add(author_key(qj))
                members.add(str(qj["id"]))
            if len([a for a in authors if a]) >= 2:
                hit.update(members)
    return hit


def detect_signals(quote, user, st, cfg, burst_ids=None):
    signals = []
    tags = quote.get("hashtags") if quote.get("hashtags") is not None else hashtags_of(None, quote.get("text"))
    if promo_hashtag_hit(tags, cfg):
        signals.append("promo_hashtag")
    source_id = str((quote.get("source") or {}).get("id") or quote.get("source_id") or "")
    urls = quote.get("external_urls")
    if urls is None:
        urls = external_urls_of({"text": quote.get("text") or "", "entities": quote.get("entities")}, source_id)
    if urls:
        signals.append("external_link")
    if is_repeat_quoter(st, quote):
        signals.append("repeat_quoter")
    if burst_ids is not None and str(quote.get("id")) in burst_ids:
        signals.append("promo_burst")
    elif burst_ids is None and quote.get("_burst"):
        signals.append("promo_burst")
    if promo_profile_hit(user or quote.get("user") or {}, cfg):
        signals.append("promo_profile")
    return [s for s in SIGNAL_ORDER if s in signals]
