"""Hard-coded safety filters stay on. exclude_phrases is the only editable list."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
from textutil import exclusion_reason  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ExclusionTest(unittest.TestCase):
    def test_minor_terms(self):
        samples = ["炉裏", "ロリ", "制服", "放課後の学校", "高校生", "高校一年", "中学", "小学", "未成年",
                   "今日はJKです", "JC生", "lolita", "underage", "a child", "children",
                   "07生", "ランダムチャット 07", "０７", "JK"]
        for s in samples:
            self.assertEqual(exclusion_reason(s, []), "minor", s)

    def test_07_does_not_match_inside_a_longer_number(self):
        for s in ["2007年の話", "107人きた", "番号は1207"]:
            self.assertIsNone(exclusion_reason(s, []), s)

    def test_voyeur_terms(self):
        for s in ["逆さ", "逆さ鳥", "逆さ撮り", "盗撮", "upskirt", "hidden cam", "hidden-cam", "hiddencam"]:
            self.assertEqual(exclusion_reason(s, []), "voyeur", s)

    def test_lookalikes_are_kept(self):
        for s in ["folklore", "JCBカード", "grandchild", "普通の投稿です", "ランダムチャット作った"]:
            self.assertIsNone(exclusion_reason(s, []), s)

    def test_url_slug_does_not_count(self):
        self.assertIsNone(exclusion_reason("写真 https://example.com/child/photo", []))
        self.assertIsNone(exclusion_reason("リンク https://example.com/07/room", []))

    def test_nfkc(self):
        self.assertEqual(exclusion_reason("ﾛﾘ", []), "minor")
        self.assertEqual(exclusion_reason("ＪＫ", []), "minor")

    def test_config_does_not_carry_a_switch_for_safety_terms(self):
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual(cfg["exclude_phrases"], [])
        self.assertNotIn("safety_exclusions", cfg)
        self.assertNotIn("minor_terms", cfg)
        self.assertEqual(cfg["budget"]["daily_calls"], 200)
        self.assertEqual(cfg["budget"]["account_reserve"], 300)
        self.assertEqual(cfg["budget"]["max_calls_per_run"], 15)
        self.assertEqual(cfg["budget"]["max_calls_per_round"], 15)
        self.assertIn("マッチした", cfg["promo_phrases"])
        self.assertIn("実在するの", cfg["promo_phrases"])
        self.assertEqual(cfg["promo_burst_minutes"], 30)
        self.assertEqual(cfg["max_results"], 25)
        self.assertEqual(cfg["max_pages_per_post"], 1)
        self.assertEqual(cfg["max_quotes"], 5000)
        for tag in ("裏アカ女子", "裏垢女子", "うらあか女子", "おなでん", "M男", "承認欲求"):
            self.assertIn(tag, cfg["promo_hashtags"])


if __name__ == "__main__":
    unittest.main()
