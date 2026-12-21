#!/usr/bin/env python3
"""Pre-rendered, no-JavaScript copies of the quote feed for readers that do not run JS (e.g. Meta Muse).

Writes, from data/chatsite-quote-feed.json:
- index.html: the block between <!-- MUSE-DATA:START --> and <!-- MUSE-DATA:END -->
  (top INDEX_TOP quotes; hidden by an inline script when JS runs, so the viewer looks unchanged)
- muse.txt: plain UTF-8 text, full list
- muse.html: simple static HTML, no JS, full list
- muse/part-N.txt when muse.txt would exceed ~300KB
Never calls X. Never opens the linked sites.
"""
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import _atomic_write, feed_file, root_dir  # noqa: E402

START = "<!-- MUSE-DATA:START -->"
END = "<!-- MUSE-DATA:END -->"
INDEX_TOP = 300
SPLIT_BYTES = 300 * 1024
PART_QUOTES = 80
BASE_PAGES = "https://zeichi126-dot.github.io/chatsite-quote-feed/"
BASE_RAW = "https://raw.githubusercontent.com/zeichi126-dot/chatsite-quote-feed/main/"

MUSE_URLS = {
    "museTextUrl": BASE_PAGES + "muse.txt",
    "museTextRawUrl": BASE_RAW + "muse.txt",
    "museHtmlUrl": BASE_PAGES + "muse.html",
    "museHtmlRawUrl": BASE_RAW + "muse.html",
}

SIGNAL_LABEL = {
    "promo_hashtag": "宣伝ハッシュタグ",
    "external_link": "外部リンク",
    "repeat_quoter": "複数引用",
    "promo_burst": "同時宣伝",
    "promo_profile": "宣伝プロフィール",
    "promo_phrase": "宣伝フレーズ",
    "bot_handle_jp": "botハンドル",
}


def muse_parts_dir():
    return os.path.join(root_dir(), "muse")


def _n(v):
    try:
        return "{:,}".format(int(v))
    except (TypeError, ValueError):
        return "0"


def _when(iso):
    m = re.match(r"^(\d{4}-\d\d-\d\d)T(\d\d:\d\d)", str(iso or ""))
    return "%s %s JST" % (m.group(1), m.group(2)) if m else str(iso or "")


def header_line(feed, shown=None):
    quotes = feed.get("quotes") or []
    s = "引用リポスト 一覧（取り込み順） 更新 %s 引用 %d / 引用元 %d / アカウント %d" % (
        _when(feed.get("generated_at")),
        len(quotes),
        int(feed.get("sourceCount") or 0),
        int(feed.get("accountCount") or 0),
    )
    if shown is not None and shown < len(quotes):
        s += " ※ここには上位 %d 件。全件は %s" % (shown, MUSE_URLS["museTextUrl"])
    return s


LINKS_LINE = "JSON: %s | status: %sstatus.json | text: %s | html: %s | page: %s" % (
    BASE_PAGES + "data/chatsite-quote-feed.json", BASE_PAGES, MUSE_URLS["museTextUrl"],
    MUSE_URLS["museHtmlUrl"], BASE_PAGES)


def site_text(s):
    bits = [b for b in (s.get("label"), s.get("title")) if b]
    return (" / ".join(bits) + " " if bits else "") + str(s.get("url") or "")


def signal_text(signals):
    return " / ".join(SIGNAL_LABEL.get(s, s) for s in (signals or []))


def quote_lines(rank, q):
    src = q.get("source") or {}
    out = [
        "#%d 引用 @%s（%s） %s" % (rank, q.get("handle", ""), q.get("name", ""), _when(q.get("posted_at"))),
        "インプレッション %s / いいね %s / リポスト %s" % (
            _n(q.get("impressions")), _n(q.get("likes")), _n(q.get("reposts"))),
        "シグナル: %s" % (signal_text(q.get("signals")) or "—"),
        "ハッシュタグ: %s" % (" ".join("#" + t for t in (q.get("hashtags") or [])) or "—"),
        "引用ポスト: %s" % q.get("url", ""),
        "本文:",
    ]
    out.extend((q.get("text") or "").split("\n"))
    out.append("引用元 @%s（%s） %s" % (src.get("handle", ""), src.get("name", ""), _when(src.get("posted_at"))))
    out.append("引用元インプレッション %s / 引用数 %s" % (_n(src.get("impressions")), _n(src.get("quotes"))))
    out.append("引用元ポスト: %s" % src.get("url", ""))
    out.append("引用元本文:")
    out.extend((src.get("text") or "").split("\n"))
    sites = src.get("sites") or []
    out.append("引用元サイト（%d）:" % len(sites))
    for s in sites:
        out.append("- " + site_text(s))
    return out


def render_text(feed, limit=None, title=None):
    quotes = feed.get("quotes") or []
    use = quotes[:limit] if limit else quotes
    lines = [title or header_line(feed, len(use) if limit else None), LINKS_LINE, ""]
    for i, q in enumerate(use):
        rank = quotes.index(q) + 1 if limit else i + 1
        lines.extend(quote_lines(rank, q))
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _e(v):
    return html.escape(str(v if v is not None else ""), quote=True)


def quote_html(rank, q, indent=""):
    e = _e
    src = q.get("source") or {}
    rows = ['%s<article class="muse-post" id="muse-%s">' % (indent, e(q.get("id")))]
    rows.append('%s<h3>#%d 引用 <a href="https://x.com/%s">@%s</a>（%s）</h3>' % (
        indent, rank, e(q.get("handle")), e(q.get("handle")), e(q.get("name"))))
    rows.append('%s<p>投稿 %s ｜ インプレッション %s ｜ いいね %s ｜ シグナル %s ｜ <a href="%s">引用ポストを開く</a></p>' % (
        indent, e(_when(q.get("posted_at"))), _n(q.get("impressions")), _n(q.get("likes")),
        e(signal_text(q.get("signals")) or "—"), e(q.get("url"))))
    rows.append('%s<p class="muse-text">%s</p>' % (indent, e(q.get("text")).replace("\n", "<br>\n")))
    if q.get("hashtags"):
        rows.append('%s<p>ハッシュタグ: %s</p>' % (indent, e(" ".join("#" + t for t in q.get("hashtags") or []))))
    rows.append('%s<p>引用元 <a href="https://x.com/%s">@%s</a>（%s） ｜ %s ｜ インプレッション %s ｜ 引用 %s ｜ <a href="%s">引用元を開く</a></p>' % (
        indent, e(src.get("handle")), e(src.get("handle")), e(src.get("name")),
        e(_when(src.get("posted_at"))), _n(src.get("impressions")), _n(src.get("quotes")), e(src.get("url"))))
    rows.append('%s<p class="muse-text">%s</p>' % (indent, e(src.get("text")).replace("\n", "<br>\n")))
    rows.append("%s<ul>" % indent)
    for s in src.get("sites") or []:
        bits = [e(b) for b in (s.get("label"), s.get("title")) if b]
        label = (" ｜ ".join(bits) + " ｜ ") if bits else ""
        rows.append('%s<li>%s<a href="%s">%s</a></li>' % (indent, label, e(s.get("url")), e(s.get("url"))))
    rows.append("%s</ul>" % indent)
    rows.append("%s</article>" % indent)
    return "\n".join(rows)


def links_html():
    return ('<p>JSON: <a href="%s">%s</a> ｜ status: <a href="%sstatus.json">%sstatus.json</a> ｜ '
            'text: <a href="%s">%s</a> ｜ html: <a href="%s">%s</a></p>') % (
        BASE_PAGES + "data/chatsite-quote-feed.json", BASE_PAGES + "data/chatsite-quote-feed.json",
        BASE_PAGES, BASE_PAGES, MUSE_URLS["museTextUrl"], MUSE_URLS["museTextUrl"],
        MUSE_URLS["museHtmlUrl"], MUSE_URLS["museHtmlUrl"])


def render_index_block(feed):
    quotes = feed.get("quotes") or []
    use = quotes[:INDEX_TOP]
    out = [START,
           '<section id="muse-data">',
           "<h2>" + _e(header_line(feed, len(use))) + "</h2>",
           links_html()]
    for i, q in enumerate(use, 1):
        out.append(quote_html(i, q))
    out.append("</section>")
    out.append('<script>document.getElementById("muse-data").style.display="none";<' + '/script>')
    out.append(END)
    return "\n".join(out)


def render_muse_html(feed):
    quotes = feed.get("quotes") or []
    out = ["<!doctype html>", '<html lang="ja">', "<head>", '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           "<title>引用リポスト 一覧（テキスト版）</title>",
           "<style>body{font-family:sans-serif;line-height:1.6;max-width:900px;margin:0 auto;padding:12px}"
           "article{border-top:1px solid #ccc;padding:8px 0}h3{margin:4px 0;font-size:1em}.muse-text{white-space:normal}</style>",
           "</head>", "<body>", START,
           "<h1>" + _e(header_line(feed)) + "</h1>",
           links_html()]
    for i, q in enumerate(quotes, 1):
        out.append(quote_html(i, q))
    out.append(END)
    out.extend(["</body>", "</html>"])
    return "\n".join(out) + "\n"


def load_feed():
    with open(feed_file(), encoding="utf-8") as f:
        return json.load(f)


def generate(feed=None):
    import glob
    feed = feed or load_feed()
    root = root_dir()
    quotes = feed.get("quotes") or []

    index_path = os.path.join(root, "index.html")
    page = None
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as f:
            page = f.read()
    block = render_index_block(feed)
    new_page = page
    if page is None:
        pass
    elif START in page and END in page:
        a = page.index(START)
        b = page.index(END) + len(END)
        new_page = page[:a] + block + page[b:]
    else:
        new_page = page.replace("</body>", block + "\n</body>", 1)
    if page is not None and new_page != page:
        _atomic_write(index_path, new_page)

    text = render_text(feed)
    _atomic_write(os.path.join(root, "muse.txt"), text)
    _atomic_write(os.path.join(root, "muse.html"), render_muse_html(feed))

    pdir = muse_parts_dir()
    parts = []
    if len(text.encode("utf-8")) > SPLIT_BYTES:
        os.makedirs(pdir, exist_ok=True)
        n_parts = (len(quotes) + PART_QUOTES - 1) // PART_QUOTES
        for n in range(1, n_parts + 1):
            chunk = quotes[n * PART_QUOTES - PART_QUOTES:n * PART_QUOTES]
            lines = ["引用リポスト 一覧 part %d/%d 更新 %s" % (n, n_parts, _when(feed.get("generated_at"))), ""]
            for j, q in enumerate(chunk):
                lines.extend(quote_lines((n - 1) * PART_QUOTES + j + 1, q))
                lines.append("")
            name = "part-%d.txt" % n
            _atomic_write(os.path.join(pdir, name), "\n".join(lines).rstrip("\n") + "\n")
            parts.append({"pages": BASE_PAGES + "muse/" + name, "raw": BASE_RAW + "muse/" + name})
        keep = {"part-%d.txt" % n for n in range(1, n_parts + 1)}
    else:
        keep = set()
    for old in glob.glob(os.path.join(pdir, "part-*.txt")):
        if os.path.basename(old) not in keep:
            os.remove(old)
    if os.path.isdir(pdir) and not os.listdir(pdir):
        os.rmdir(pdir)
    return {"museParts": parts}


def status_update(extra):
    from feed import status_file
    path = status_file()
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, json.JSONDecodeError):
        return
    st.update(MUSE_URLS)
    st.update(extra)
    _atomic_write(path, json.dumps(st, ensure_ascii=False, indent=1) + "\n")


def main():
    status_update(generate())
    print("muse output regenerated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
