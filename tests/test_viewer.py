"""Viewer UI: quoting-account badges, strips, sort, and multi-account filter."""
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ViewerQuotingAccountsTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
            return fh.read()

    def test_ui_sources_include_quoting_account_scan_features(self):
        app = self.read("app.js")
        css = self.read("styles.css")
        page = self.read("index.html")
        self.assertIn("引用垢数が多い順", app)
        self.assertIn("複数垢（2垢以上）", app)
        self.assertIn("垢が引用", app)
        self.assertIn("件の引用", app)
        self.assertIn("この引用元: ", app)
        self.assertIn("acct-strip", app)
        self.assertIn("quoting_accounts", app)
        self.assertIn("残り ", app)
        self.assertIn("件をすべて表示", app)
        self.assertIn("折りたたむ", app)
        self.assertIn("次の引用元へ", app)
        self.assertIn("expandedSources", app)
        self.assertIn(".acct-badge.hot", css)
        self.assertIn(".acct-badge.warm", css)
        self.assertIn(".acct-strip", css)
        self.assertIn(".src-multi", css)
        self.assertIn(".fold-btn", css)
        self.assertIn(".next-source", css)
        self.assertIn(".quotes-end", css)
        self.assertIn("margin: 0 0 32px", css)
        self.assertIn("max-width: 1080px", css)
        self.assertEqual(page.count("<!-- MUSE-DATA:START -->"), 1)
        self.assertEqual(page.count("<!-- MUSE-DATA:END -->"), 1)
        ui = page[:page.index("<!-- MUSE-DATA:START -->")]
        self.assertIn('id="quick"', ui)
        self.assertIn('id="sort"', ui)
        self.assertIn('id="media"', ui)
        self.assertIn('src="./app.js"', ui)
        self.assertIn("テキスト引用", app)
        self.assertIn("画像引用", app)
        self.assertIn("chatsite_quote_feed_tab_v1", app)

    def test_ui_sources_include_hide_and_restore_features(self):
        app = self.read("app.js")
        css = self.read("styles.css")
        self.assertIn("この引用を非表示", app)
        self.assertIn("この垢を非表示", app)
        self.assertIn("chatsite_quote_feed_hidden_v1", app)
        self.assertIn("非表示にしました", app)
        self.assertIn("を非表示にしました", app)
        self.assertIn("元に戻す", app)
        self.assertIn("非表示を管理", app)
        self.assertIn("引用の非表示をすべて戻す", app)
        self.assertIn("すべて元に戻す", app)
        self.assertIn("除外リストをコピー", app)
        self.assertIn("コピーしました", app)
        self.assertIn("localStorage", app)
        self.assertIn(".hide-quote", css)
        self.assertIn(".hide-account", css)
        self.assertIn(".undo-toast", css)
        self.assertIn(".hidden-panel", css)
        self.assertIn(".hidden-toggle", css)

    def test_headless_viewer_quoting_account_flow(self):
        proc = subprocess.run(
            ["node", os.path.join(ROOT, "tests", "viewer_dom.js")],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("viewer quoting-account checks OK", proc.stdout)
        self.assertIn("viewer hide checks OK", proc.stdout)
        self.assertIn("viewer media-tab checks OK", proc.stdout)
