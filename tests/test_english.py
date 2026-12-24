"""The English switch replaces the app's own words and leaves mail alone. Made-up text."""

import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent / "app/english.js").read_text()
BODY = """<title>Job Agent · 求职简报</title><button id="lang"></button>
<h1>投了 8 个岗位，1 个有了回复</h1><p id="when">12 月 22 日，星期二　·　上次同步 12/22 09:00</p>
<b id="co">北辰科技</b><p id="sum">轮次待核对 · 12/24 15:00 · 北辰科技</p><pre>已拒绝</pre>
<strong>8 <em>个</em></strong><input placeholder="问问你的求职进展"><div id="chat"></div>"""


class EnglishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError as exc:
            raise unittest.SkipTest("no playwright") from exc
        cls.play = sync_playwright().start()
        cls.addClassCleanup(cls.play.stop)
        try:
            cls.app = cls.play.chromium.launch()
        except Error as exc:
            raise unittest.SkipTest("no browser") from exc
        cls.addClassCleanup(cls.app.close)

    def test_switch(self):
        tab = self.app.new_page()
        self.addCleanup(tab.close)
        page = BODY + f"<script>{SCRIPT}</script>"
        tab.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=page))
        tab.goto("https://app.example/")
        self.assertEqual(tab.inner_text("h1"), "投了 8 个岗位，1 个有了回复")  # Chinese until asked
        with tab.expect_navigation():
            tab.click("#lang")
        self.assertEqual(tab.title(), "Job Agent")
        self.assertEqual(tab.inner_text("h1"), "8 applications, 1 reply")
        self.assertEqual(tab.inner_text("#when"), "Tue, Dec 22 · last sync 12/22 09:00")
        self.assertEqual(tab.inner_text("#co"), "北辰科技")
        self.assertEqual(tab.inner_text("#sum"), "Round to be checked · 12/24 15:00 · 北辰科技")
        self.assertEqual(tab.inner_text("pre"), "已拒绝")
        self.assertEqual(tab.inner_text("strong").strip(), "8")
        self.assertEqual(tab.get_attribute("input", "placeholder"), "Ask about your job search")
        # What the question box adds later is translated too.
        tab.evaluate("document.querySelector('#chat').innerHTML = '<summary>面试 · 共 4 条</summary>'")
        tab.wait_for_function("document.querySelector('#chat').textContent === 'Interviews (4)'")
        with tab.expect_navigation():
            tab.click("#lang")
        self.assertEqual(tab.inner_text("h1"), "投了 8 个岗位，1 个有了回复")


if __name__ == "__main__":
    unittest.main()
