"""Displayed quote text drops redundant X status / photo / video URLs."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))

from textutil import strip_x_status_urls  # noqa: E402


class DisplayTextTest(unittest.TestCase):
    def test_strips_twitter_status_and_photo_urls(self):
        raw = ("マッチした子とほんとに会えた笑\n"
               "#マチアプ #匿名チャット #ランダムチャット "
               "https://x.com/Livveel/status/2134878321548902788/photo/1 "
               "https://twitter.com/marsha20364/status/2134871878347198673")
        cleaned = strip_x_status_urls(raw)
        self.assertEqual(cleaned, "マッチした子とほんとに会えた笑\n#マチアプ #匿名チャット #ランダムチャット")
        self.assertNotIn("https://", cleaned)
        self.assertNotIn("/photo/1", cleaned)
        self.assertNotIn("/status/", cleaned)

    def test_strips_video_urls_and_keeps_site_links(self):
        raw = "見て https://x.com/user/status/123/video/1 続き https://momentary.link/LrWhBi"
        cleaned = strip_x_status_urls(raw)
        self.assertEqual(cleaned, "見て 続き https://momentary.link/LrWhBi")

    def test_app_js_strips_the_same_urls(self):
        js = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        self.assertIn("cleanDisplayText", js)
        self.assertIn("cleanQuoteBody", js)
        self.assertIn("cleanSourceBody", js)
        self.assertIn("normUrl", js)
        self.assertIn("x|twitter", js)
        self.assertIn("photo|video", js)
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        self.assertIn("絞り込み・よく引用するアカウント", html)
        self.assertIn('id="sort"', html)
        self.assertIn("<!-- MUSE-DATA:START -->", html)
        css = open(os.path.join(ROOT, "styles.css"), encoding="utf-8").read()
        self.assertIn("max-width: 1160px", css)
        self.assertIn("min-width: 860px", css)


if __name__ == "__main__":
    unittest.main()
