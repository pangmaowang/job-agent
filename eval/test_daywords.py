import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from daywords import dates_in

MON, THU, SUN = date(2026, 12, 21), date(2027, 3, 11), date(2026, 11, 29)


class DayWordsTest(unittest.TestCase):
    def check(self, ask, today, *want):
        got = [x.split(" = ")[1].replace(" (", "(") for x in dates_in(ask, today)]
        got = [" ".join(p.split("(")[0] for p in g.split(" to ")) for g in got]
        self.assertEqual(got, list(want), ask)

    def test_chinese(self):
        self.check("下周三有安排吗", MON, "2026-12-30")
        self.check("周三有安排吗", THU, "2027-03-17")
        self.check("这周三", THU, "2027-03-10")
        self.check("看一下下周三到下周五的日程", THU, "2027-03-17", "2027-03-19")
        self.check("看一下下下周三", THU, "2027-03-24")
        self.check(
            "查一下下周末和下下周",
            THU,
            "2027-03-20 2027-03-21",
            "2027-03-22 2027-03-28",
        )
        self.check("星期天和下下周一", MON, "2026-12-27", "2027-01-04")
        self.check("明天和后天", MON, "2026-12-22", "2026-12-23")
        self.check("大后天", SUN, "2026-12-02")
        self.check("这周有哪些面试", MON, "2026-12-21 2026-12-27")
        self.check("下周末", MON, "2027-01-02 2027-01-03")
        self.check("下周", SUN, "2026-11-30 2026-12-06")
        self.check("我 29 号下午有空吗", MON, "2026-12-29")
        self.check("3 号", MON, "2027-01-03")
        self.check("下个月31号", SUN, "2026-12-31")
        self.check("1月6日", MON, "2027-01-06")
        self.check("2027年2月3日", MON, "2027-02-03")
        self.check("月底前", MON, "2026-12-31")
        self.check("下个月的最后一天", MON, "2027-01-31")
        self.check("2月30日", MON)

    def test_english(self):
        self.check("next Monday or this Friday", THU, "2027-03-15", "2027-03-12")
        self.check("on Friday", MON, "2026-12-25")
        self.check("January 4 to January 8, 2027", MON, "2027-01-04", "2027-01-08")
        self.check("the day after tomorrow", MON, "2026-12-23")
        self.check("next week", MON, "2026-12-28 2027-01-03")
        self.check("this weekend", MON, "2026-12-26 2026-12-27")

    def test_no_dates(self):
        for ask in (
            "Pebble 最近一封邮件说了什么？",
            "底薪不低于 20 万美元",
            "I may apply",
            "5 天",
        ):
            self.check(ask, MON)


if __name__ == "__main__":
    unittest.main()
