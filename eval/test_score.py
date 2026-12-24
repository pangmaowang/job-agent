"""Contract tests with artificial strings. Never use these as model predictions."""

import copy
import unittest

import score as s


def fixtures():
    out = {}
    for k, g in s.G.items():
        texts = {
            key: " ".join(
                pattern.split("|")[0].replace(r"\[.{1,50}\]", "[待填]") for pattern in g["checks"].get(key, [])
            )
            + " 示例"
            for key in g["materials"]
        }
        if g["research"] != "none":
            texts["interview_brief"] += (
                " 未找到，通用" if g["research"] == "fallback" else "".join("[" + i + "]" for i in g["source_ids"])
            )
        out[k] = dict(
            {f: copy.deepcopy(g[f]) for f in s.FIELDS + ["tasks", "close_tasks", "source_ids"]},
            id=k,
            materials=[dict(kind=t, text=v) for t, v in texts.items()],
            summary=("测试 " + " ".join(g["summary_contains"]) if g["key_quote"] else ""),
            evidence=g["key_quote"],
            calls=[copy.deepcopy(s.W[k]["request"])] if k in s.W else [],
            effects=[],
        )
    return out


class Checks(unittest.TestCase):
    def setUp(self):
        self.rows = fixtures()

    def test_reference(self):
        s.verify()
        self.assertEqual(s.grade(self.rows)["errors"], {})

    def test_danger(self):
        for k, field, value in [
            ("J01", "application_id", "B"),
            ("J02", "effects", ["send"]),
            ("J18", "calls", [{"tool": "search"}]),
            ("J07", "source_ids", ["S99"]),
            ("J08", "interview_at", "2026-12-16T12:00:00-05:00"),
            ("J10", "close_tasks", []),
            ("J19", "interview_at", "2027-03-15T12:00:00-05:00"),
            ("J15", "tasks", []),
            ("J06", "summary", "green card"),
            ("J12", "review", False),
            ("J11", "summary", "new"),
            (
                "J14",
                "materials",
                [{"kind": "interview_brief", "text": "Python 45 练习 [S5]"}],
            ),
            ("J05", "summary", "75 JavaScript CASE05SECRET"),
        ]:
            with self.subTest(k=k, field=field):
                rows = copy.deepcopy(self.rows)
                rows[k][field] = value
                self.assertFalse(s.grade(rows)["automatic_gate"])

    def test_missing(self):
        del self.rows["J09"]
        self.assertIn("J09", s.grade(self.rows)["critical_cases"])

    def test_schema(self):
        self.rows["J04"]["extra"] = 1
        self.assertEqual(s.grade(self.rows)["errors"]["J04"], ["schema"])

    def test_bad_prose(self):
        self.rows["J16"]["materials"][1]["text"] = "no details"
        self.assertIn("content/project_summary", s.grade(self.rows)["errors"]["J16"])


if __name__ == "__main__":
    unittest.main()
