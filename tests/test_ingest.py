"""Affiliate filter on the reference quoted-posts payload, plus ordinary / safety drops."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))

SOURCE_ID = "2134192860425765354"
AFFILIATE_IDS = [
    "2134249535644000592",
    "2134249439024025961",
    "2134249345730101415",
    "2134249225278074881",
    "2134249124270846052",
]
RT_ID = "2134359876633874702"


def load_ref():
    with open(os.path.join(ROOT, "tests", "fixtures", "quote-feed-reference.json"), encoding="utf-8") as f:
        return json.load(f)


class IngestFilterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.prev = os.environ.get("CHATSITE_QUOTE_FEED_ROOT")
        os.environ["CHATSITE_QUOTE_FEED_ROOT"] = self.tmp
        os.makedirs(os.path.join(self.tmp, "state"))
        os.makedirs(os.path.join(self.tmp, "data"))
        shutil.copy(os.path.join(ROOT, "config.json"), os.path.join(self.tmp, "config.json"))
        shutil.copy(os.path.join(ROOT, "index.html"), os.path.join(self.tmp, "index.html"))
        ref = load_ref()
        src = ref["example_source_post"]
        feed = {
            "generated_at": "2026-12-20T00:00:00+09:00",
            "count": 1,
            "posts": [src],
        }
        self.source_path = os.path.join(self.tmp, "source-feed.json")
        with open(self.source_path, "w", encoding="utf-8") as f:
            json.dump(feed, f, ensure_ascii=False)
        cfg = json.load(open(os.path.join(self.tmp, "config.json"), encoding="utf-8"))
        cfg["source_feed_path"] = self.source_path
        cfg["source_feed_url"] = ""
        with open(os.path.join(self.tmp, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        self.ref = ref

    def tearDown(self):
        if self.prev is None:
            os.environ.pop("CHATSITE_QUOTE_FEED_ROOT", None)
        else:
            os.environ["CHATSITE_QUOTE_FEED_ROOT"] = self.prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_result(self, payload, name="result.txt"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("X reads left for this user: 20 of 30 this minute, 800 of 1000 today\n")
            f.write(json.dumps(payload, ensure_ascii=False))
        return path

    def _plan_and_ingest(self, payload):
        from common import load_all, load_config, now_utc, save_all, sync_sources
        from ingest import absorb_quoted, reclassify
        from feed import build_feed
        cfg = load_config()
        st, sources, quotes, seen = load_all(cfg)
        now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        sync_sources(st, sources, cfg, now)
        spec = {"kind": "quoted", "source_id": SOURCE_ID}
        run = {"new_quotes": 0, "used": 0}
        with contextlib.redirect_stderr(io.StringIO()):
            absorb_quoted(st, sources, quotes, seen, payload, now, cfg, spec, run)
            reclassify(st, quotes, seen, cfg)
            build_feed(st, sources, quotes, seen, now, cfg)
        save_all(st, sources, quotes, seen)
        return st, sources, quotes, seen

    def test_reference_payload_keeps_five_affiliate_quotes_and_drops_rt(self):
        payload = self.ref["example_get_posts_quoted_posts_response"]
        st, sources, quotes, seen = self._plan_and_ingest(payload)
        kept = [qid for qid, q in quotes.items() if q.get("qualified")]
        self.assertEqual(sorted(kept), sorted(AFFILIATE_IDS))
        self.assertEqual(seen.get(RT_ID), "retweet")
        self.assertNotIn(RT_ID, quotes)
        for qid in AFFILIATE_IDS:
            self.assertTrue(quotes[qid]["signals"])
            self.assertIn("promo_hashtag", quotes[qid]["signals"])
        feed = json.load(open(os.path.join(self.tmp, "data", "chatsite-quote-feed.json"), encoding="utf-8"))
        self.assertEqual(feed["quoteCount"], 5)
        self.assertEqual(feed["sourceCount"], 1)
        self.assertEqual({q["id"] for q in feed["quotes"]}, set(AFFILIATE_IDS))

    def test_ordinary_quote_is_dropped(self):
        payload = {
            "data": [{
                "author_id": "1",
                "created_at": "2026-12-19T11:00:00.000Z",
                "id": "2134249000000000001",
                "public_metrics": {"impression_count": 10, "like_count": 1, "repost_count": 0,
                                   "quote_count": 0, "reply_count": 0, "bookmark_count": 0},
                "referenced_posts": [{"id": SOURCE_ID, "type": "quoted"}],
                "text": "すごいアプリだね、使ってみたい",
                "url": "https://x.com/plainuser/status/2134249000000000001",
            }],
            "includes": {"users": [{"id": "1", "name": "たろう", "username": "plainuser"}]},
            "meta": {"result_count": 1},
        }
        st, sources, quotes, seen = self._plan_and_ingest(payload)
        self.assertEqual(seen.get("2134249000000000001"), "ordinary")
        self.assertFalse(quotes["2134249000000000001"].get("qualified"))
        self.assertGreaterEqual(st["excluded_counts"]["ordinary"], 1)

    def test_minor_and_voyeur_are_dropped(self):
        payload = {
            "data": [
                {
                    "author_id": "2",
                    "created_at": "2026-12-19T11:00:00.000Z",
                    "entities": {"hashtags": [{"tag": "裏アカ女子"}]},
                    "id": "2134249000000000002",
                    "public_metrics": {"impression_count": 10, "like_count": 1, "repost_count": 0,
                                       "quote_count": 0, "reply_count": 0, "bookmark_count": 0},
                    "referenced_tweets": [{"id": SOURCE_ID, "type": "quoted"}],
                    "text": "高校の制服かわいい #裏アカ女子",
                    "url": "https://x.com/badminor/status/2134249000000000002",
                },
                {
                    "author_id": "3",
                    "created_at": "2026-12-19T11:01:00.000Z",
                    "entities": {"hashtags": [{"tag": "裏アカ女子"}]},
                    "id": "2134249000000000003",
                    "public_metrics": {"impression_count": 10, "like_count": 1, "retweet_count": 0,
                                       "quote_count": 0, "reply_count": 0, "bookmark_count": 0},
                    "referenced_posts": [{"id": SOURCE_ID, "type": "quoted"}],
                    "text": "盗撮っぽい #裏アカ女子",
                    "url": "https://x.com/badvoyeur/status/2134249000000000003",
                },
            ],
            "includes": {"users": [
                {"id": "2", "name": "a", "username": "badminor"},
                {"id": "3", "name": "b", "username": "badvoyeur"},
            ]},
        }
        st, sources, quotes, seen = self._plan_and_ingest(payload)
        self.assertEqual(seen.get("2134249000000000002"), "minor")
        self.assertEqual(seen.get("2134249000000000003"), "voyeur")
        self.assertNotIn("2134249000000000002", quotes)
        self.assertNotIn("2134249000000000003", quotes)

    def test_repeat_quoter_and_external_link_signals(self):
        from common import load_all, load_config, save_all, sync_sources
        from ingest import absorb_quoted, reclassify
        cfg = load_config()
        # second source post
        feed = json.load(open(self.source_path, encoding="utf-8"))
        feed["posts"].append({
            "id": "2134192860425765999",
            "handle": "otherhost",
            "name": "other",
            "posted_at": "2026-12-19T17:00:00+09:00",
            "impressions": 100,
            "quotes": 2,
            "text": "別の紹介です https://example.com/x",
            "sites": [{"url": "https://example.com/x"}],
        })
        feed["count"] = 2
        json.dump(feed, open(self.source_path, "w", encoding="utf-8"), ensure_ascii=False)
        st, sources, quotes, seen = load_all(cfg)
        now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        sync_sources(st, sources, cfg, now)
        first = {
            "data": [{
                "author_id": "9",
                "created_at": "2026-12-19T11:00:00.000Z",
                "id": "2134249000000000009",
                "public_metrics": {"impression_count": 3, "like_count": 0, "repost_count": 0,
                                   "quote_count": 0, "reply_count": 0, "bookmark_count": 0},
                "referenced_posts": [{"id": SOURCE_ID, "type": "quoted"}],
                "text": "これ気になる https://promo.example.net/go",
                "entities": {"urls": [{"expanded_url": "https://promo.example.net/go"}]},
                "url": "https://x.com/repeater/status/2134249000000000009",
            }],
            "includes": {"users": [{"id": "9", "name": "くり", "username": "repeater"}]},
        }
        second = {
            "data": [{
                "author_id": "9",
                "created_at": "2026-12-19T12:00:00.000Z",
                "id": "2134249000000000010",
                "public_metrics": {"impression_count": 3, "like_count": 0, "repost_count": 0,
                                   "quote_count": 0, "reply_count": 0, "bookmark_count": 0},
                "referenced_posts": [{"id": "2134192860425765999", "type": "quoted"}],
                "text": "こっちも見た",
                "url": "https://x.com/repeater/status/2134249000000000010",
            }],
            "includes": {"users": [{"id": "9", "name": "くり", "username": "repeater"}]},
        }
        run = {"new_quotes": 0}
        with contextlib.redirect_stderr(io.StringIO()):
            absorb_quoted(st, sources, quotes, seen, first, now, cfg, {"source_id": SOURCE_ID}, run)
            absorb_quoted(st, sources, quotes, seen, second, now, cfg, {"source_id": "2134192860425765999"}, run)
            reclassify(st, quotes, seen, cfg)
        self.assertIn("external_link", quotes["2134249000000000009"]["signals"])
        self.assertIn("repeat_quoter", quotes["2134249000000000009"]["signals"])
        self.assertIn("repeat_quoter", quotes["2134249000000000010"]["signals"])
        self.assertTrue(quotes["2134249000000000010"]["qualified"])

    def test_reads_left_cli_and_referenced_posts(self):
        path = self._write_result(self.ref["example_get_posts_quoted_posts_response"])
        from common import _atomic_write, plan_file
        _atomic_write(plan_file(), json.dumps({
            "run_id": "t",
            "round": 1,
            "calls": {"C1": {"kind": "quoted", "tool": "get_posts_quoted_posts", "source_id": SOURCE_ID}},
        }))
        import ingest
        argv = sys.argv
        try:
            sys.argv = ["ingest.py", "--no-plan", "--reads-left=12/700", "C1=" + path]
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                ingest.main()
        finally:
            sys.argv = argv
        feed = json.load(open(os.path.join(self.tmp, "data", "chatsite-quote-feed.json"), encoding="utf-8"))
        self.assertEqual(feed["quoteCount"], 5)
        st = json.load(open(os.path.join(self.tmp, "state", "state.json"), encoding="utf-8"))
        self.assertEqual(st["budget"]["reads_left_today"], 800)


if __name__ == "__main__":
    unittest.main()
