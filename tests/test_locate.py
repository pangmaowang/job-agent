import unittest

from app.model import locate, rejection

TEXT = "面试时间：2026年12月22日 下午 3 点。\n* **Please** share  your\u00a0availability — by Friday.\nWe're excited."


class Locate(unittest.TestCase):
    def test_tolerates_format_only_differences(self):
        for q in ["2026年 12月22日", "Please share your availability - by Friday", "We’re excited."]:
            span = locate(q, TEXT)
            self.assertIsNotNone(span, q)
            self.assertIn(span, TEXT)

    def test_rejects_paraphrase(self):
        self.assertIsNone(locate("Please send your availability", TEXT))
        self.assertIsNone(locate("", TEXT))

    def test_rejection_codes(self):
        ok = {"label": "next_step", "round": None, "evidence": "We're excited.", "actions": []}
        self.assertIsNone(rejection(ok, TEXT))
        self.assertEqual(rejection(dict(ok, evidence="made up"), TEXT), "evidence:not_in_body")
        self.assertEqual(rejection(dict(ok, evidence="x" * 241), TEXT), "evidence:too_long")


if __name__ == "__main__":
    unittest.main()


class Salvage(unittest.TestCase):
    BODY = (
        "Thank you for applying. Unfortunately we have decided not to move forward with your application at this time."
    )

    def test_keeps_exact_majority(self):
        from app.model import salvage

        span = salvage("Sadly we have decided not to move forward with your application at this time.", self.BODY)
        self.assertIsNotNone(span)
        self.assertIn(span, self.BODY)

    def test_rejects_paraphrase(self):
        from app.model import salvage

        self.assertIsNone(salvage("We chose another candidate for this role, sorry.", self.BODY))
        self.assertIsNone(salvage("Thank you for applying. We will be in touch soon about next steps.", self.BODY))


class CalendarDates(unittest.TestCase):
    def test_chinese_google_calendar_line(self):
        from app.dates import dates

        got = dates(
            "2026年12月16日 (星期三) ⋅ 下午1点 – 下午2点\n太平洋时间 - 洛杉矶",
            "2026-12-10T10:00:00-05:00",
            "America/New_York",
        )
        self.assertEqual(got[0]["at"], "2026-12-16T16:00:00-05:00")
