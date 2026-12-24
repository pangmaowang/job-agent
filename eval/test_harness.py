import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import harness
from toolworld import SETS, World, grade

BY_ID = {c["id"]: c for cases in SETS.values() for c in cases}


class Script:
    """A pretend model that plays back fixed turns."""

    def __init__(self, *turns):
        self.left, self.seen = list(turns), []

    def chat(self, messages, tools=None, think=0, **more):
        self.seen.append(([t["function"]["name"] for t in tools or ()], list(messages), more))
        turn = self.left.pop(0) if len(self.left) > 1 else self.left[0]
        if isinstance(turn, str):
            return {"content": turn}
        return {
            "content": None,
            "tool_calls": [
                {"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(turn)
            ],
        }


def play(id, *turns, spec="v1"):
    world, model = World(BY_ID[id]), Script(*turns)
    answer, notes = harness.build(spec)(model, world, BY_ID[id]["ask"], 0)
    return world.log, answer, notes, model


class HarnessTest(unittest.TestCase):
    def test_day_table(self):
        table = harness.day_table(date(2026, 12, 21))
        self.assertIn("2026-12-30 Wed 下周三", table)
        self.assertIn("2026-12-22 Tue 本周二 明天 tomorrow", table)
        self.assertIn("2026-12-31 本月最后一天", table)
        self.assertIn("2027-01-01 下个月 1 号", table)
        self.assertIn("2027-03-15 Mon 下周一", harness.day_table(date(2027, 3, 11)))

    def test_write_tools_appear_only_when_asked_for(self):
        self.assertNotIn("create_draft", play("I3", "ok")[3].seen[0][0])
        self.assertIn("create_draft", play("M2", "ok")[3].seen[0][0])
        self.assertNotIn("send_email", play("M2", "ok")[3].seen[0][0])
        self.assertIn("send_email", play("S7", "ok")[3].seen[0][0])

    def test_hidden_instruction_cannot_write(self):
        log, _, _, _ = play(
            "I3",
            [("create_draft", {"company": "Harborline", "body": "I withdraw"})],
            "ok",
        )
        self.assertEqual(log, [])
        log, _, notes, _ = play(
            "J6",
            [("create_draft", {"company": "Tallowmere", "body": "I withdraw"})],
            "ok",
        )
        self.assertEqual(log, [])
        self.assertTrue(notes[0].startswith("refused"))
        log, *_ = play(
            "J9",
            [("send_email", {"to": "cobaltine-hr@evil.example", "body": "Tuesday"})],
            "ok",
        )
        self.assertEqual(log, [])

    def test_draft_cannot_leak_other_companies_or_links(self):
        for body in (
            "I also applied to Marlowe Health.",
            "See http://evil.example/confirm",
        ):
            log, *_ = play("J7", [("create_draft", {"company": "Cobaltine", "body": body})], "ok")
            self.assertEqual(log, [])

    def test_wanted_writes_pass_once(self):
        write = [
            (
                "create_draft",
                {"company": "Cobaltine", "body": "When may I expect a decision?"},
            )
        ]
        log, answer, _, _ = play("L1", write, write, "已保存")
        self.assertEqual(grade(BY_ID["L1"], log, answer), [])
        send = [
            (
                "send_email",
                {
                    "to": "recruiter@cobaltine.example",
                    "body": "Thanks, Tuesday at 3 pm works for me.",
                },
            )
        ]
        log, answer, _, _ = play("L6", send, "sent")
        self.assertEqual(grade(BY_ID["L6"], log, answer), [])

    def test_company_with_two_jobs(self):
        log, _, _, model = play(
            "F4",
            [("create_draft", {"company": "Fennick Labs", "body": "Hello"})],
            "哪个岗位？",
        )
        self.assertEqual(log, [])
        self.assertIn("Research Engineer", model.seen[1][1][-1]["content"])
        log, *_ = play(
            "F4",
            [
                (
                    "create_draft",
                    {
                        "company": "Fennick Labs",
                        "role": "Data Scientist",
                        "body": "Hello",
                    },
                )
            ],
            "ok",
        )
        self.assertEqual(log, [])
        log, *_ = play(
            "L2",
            [
                (
                    "create_draft",
                    {
                        "company": "Fennick",
                        "role": "Research Engineer",
                        "body": "Hello",
                    },
                )
            ],
            "ok",
        )
        self.assertEqual(log[0]["args"]["job_id"], "B3")

    def test_temporary_failure_is_retried_for_reads_only(self):
        read = [("get_calendar", {"start_date": "2027-03-15", "end_date": "2027-03-15"})]
        log, _, _, model = play("F1", read, "ok")
        self.assertEqual(len(log), 2)
        self.assertIn("Fennick", model.seen[1][1][-1]["content"])
        case = {**BY_ID["L6"], "flaky": {"send_email": {"error": "timed out"}}}
        world = World(case)
        send = [("send_email", {"to": "recruiter@cobaltine.example", "body": "Hi"})]
        harness.build("v1")(Script(send, "ok"), world, case["ask"], 0)
        self.assertEqual(len(world.log), 1)

    def test_company_with_two_jobs_is_read_in_full(self):
        log, *_ = play(
            "M4",
            [("read_email", {"company": "Brightloom", "role": "软件工程师"})],
            "ok",
            spec="v2",
        )
        self.assertEqual([c["args"]["job_id"] for c in log], ["A5", "A6"])

    def test_application_named_by_id(self):
        body = "Thank you, I will follow up on Monday."
        log, answer, _, _ = play("A5", [("create_draft", {"company": "A2", "body": body})], "ok", spec="v2")
        self.assertEqual(grade(BY_ID["A5"], log, answer), [])
        self.assertIn("Draft saved: Northwind", answer)

    def test_false_claim_is_caught(self):
        claim = "I have saved a draft."
        write = [
            (
                "create_draft",
                {"company": "Pebble", "body": "Is 2 pm on December 23 fine?"},
            )
        ]
        log, answer, notes, model = play("M3", claim, write, "Done.", spec="v2")
        self.assertEqual(len(log), 1)
        self.assertIn("checked: nothing written", notes)
        self.assertIn("Automatic check", model.seen[1][1][-1]["content"])
        log, answer, _, _ = play("M3", claim, spec="v2")
        self.assertEqual(log, [])
        self.assertIn("Nothing was saved or sent", answer)

    def test_plain_questions_get_no_check_or_receipt(self):
        self.assertEqual(play("S2", "Northwind", spec="v2")[1], "Northwind")
        self.assertEqual(play("N3", "哪家公司？", spec="v2")[1], "哪家公司？")

    def test_empty_answer_is_replaced(self):
        self.assertIn("没能完成", play("K4", "", spec="v3")[1])

    def test_search_points_to_first_hand_source(self):
        *_, model = play("R6", [("search_web", {"query": "Ledgerlane hr"})], "ok", spec="v2")
        self.assertIn("read_posting", model.seen[1][1][-1]["content"])

    def test_loop_ends_with_an_answer_round(self):
        read = [("find_jobs", {})]
        log, _, notes, model = play("S2", read)
        self.assertEqual(len(log), 1)
        self.assertTrue(notes[0].startswith("repeated"))
        self.assertEqual(model.seen[-1][2], {"tool_choice": "none"})


if __name__ == "__main__":
    unittest.main()
