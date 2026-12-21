"""Priority queue: new/increased quotes first, then newest→oldest backfill. quotes==0 skipped."""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
from common import default_state, jst_iso, load_config  # noqa: E402
from plan import make_plan, queue_sources, quoted_arguments, start_run  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rec(pid, quotes, first_seen, posted, checked=0, checked_quotes=None):
    return {
        "id": pid,
        "first_seen_at": first_seen,
        "posted_at": posted,
        "last_known_quotes": quotes,
        "checked_quotes": checked_quotes,
        "last_checked_at": "2026-12-19T00:00:00+09:00" if checked else None,
        "checked_count": checked,
        "source": {"id": pid, "quotes": quotes, "posted_at": posted},
    }


def armed(sources, reads=None, used=0, last_sync=None):
    c = load_config()
    st = default_state(c)
    st["budget"]["utc_day"] = NOW.strftime("%Y-%m-%d")
    st["budget"]["used"] = used
    st["budget"]["reads_left_today"] = reads
    st["last_sync_at"] = last_sync
    start_run(st, NOW, c)
    return st, c, sources


class QueueOrderTest(unittest.TestCase):
    def test_quotes_zero_are_skipped(self):
        sources = {
            "1": rec("1", 0, "2026-12-20T10:00:00+09:00", "2026-12-20T09:00:00+09:00"),
            "2": rec("2", 3, "2026-12-20T10:00:00+09:00", "2026-12-20T08:00:00+09:00"),
        }
        self.assertEqual(queue_sources(sources, None), ["2"])

    def test_new_posts_come_before_backfill_newest_first(self):
        last = "2026-12-20T09:00:00+09:00"
        sources = {
            "10": rec("10", 2, "2026-12-20T10:00:00+09:00", "2026-12-18T00:00:00+09:00"),
            "11": rec("11", 4, "2026-12-20T11:00:00+09:00", "2026-12-17T00:00:00+09:00"),
            "20": rec("20", 5, "2026-12-19T00:00:00+09:00", "2026-12-19T12:00:00+09:00"),
            "21": rec("21", 1, "2026-12-19T00:00:00+09:00", "2026-12-16T12:00:00+09:00"),
        }
        self.assertEqual(queue_sources(sources, last), ["11", "10", "20", "21"])

    def test_increased_quotes_are_priority_one(self):
        last = "2026-12-20T09:00:00+09:00"
        sources = {
            "30": rec("30", 9, "2026-12-18T00:00:00+09:00", "2026-12-18T00:00:00+09:00",
                      checked=1, checked_quotes=4),
            "31": rec("31", 2, "2026-12-19T00:00:00+09:00", "2026-12-19T00:00:00+09:00"),
            "32": rec("32", 3, "2026-12-18T00:00:00+09:00", "2026-12-17T00:00:00+09:00",
                      checked=1, checked_quotes=3),
        }
        self.assertEqual(queue_sources(sources, last), ["30", "31"])

    def test_backfill_orders_posted_at_then_numeric_id(self):
        last = "2026-12-20T12:00:00+09:00"
        sources = {
            "100": rec("100", 1, "2026-12-19T00:00:00+09:00", "2026-12-18T10:00:00+09:00"),
            "200": rec("200", 1, "2026-12-19T00:00:00+09:00", "2026-12-18T10:00:00+09:00"),
            "150": rec("150", 1, "2026-12-19T00:00:00+09:00", "2026-12-18T11:00:00+09:00"),
        }
        self.assertEqual(queue_sources(sources, last), ["150", "200", "100"])

    def test_plan_emits_quoted_posts_calls(self):
        sources = {
            "2134192860425765354": rec(
                "2134192860425765354", 8,
                "2026-12-20T10:00:00+09:00", "2026-12-19T16:43:23+09:00"),
        }
        st, c, sources = armed(sources)
        calls, info = make_plan(st, sources, NOW, c)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["tool"], "get_posts_quoted_posts")
        args = calls[0]["arguments"]
        self.assertEqual(args["id"], "2134192860425765354")
        self.assertEqual(args["max_results"], 25)
        self.assertEqual(args["exclude"], ["retweets"])
        self.assertEqual(args["expansions"], ["author_id", "referenced_posts"])
        self.assertNotIn("referenced_tweets.id", args["expansions"])
        self.assertNotIn("referenced_tweets", args.get("post.fields") or [])
        self.assertNotIn("referenced_posts", args.get("post.fields") or [])
        self.assertIn("referenced_posts", args.get("expansions") or [])

    def test_round_caps_at_fifteen(self):
        sources = {}
        for i in range(20):
            pid = str(1000 + i)
            sources[pid] = rec(pid, 2, "2026-12-20T10:00:00+09:00", "2026-12-19T10:%02d:00+09:00" % i)
        st, c, sources = armed(sources)
        calls, info = make_plan(st, sources, NOW, c)
        self.assertEqual(len(calls), 15)
        self.assertFalse(info["done"])

    def test_post_fields_omit_referenced_posts(self):
        from plan import POST_FIELDS, EXPANSIONS
        self.assertNotIn("referenced_posts", POST_FIELDS)
        self.assertNotIn("referenced_tweets", POST_FIELDS)
        self.assertIn("referenced_posts", EXPANSIONS)

    def test_no_call_when_reads_left_below_reserve(self):
        sources = {"1": rec("1", 2, "2026-12-20T10:00:00+09:00", "2026-12-20T09:00:00+09:00")}
        st, c, sources = armed(sources, reads=299)
        calls, info = make_plan(st, sources, NOW, c)
        self.assertEqual(calls, [])
        self.assertEqual(info["reason"], "account-reserve")

    def test_quoted_arguments_helper(self):
        args = quoted_arguments("99", load_config())
        self.assertEqual(args["exclude"], ["retweets"])
        self.assertEqual(args["expansions"], ["author_id", "referenced_posts"])
        self.assertNotIn("referenced_posts", args.get("post.fields") or [])


if __name__ == "__main__":
    unittest.main()
