"""Skill names and interview length, on made-up mail."""

import json
import unittest
from unittest.mock import Mock

import httpx

from app.dates import span_minutes
from app.decision import TECH, decide
from app.model import Qwen
from tests.test_flow import case as flow_case
from tests.test_requests import case


class Model:
    def __init__(self, label, evidence):
        self.label, self.evidence = label, evidence

    def extract(self, body):
        return {
            "label": self.label,
            "round": "coding",
            "evidence": self.evidence,
            "actions": [],
        }


class Details(unittest.TestCase):
    def test_everyday_words_are_not_skills(self):
        for text in (
            "You applied a few days ago.",
            "Future messages go to your inbox.",
            "Go to the portal to begin.",
            "Go ahead and pick a time.",
            "We want to see how you react to feedback.",
            "Tell us about cargo handling and javanese.",
        ):
            self.assertIsNone(TECH.search(text), text)

    def test_skills_are_still_found(self):
        for text, name in (
            ("The session uses Go.", "Go"),
            ("Experience with Go or Rust", "Go"),
            ("written in golang", "golang"),
            ("A React exercise", "React"),
            ("conducted in *Typescript*", "Typescript"),
            ("JavaScript and Java", "JavaScript"),
            ("C++ task", "C++"),
            ("a PostgreSQL round", "PostgreSQL"),
        ):
            self.assertEqual(TECH.search(text)[0], name)

    def test_clock_ranges(self):
        for raw, minutes in (
            ("4:00 PM - 5:00 PM (EST)", 60),
            ("2026年12月16日 (星期三) ⋅ 下午1点 – 下午2点", 60),
            ("2027-03-04 上午11点30分 – 下午1点", 90),
            ("11:15 am – 12:00 pm", 45),
            ("March 4, 2027 - 4:00 PM - 5:00 PM (EST)", 60),
            ("4:00 - 5:00 PM", None),  # the first half of the day is a guess
            ("5:00 PM - 4:00 PM", None),
            ("March 4, 2027 at 3:00 PM", None),
            ("2026-12-16", None),
        ):
            self.assertEqual(span_minutes(raw), minutes, raw)

    def test_chinese_calendar_slot_reports_its_length(self):
        said = "2026年12月16日 (星期三) ⋅ 下午1点 – 下午2点\n北美太平洋时间"
        c, _ = case("Coding interview confirmed\n" + said + "\nGoogle Meet")
        out, meta = decide(c, Model("interview_confirmed", "Coding interview confirmed"))
        self.assertEqual(out["label"], "interview_confirmed")
        self.assertTrue(out["interview_at"])
        self.assertEqual(meta["minutes"], 60)
        self.assertIn("60 分钟", out["summary"])

    def test_model_tasks_need_a_real_request(self):
        booked = "Your coding interview is confirmed for April 6, 2027 at 2 PM ET."
        ask = "Please send a few times that work for a second call."

        def tasks(body, quote):
            model = Mock()
            model.extract.return_value = {
                "label": "interview_confirmed",
                "round": "coding",
                "evidence": booked,
                "actions": [{"kind": "provide_availability", "quote": quote}],
            }
            return [x["kind"] for x in decide(flow_case(body), model)[0]["tasks"]]

        self.assertNotIn("provide_availability", tasks(booked, booked))
        self.assertIn("provide_availability", tasks(booked + " " + ask, ask))


class Extraction(unittest.TestCase):
    def test_empty_fields_may_be_left_out(self):
        body = "We received your application."
        answer = json.dumps({"label": "receipt", "evidence": body})
        calls = []

        def respond(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

        out = Qwen(httpx.MockTransport(respond)).extract(body)
        self.assertEqual(out, {"label": "receipt", "round": None, "evidence": body, "actions": []})
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
