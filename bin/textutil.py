"""Japanese check, exclusion rules, hashtags, and external URLs.

Safety exclusions are hard-coded. They are not read from config.json and cannot
be turned off by editing that file. exclude_phrases is the only editable list.

This module never fetches a URL. Hosts are classified by name only.
"""
import re
import unicodedata
from urllib.parse import urlparse

URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.I)
HASHTAG_RE = re.compile(r"[#＃]([^\s#＃]+)")
MENTION_RE = re.compile(r"@[A-Za-z0-9_]+")
TRAIL_PUNCT = ".,);:!?\"'」』、。>]"

SKIP_HOSTS = {
    "x.com", "twitter.com", "mobile.twitter.com", "mobile.x.com", "t.co",
    "pic.twitter.com", "pic.x.com", "pbs.twimg.com", "video.twimg.com",
    "abs.twimg.com", "ton.twitter.com",
}
SKIP_SUFFIXES = (".twimg.com",)
DENY_HOSTS = {
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "threads.net",
    "facebook.com", "fb.com", "note.com", "wikipedia.org", "amazon.co.jp",
    "amazon.com", "google.com", "apple.com", "apps.apple.com", "play.google.com",
    "github.com", "giphy.com", "tenor.com", "line.me", "discord.com", "discord.gg",
}

_MINOR = [
    re.compile("炉"),
    re.compile("ロリ"),
    re.compile("制服"),
    re.compile("学校"),
    re.compile("高校"),
    re.compile("中学"),
    re.compile("小学"),
    re.compile("未成年"),
    re.compile(r"(?<![A-Za-z])JK(?![A-Za-z])", re.I),
    re.compile(r"(?<![A-Za-z])JC(?![A-Za-z])", re.I),
    re.compile(r"(?<![A-Za-z])loli", re.I),
    re.compile(r"(?<![A-Za-z])underage", re.I),
    re.compile(r"(?<![A-Za-z])child", re.I),
    re.compile(r"(?<!\d)07(?!\d)"),
]
_VOYEUR = [
    re.compile("逆さ"),
    re.compile("盗撮"),
    re.compile(r"(?<![A-Za-z])upskirt", re.I),
    re.compile(r"hidden[\s_\-]*cam", re.I),
]
_JP_RE = re.compile(r"[\u3040-\u309F\u30A0-\u30FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF\u3005]")
_LETTERISH_RE = re.compile(r"[0-9A-Za-z\u3040-\u309F\u30A0-\u30FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF]")


def nfkc(text):
    return unicodedata.normalize("NFKC", text or "")


def clean_url(url):
    return (url or "").strip().rstrip(TRAIL_PUNCT)


def _host(url):
    raw = clean_url(url)
    if raw.lower().startswith("www."):
        raw = "https://" + raw
    if not re.match(r"https?://", raw, re.I):
        return ""
    try:
        host = urlparse(raw).hostname or ""
    except ValueError:
        return ""
    return host.lower()


def _skipped(host):
    if not host:
        return True
    bare = host[4:] if host.startswith("www.") else host
    if bare in SKIP_HOSTS or host in SKIP_HOSTS:
        return True
    if bare.endswith(SKIP_SUFFIXES) or host.endswith(SKIP_SUFFIXES):
        return True
    return False


def _denied(host):
    bare = host[4:] if host.startswith("www.") else host
    if bare in DENY_HOSTS or host in DENY_HOSTS:
        return True
    for suf in (".youtube.com", ".google.com", ".wikipedia.org", ".amazon.co.jp"):
        if bare.endswith(suf):
            return True
    return False


def parse_external(url):
    """Return normalized https URL or None if it is X, a CDN, or a denied host."""
    raw = clean_url(url)
    if raw.lower().startswith("www."):
        raw = "https://" + raw
    if not re.match(r"https?://", raw, re.I):
        return None
    try:
        parts = urlparse(raw)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if _skipped(host) or _denied(host):
        return None
    domain = host[4:] if host.startswith("www.") else host
    if not domain or "." not in domain:
        return None
    path = parts.path or ""
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    query = ("?" + parts.query) if parts.query else ""
    return "https://%s%s%s" % (domain, path if path != "/" else "", query)


def note_of(obj):
    if not isinstance(obj, dict):
        return {}
    note = obj.get("note_post") or obj.get("note_tweet") or {}
    return note if isinstance(note, dict) else {}


def _entity_urls(obj):
    if not isinstance(obj, dict):
        return []
    out = []
    ents = obj.get("entities") or {}
    if isinstance(ents, dict):
        out.extend(ents.get("urls") or [])
    note = note_of(obj)
    ents = note.get("entities") or {}
    if isinstance(ents, dict):
        out.extend(ents.get("urls") or [])
    return [u for u in out if isinstance(u, dict)]


def _texts(obj):
    if not isinstance(obj, dict):
        return []
    out = []
    if isinstance(obj.get("text"), str):
        out.append(obj["text"])
    note = note_of(obj)
    if isinstance(note.get("text"), str):
        out.append(note["text"])
    return out


X_STATUS_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:x|twitter)\.com/[A-Za-z0-9_]+/status/\d+(?:/(?:photo|video)/\d+)?/?",
    re.I,
)


def strip_x_status_urls(text):
    """Drop X status / photo / video URLs from displayed quote text."""
    cleaned = X_STATUS_URL_RE.sub("", text or "")
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


def display_text(post):
    if not isinstance(post, dict):
        return ""
    main = post.get("text") or ""
    note = note_of(post).get("text") or ""
    body = note if len(note) > len(main) else main
    for entity in _entity_urls(post):
        short = entity.get("url") or ""
        exp = entity.get("expanded_url") or entity.get("unwound_url") or ""
        if isinstance(short, str) and isinstance(exp, str) and short and exp and short in body:
            body = body.replace(short, exp)
    return body.replace("\r\n", "\n").replace("\r", "\n")


def refs_of(post):
    if not isinstance(post, dict):
        return []
    refs = post.get("referenced_posts") or post.get("referenced_tweets") or []
    return [r for r in refs if isinstance(r, dict)]


def is_retweet(post):
    if any(r.get("type") in ("retweeted", "reposted") for r in refs_of(post)):
        return True
    return (post.get("text") or "").startswith("RT @") if isinstance(post, dict) else False


def quoted_id_of(post):
    for r in refs_of(post):
        if r.get("type") == "quoted" and r.get("id") is not None:
            return str(r["id"])
    return None


def hashtags_of(post, text=None):
    tags = []
    seen = set()

    def add(tag):
        t = nfkc(str(tag or "")).strip().lstrip("#＃")
        if not t:
            return
        key = t.casefold()
        if key in seen:
            return
        seen.add(key)
        tags.append(t)

    if isinstance(post, dict):
        ents = post.get("entities") or {}
        if isinstance(ents, dict):
            for h in ents.get("hashtags") or []:
                if isinstance(h, dict):
                    add(h.get("tag") or h.get("text"))
                else:
                    add(h)
        note = note_of(post)
        ents = note.get("entities") or {}
        if isinstance(ents, dict):
            for h in ents.get("hashtags") or []:
                if isinstance(h, dict):
                    add(h.get("tag") or h.get("text"))
                else:
                    add(h)
    blob = text if text is not None else display_text(post)
    for m in HASHTAG_RE.finditer(blob or ""):
        add(m.group(1))
    return tags


def _is_quoted_status_url(url, source_id):
    if not url or not source_id:
        return False
    raw = clean_url(url).lower()
    return ("/status/" + str(source_id)) in raw and any(
        h in raw for h in ("x.com/", "twitter.com/")
    )


def external_urls_of(post, source_id=None):
    """Non-X, non-deny URLs on the quote post itself. Quoted X status URLs are ignored."""
    found = []
    seen = set()

    def add(raw):
        if _is_quoted_status_url(raw, source_id):
            return
        parsed = parse_external(raw)
        if not parsed or parsed in seen:
            return
        seen.add(parsed)
        found.append(parsed)

    for entity in _entity_urls(post):
        for key in ("expanded_url", "unwound_url", "url"):
            raw = entity.get(key) or ""
            if isinstance(raw, str) and raw:
                add(raw)
                break
        else:
            continue
    for text in _texts(post):
        for m in URL_RE.finditer(text):
            add(m.group(0))
    # After t.co expansion in display_text, also scan the expanded body.
    for m in URL_RE.finditer(display_text(post)):
        add(m.group(0))
    return found


def _for_match(text):
    return nfkc(URL_RE.sub(" ", text or ""))


def exclusion_reason(text, phrases=None, extra=""):
    blob = _for_match(text) + "\n" + _for_match(extra)
    for p in _MINOR:
        if p.search(blob):
            return "minor"
    for p in _VOYEUR:
        if p.search(blob):
            return "voyeur"
    folded = blob.casefold()
    for phrase in phrases or []:
        if not phrase or not str(phrase).strip():
            continue
        needle = nfkc(str(phrase)).casefold()
        if needle and needle in folded:
            return "phrase"
    return None


def has_japanese(text):
    text = URL_RE.sub(" ", text or "")
    text = HASHTAG_RE.sub(" ", text)
    text = MENTION_RE.sub(" ", text)
    return _JP_RE.search(text) is not None


def is_foreign(text, cfg=None):
    if cfg is not None and not cfg.get("require_japanese", True):
        return False
    return not has_japanese(text)


def symbol_only_name(name):
    """True when the display name is symbols/emoji only (♪, 🎶, ♡, 💕, …)."""
    raw = nfkc(name or "").strip()
    if not raw:
        return False
    compact = re.sub(r"\s+", "", raw)
    if not compact:
        return False
    return _LETTERISH_RE.search(compact) is None


def clean_avatar(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    host = (urlparse(url).hostname or "").lower()
    if host.endswith("twimg.com"):
        return url
    return None
