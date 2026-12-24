"""The English switch replaces the app's own words and leaves mail alone. Made-up text."""

import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent / "app/english.js").read_text()
BODY = """<title>Job Agent · 求职简报</title><button id="lang"></button>
<h1>投了 8 个岗位，1 个有了回复</h1><p id="when">12 月 22 日，星期二　·　上次同步 12/22 09:00</p>
<b id="co">北辰科技</b><p id="sum">轮次待核对 · 12/24 15:00 · 北辰科技</p><pre>已拒绝</pre>
<b id="own" translate="no">已拒绝</b><select><option id="sent">已拒绝</option><option id="shown" value="r">已拒绝</option></select>
<p id="doubt">信里写的岗位是「系统设计」，和你登记的「编码」对不上。</p><p id="search">上次检索 12/20 04:00 · 新增 3 个</p><p id="mixed">北辰科技 · 新增 3 个；待核对</p>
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
        self.assertEqual(tab.inner_text("#own"), "已拒绝")
        # An option without a value sends its text, so that text must not change.
        self.assertEqual(tab.text_content("#sent"), "已拒绝")
        self.assertEqual(tab.text_content("#shown"), "Rejected")
        self.assertEqual(tab.inner_text("#doubt"), "The email names the role “系统设计”, but you recorded “编码”.")
        self.assertEqual(
            tab.evaluate("tell('没有得到回答：模型没有响应，请确认已运行 make up')"),
            "No answer: the model did not respond. Check that make up is running",
        )
        self.assertEqual(tab.inner_text("#search"), "Last search 12/20 04:00 · 3 new")
        self.assertEqual(tab.inner_text("#mixed"), "北辰科技 · 3 new; To check")
        self.assertEqual(tab.evaluate("tell('删除这题和写好的答案？删除后找不回来。')")[:6], "Delete")
        self.assertEqual(tab.get_attribute("input", "placeholder"), "Ask about your job search")
        # What the question box adds later is translated too.
        tab.evaluate("document.querySelector('#chat').innerHTML = '<summary>面试 · 共 4 条</summary>'")
        tab.wait_for_function("document.querySelector('#chat').textContent === 'Interviews (4)'")
        with tab.expect_navigation():
            tab.click("#lang")
        self.assertEqual(tab.inner_text("h1"), "投了 8 个岗位，1 个有了回复")

    def test_blocked_storage_keeps_the_page_working(self):
        tab = self.app.new_page()
        self.addCleanup(tab.close)
        tab.set_content(BODY)
        block = "Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('blocked') }});"
        # An opaque origin has no storage of its own either; the definition makes the reason explicit.
        tab.add_script_tag(content=block + SCRIPT)
        self.assertEqual(tab.evaluate("tell('已拒绝')"), "已拒绝")


if __name__ == "__main__":
    unittest.main()
