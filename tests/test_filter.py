"""Relaxed affiliate signals: burst without hashtags, promo phrases, bot handles."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))

from common import load_config  # noqa: E402
from filter import (bot_handle_jp_hit, detect_signals, promo_burst_ids,  # noqa: E402
                    promo_phrase_hit)


def quote(qid, handle, name, text, posted, source_id="src1", author_id=None, tags=None):
    return {
        "id": qid,
        "handle": handle,
        "name": name,
        "text": text,
        "posted_at": posted,
        "author_id": author_id or handle,
        "hashtags": tags or [],
        "source_id": source_id,
        "source": {"id": source_id},
        "external_urls": [],
    }


class FilterSignalTest(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.st = {"quoter_sources": {}}

    def test_promo_burst_without_hashtags_or_emoji_names(self):
        quotes = [
            quote("1", "Laquand58114883", "田中くん", "これ知ってる人いる？",
                  "2026-12-19T13:33:14+09:00"),
            quote("2", "madorita21", "はーと", "ほんとに実在するの？",
                  "2026-12-19T13:37:38+09:00"),
            quote("3", "thoufeeqbhaseer", "ʰⁱⁿᵃ", "この人どこの誰なの",
                  "2026-12-19T13:42:31+09:00"),
        ]
        hit = promo_burst_ids(quotes, self.cfg)
        self.assertEqual(hit, {"1", "2", "3"})
        for q in quotes:
            signals = detect_signals(q, {}, self.st, self.cfg, burst_ids=hit)
            self.assertIn("promo_burst", signals)

    def test_promo_burst_three_accounts_within_two_hours(self):
        quotes = [
            quote("a", "user_a", "あ", "ただの感想です", "2026-12-19T10:00:00+09:00"),
            quote("b", "user_b", "い", "なるほど", "2026-12-19T10:50:00+09:00"),
            quote("c", "user_c", "う", "メモ", "2026-12-19T11:40:00+09:00"),
        ]
        hit = promo_burst_ids(quotes, self.cfg)
        self.assertEqual(hit, {"a", "b", "c"})

    def test_single_plain_quote_is_not_a_burst(self):
        quotes = [quote("z", "plainuser", "たろう", "すごいアプリだね、使ってみたい",
                        "2026-12-19T11:00:00+09:00")]
        self.assertEqual(promo_burst_ids(quotes, self.cfg), set())
        signals = detect_signals(quotes[0], {}, self.st, self.cfg, burst_ids=set())
        self.assertEqual(signals, [])

    def test_promo_phrase_examples(self):
        samples = [
            "これ知ってる人いる？",
            "ほんとに実在するの？",
            "この人どこの誰なの",
            "流行るねコレはww",
            "最悪なお兄さんとマッチしたwwwww",
            "マッチした女、勝負下着を事前に見せんなよｗｗ",
            "え、こんな神コミュできてたん？？？",
        ]
        for text in samples:
            self.assertTrue(promo_phrase_hit(text, self.cfg), text)
            q = quote("p", "plainuser", "たろう", text, "2026-12-19T11:00:00+09:00")
            signals = detect_signals(q, {}, self.st, self.cfg, burst_ids=set())
            self.assertIn("promo_phrase", signals, text)

    def test_bot_handle_jp_detects_bought_accounts(self):
        samples = [
            quote("k", "KathyReed335608", "Kathy Reed", "流行るねコレはww",
                  "2026-12-19T23:55:00+09:00"),
            quote("l", "Laquand58114883", "田中くん", "これ知ってる人いる？",
                  "2026-12-19T13:33:14+09:00"),
            quote("y", "yakuza35859", "鈴木樹", "え、こんな神コミュできてたん？？？",
                  "2026-12-21T00:27:48+09:00"),
        ]
        for q in samples:
            self.assertTrue(bot_handle_jp_hit(q), q["handle"])
            signals = detect_signals(q, {}, self.st, self.cfg, burst_ids=set())
            self.assertIn("bot_handle_jp", signals, q["handle"])

    def test_plain_handle_is_not_bot(self):
        q = quote("n", "plainuser", "たろう", "すごいアプリだね、使ってみたい",
                  "2026-12-19T11:00:00+09:00")
        self.assertFalse(bot_handle_jp_hit(q))


if __name__ == "__main__":
    unittest.main()
