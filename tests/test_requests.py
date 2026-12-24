import copy
import json
import unittest
from pathlib import Path

from app.decision import decide

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "eval/inputs.jsonl").read_text().splitlines()[0])


class Stub:
    def __init__(self, label):
        self.label = label

    def extract(self, body):
        return {"label": self.label, "round": None, "evidence": body.split(".")[0], "actions": []}


def case(body):
    c = copy.deepcopy(BASE)
    app = c["applications"][0]
    c["message"].update(
        body=body,
        subject=app["company"] + " " + app["role"],
        sender="recruiting@" + app["company"].lower().replace(" ", "") + ".com",
        attachments=[],
    )
    c["processed_ids"] = []
    c["history"] = []
    return c, app


class InfoRequest(unittest.TestCase):
    BODY = (
        "Hi, thanks for your interest in the {role} role. "
        "Please provide your background information using the form at https://example.com/f. "
        "Best, Recruiting"
    )

    def test_info_request_is_next_step_even_when_model_says_irrelevant(self):
        for label in ("irrelevant", "receipt", None):
            c, app = case(self.BODY.format(role=BASE["applications"][0]["role"]))
            out, _ = decide(c, Stub(label) if label else None)
            self.assertEqual(out["label"], "next_step", label)
            self.assertEqual(out["application_id"], app["id"])
            self.assertEqual([t["kind"] for t in out["tasks"]], ["answer_questions"])
            self.assertTrue(out["review"])
            self.assertIn("Please provide your background information", out["evidence"])

    def test_conditional_info_request_is_not_a_task(self):
        c, _ = case("If we need more details, please provide your contact information later. Thanks for applying.")
        out, _ = decide(c, Stub("receipt"))
        self.assertNotIn("answer_questions", [t["kind"] for t in out["tasks"]])

    def test_direct_request_on_known_application_is_never_silently_dropped(self):
        c, _ = case(
            "Hello. Please complete the onboarding steps for your {} application.".format(
                BASE["applications"][0]["role"]
            )
        )
        out, _ = decide(c, Stub("irrelevant"))
        self.assertNotEqual(out["label"], "irrelevant")
        self.assertTrue(out["review"])


if __name__ == "__main__":
    unittest.main()


class SenderDomainMatch(unittest.TestCase):
    def setUp(self):
        from app.decision import match_app

        self.match = match_app
        self.case = {
            "applications": [
                {"id": "A", "company": "Acme Labs", "role": "Platform Engineer", "req_id": None},
                {"id": "B", "company": "Globex", "role": "Data Engineer", "req_id": None},
            ],
            "history": [],
            "message": {"sender": "no-reply@acmelabs.com", "thread_id": "t", "subject": "", "body": ""},
        }

    def test_role_in_body_and_company_in_domain(self):
        a = self.match(self.case, "Your security code for the Platform Engineer application")
        self.assertEqual(a and a["id"], "A")

    def test_role_alone_is_not_enough(self):
        self.case["message"]["sender"] = "alerts@jobboard.com"
        self.assertIsNone(self.match(self.case, "New Platform Engineer jobs near you"))

    def test_empty_role_never_matches_by_domain(self):
        self.case["applications"][0]["role"] = ""
        self.assertIsNone(self.match(self.case, "Your security code"))


class RelativeDeadline(unittest.TestCase):
    def run_case(self, body, received="2026-12-17T05:07:39+00:00"):
        c, app = case(body)
        c["message"]["received_at"] = received
        c["now"] = received
        c["timezone"] = "America/New_York"
        app["status"] = "applied"
        return decide(c, None)[0]

    def test_deadline_in_next_sentence(self):
        out = self.run_case(
            "Hi, please complete the online coding assessment for the role. "
            "Complete it within 3 business days. We will share results within 8 business days."
        )
        self.assertEqual(out["tasks"], [{"kind": "complete_assessment", "due_at": "2026-12-22T23:59:00-05:00"}])
        self.assertIn("within 3 business days", out["evidence"])

    def test_our_promise_is_not_a_deadline(self):
        out = self.run_case(
            "Hi, please complete the online coding assessment for the role. "
            "We will get back to you within 5 business days."
        )
        self.assertEqual([t["due_at"] for t in out["tasks"]], [None])

    def test_holiday_window_needs_review(self):
        out = self.run_case(
            "Hi, please complete the online coding assessment for the role. Complete it within 3 business days.",
            received="2026-12-23T15:00:00+00:00",
        )
        self.assertTrue(out["review"])


class ReceiptNotInterview(unittest.TestCase):
    def check(self, body):
        c, _ = case(body)
        return decide(c, Stub("irrelevant"))[0]

    def test_process_description_is_receipt(self):
        out = self.check(
            "Thank you for applying. Our team is reviewing your application. "
            "If your experience matches, we will reach out to schedule an interview on Zoom."
        )
        self.assertEqual(out["label"], "receipt")
        self.assertFalse(out["review"])

    def test_real_invite_still_goes_to_review(self):
        for line in (
            "We would like to invite you to an interview next week.",
            "As a next step, we'd like to schedule an interview with you.",
        ):
            out = self.check("Thank you for applying. " + line)
            self.assertEqual(out["label"], "suspicious", line)
            self.assertTrue(out["review"])


class DecisiveEvidence(unittest.TestCase):
    def test_login_mail_never_quotes_the_code(self):
        c, _ = case(
            "Welcome back to the careers portal. Use this information to sign in. "
            "Your verification code is 482913 and it expires in 10 minutes."
        )
        out, _ = decide(c, None)
        self.assertEqual(out["label"], "irrelevant")
        self.assertIn("verification code", out["evidence"])
        self.assertNotIn("482913", out["evidence"])
        self.assertIn(out["evidence"], c["message"]["body"])

    def test_invite_quotes_the_availability_request(self):
        c, _ = case(
            "Hello, we enjoyed reviewing your background for the role. "
            "We would like to set up a technical interview. "
            "Please send your availability for next week."
        )

        class Off:
            def extract(self, body):
                return {
                    "label": "interview_invite",
                    "round": None,
                    "actions": [],
                    "evidence": "we enjoyed reviewing your background for the role",
                }

        out, _ = decide(c, Off())
        self.assertEqual(out["label"], "interview_invite")
        self.assertIn("availability", out["evidence"])
