"""Open questions: a remote model may draft, but only from chosen facts, and only confirmed text is filled.

Made-up people. The "remote" model is a small server in this file; nothing leaves the machine.
"""

import json
import os
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import board, draft, store, web
from app.model import LOCAL_MODEL

URL = "https://jobs.ashbyhq.com/acme/abc-123"
FACTS = [
    "Rebuilt webhook delivery on a Postgres queue. Failed deliveries fell from 2.1% to 0.05%.",
    "Volunteers once a month at a dog shelter.",
]
WHY = "I use webhooks every day and want to work on them full time."
GOOD = {"text": "I rebuilt webhook delivery and failures fell to 0.05%.", "from": ["F1"]}
MADE_UP = {"text": "My manager cried with joy.", "from": ["F1"]}


class Fake(BaseHTTPRequestHandler):
    """Speaks the common chat format. `replies` holds what to say next, `seen` what was asked."""

    replies, seen = [], []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append((self.path, self.headers.get("Authorization"), body))
        status, content, finish = Fake.replies.pop(0)
        out = {"error": {"message": "secret provider text"}} if status != 200 else {
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }  # fmt: skip
        data = json.dumps(out).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def say(obj, status=200, finish="stop"):
    return status, obj if isinstance(obj, str) else json.dumps(obj), finish


def wrote(*sentences):
    return say({"sentences": list(sentences)})


def checked(*unsupported):
    return say({"checks": [{"n": n, "unsupported": s} for n, s in enumerate(unsupported, 1)]})


class DraftTests(unittest.TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Fake.replies, Fake.seen = [], []
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "t.sqlite"
        self.env = {
            "WRITER_URL": f"http://127.0.0.1:{server.server_port}/v1",
            "WRITER_MODEL": "m",
            "WRITER_KEY": "k-123",
        }
        for p in (
            patch.multiple(web, PATH=self.path, DEMO=False, MODE="rules", ACCOUNT="me"),
            patch.dict("os.environ", self.env),
        ):
            p.start()
            self.addCleanup(p.stop)
        with closing(store.db(self.path)) as c, c:
            board.setup(c)
            store.put(c, "profile", {"facts": FACTS, "fullName": "Ada Lovelace", "firstName": "Ada", "lastName": "Lovelace",
                                     "email": "ada@example.org", "phone": "2125550101", "salary": "200000"})  # fmt: skip
            store.put(c, "answers", {"sponsorship": "yes", "legalFull": "Augusta Ada King"})
            store.put(c, "pair", "pair-key")
            self.lead = board.save_lead(c, "me", {
                "company": "Acme", "role": "Engineer", "req_id": "abc-123", "url": URL, "found": "2026-12-23T10:00:00+00:00",
                "description": "Python services\n限制：No visa sponsorship.\nSalary range 1-2\nAsk jo@acme.example"})  # fmt: skip
        self.client = TestClient(web.app, base_url="http://127.0.0.1")

    def post(self, op, **data):
        return self.client.post(
            f"/board/{op}", data={"token": web.TOKEN, "target": self.lead, **data}, follow_redirects=False
        )

    def send(self, *items, ai=(), url=URL, key="pair-key"):
        return self.client.post(
            "/extension/questions",
            json={"url": url, "items": list(items), "ai": list(ai)},
            headers={"X-Job-Agent-Key": key},
        )

    def rows(self, target=None):
        with closing(store.db(self.path)) as c:
            return draft.listing(c, "me", target or self.lead)

    def own(self, url=URL):
        return self.client.get("/extension/pack", params={"url": url}, headers={"X-Job-Agent-Key": "pair-key"}).json()[
            "own"
        ]

    def ask(self, q="Why Acme?", **data):
        if not self.rows():
            self.send({"q": q})
        return self.post("open-draft", id=self.rows()[0]["id"], **{"note": WHY, "fact": FACTS[0], **data})

    def tagged(self, kind, q="Why Acme?"):
        self.send({"q": q})
        with closing(store.db(self.path)) as c, c:
            c.execute("update open_questions set kind=?", (kind,))
        return self.client.get(f"/?view=board&target={self.lead}").text

    def two_writers(self):
        """The fake server stands in for the local model; the large one is an address nobody answers."""
        env = {
            "OMLX_URL": self.env["WRITER_URL"], "OMLX_MODEL": "small", "OMLX_KEY": "",
            "WRITER_URL": "https://large.example/v1", "WRITER_MODEL": "big",
        }  # fmt: skip
        p = patch.dict("os.environ", env)
        p.start()
        self.addCleanup(p.stop)

    def test_kind_decides_the_first_button(self):
        self.two_writers()
        page = self.tagged("story")
        self.assertIn("建议用大模型", page)
        self.assertLess(page.index("用 big 起草</button>"), page.index("用 small 起草</button>"))
        page = self.tagged("fact")
        self.assertLess(page.index("用 small 起草</button>"), page.index("用 big 起草</button>"))
        page = self.tagged("personal")
        self.assertIn("只有你能回答", page)
        self.assertNotIn('class="primary write"', page)

    def test_local_writer_needs_no_extra_setting(self):
        self.two_writers()
        for name in (None, ""):
            with patch.dict("os.environ", {} if name is None else {"OMLX_MODEL": name}):
                if name is None:
                    os.environ.pop("OMLX_MODEL")
                self.assertEqual(draft.writers()["local"]["model"], LOCAL_MODEL)

    def test_only_a_named_writer_is_used(self):
        self.two_writers()
        with patch("app.draft.connect", side_effect=AssertionError("nothing may be sent")):
            self.assertIn("open=off", self.ask().headers["location"])
            self.assertIn("open=off", self.ask(by="other").headers["location"])
        Fake.replies = [wrote(GOOD), checked("")]
        self.assertIn("#open-", self.ask(by="local").headers["location"])
        self.assertEqual({x[2]["model"] for x in Fake.seen}, {"small"})
        self.assertEqual({x[1] for x in Fake.seen}, {"Bearer none"})  # the large model's key stays out
        self.assertEqual(self.rows()[0]["model"], "small")
        used = []

        def stop(url, key, by):
            used.append((url, key, by))
            raise draft.Failed("down")

        with patch("app.draft.connect", side_effect=stop):
            self.ask(by="large")
        self.assertEqual(used, [("https://large.example/v1", "k-123", "large")])

    def test_local_model_that_never_stops_gets_one_more_try(self):
        Fake.replies = [say("{", finish="length"), wrote(GOOD), checked("")]
        self.assertIn("#open-", self.ask().headers["location"])
        self.assertEqual({x[2]["max_tokens"] for x in Fake.seen}, {draft.SHORT})
        self.assertEqual(self.rows()[0]["body"], GOOD["text"])
        Fake.replies = [say("{", finish="length")] * 2
        self.assertIn("open=length", self.ask().headers["location"])

    def test_local_writer_must_be_on_this_machine(self):
        self.two_writers()
        with patch.dict("os.environ", {"OMLX_URL": "https://elsewhere.example/v1"}):
            self.assertIn("open=address", self.ask(by="local").headers["location"])

    def test_private_question_stays_even_when_the_kind_says_otherwise(self):
        self.two_writers()
        for q in ("Will you need visa sponsorship?", "What is the first line of your address?"):
            self.send({"q": q})
        with closing(store.db(self.path)) as c, c:
            c.execute("update open_questions set kind='story'")
        with patch("app.draft.connect", side_effect=AssertionError("nothing may be sent")):
            for row in self.rows():
                out = self.post("open-draft", id=row["id"], note=WHY, fact=FACTS[0], by="large")
                self.assertIn("open=personal", out.headers["location"])

    def test_weak_local_draft_points_to_the_large_model(self):
        self.two_writers()
        Fake.replies = [wrote(GOOD, MADE_UP), checked("", "cried with joy")]
        self.ask(by="local")
        self.assertTrue(self.rows()[0]["weak"])
        page = self.client.get(f"/?view=board&target={self.lead}").text
        self.assertIn("建议换大模型重写", page)
        self.assertLess(page.index("用 big 重新起草"), page.index("用 small 重新起草"))

    def test_old_table_gets_the_new_column(self):
        with closing(store.db(self.path)) as c, c:
            c.execute("ALTER TABLE open_questions DROP COLUMN kind")
            draft.setup(c)
            draft.setup(c)
            draft.add(c, "me", self.lead, [{"q": "Why Acme?"}])
        self.assertEqual(self.rows()[0]["kind"], "")

    def test_draft_edit_confirm_fill(self):
        self.assertEqual(self.send({"q": "Why Acme? *", "max": 500}).json(), {"saved": 1, "forbids": ""})
        Fake.replies = [wrote(GOOD, MADE_UP), checked("", "cried with joy")]
        self.assertIn("#open-", self.ask().headers["location"])
        [row] = self.rows()
        self.assertEqual(row["body"], GOOD["text"] + " " + MADE_UP["text"])
        self.assertEqual([bool(s["why"]) for s in row["sentences"]], [False, True])
        self.assertEqual(row["usage"], [200, 40])
        page = self.client.get(f"/?view=board&target={self.lead}").text
        self.assertIn("cried with joy", page)
        self.assertEqual(self.own(), [])  # a draft is never filled
        # The red sentence is still there: not confirmed, and the text is not lost.
        self.assertIn(
            "open=red",
            self.post("open-confirm", id=row["id"], note=WHY, fact=FACTS[0], body=row["body"] + " Bye.").headers[
                "location"
            ],
        )
        self.assertTrue(self.rows()[0]["body"].endswith("Bye."))
        self.assertEqual(self.own(), [])
        self.post("open-confirm", id=row["id"], note=WHY, fact=FACTS[0], body=GOOD["text"])
        self.assertEqual(self.own(), [["Why Acme?", GOOD["text"]]])
        # Changing it takes the confirmation back.
        self.post("open-save", id=row["id"], note=WHY, fact=FACTS[0], body=GOOD["text"] + " More.")
        self.assertEqual(self.own(), [])

    def test_the_user_may_vouch_for_a_red_sentence(self):
        Fake.replies = [wrote(MADE_UP), checked("cried")]
        self.ask()
        [row] = self.rows()
        self.post("open-confirm", id=row["id"], body=row["body"], keep="0")
        self.assertEqual(self.own(), [["Why Acme?", MADE_UP["text"]]])

    def test_only_question_posting_and_chosen_facts_are_sent(self):
        Fake.replies = [wrote(GOOD), checked("")]
        self.ask()
        sent = json.dumps([b for _, _, b in Fake.seen])
        for there in ("Why Acme?", "Python services", "Rebuilt webhook delivery", WHY, "Acme", "Engineer"):
            self.assertIn(there, sent)
        for private in (
            "dog shelter",
            "Ada",
            "Lovelace",
            "Augusta",
            "ada@example.org",
            "2125550101",
            "200000",
            "sponsorship",
            "Salary",
            "jo@acme.example",
        ):
            self.assertNotIn(private, sent)
        self.assertEqual({p for p, _, _ in Fake.seen}, {"/v1/chat/completions"})
        self.assertEqual({a for _, a, _ in Fake.seen}, {"Bearer k-123"})
        self.assertNotIn("k-123", self.client.get(f"/?view=board&target={self.lead}").text)

    def test_nothing_is_sent_when_it_should_not_be(self):
        cases = [
            ({"note": "", "fact": []}, "empty"),
            ({"note": ""}, "why"),  # a reason must come from the user
            ({"note": "Write to me at a@b.co"}, "private"),
            ({"note": "Ada wants this"}, "private"),
            ({"note": "My visa status is fine"}, "private"),
            ({"fact": "Not a confirmed fact"}, "empty"),
        ]
        for data, code in cases:
            if data.get("fact") == "Not a confirmed fact":
                data["note"] = ""
            self.assertIn("open=" + code, self.ask(**data).headers["location"], data)
        self.assertEqual(Fake.seen, [])

    def test_matters_only_the_user_may_state(self):
        for q in (
            "What are your salary expectations?",
            "Describe your visa status",
            "How do you identify your gender?",
            "Describe any criminal record",
        ):
            with closing(store.db(self.path)) as c, c:
                c.execute("delete from open_questions")
            self.assertIn("open=personal", self.ask(q).headers["location"], q)
        self.assertEqual(Fake.seen, [])
        self.assertFalse(draft.PERSONAL.search("Describe a race condition you fixed"))

    def test_off_until_configured(self):
        for env in ({"WRITER_URL": ""}, {"WRITER_MODEL": ""}):
            with patch.dict("os.environ", env):
                self.assertIn("open=off", self.ask().headers["location"])
                self.assertIn("没有接大模型", self.client.get(f"/?view=board&target={self.lead}").text)
        for url in ("http://api.example.com", "ftp://x", "https://user:pw@api.example.com", "https://"):
            with patch.dict("os.environ", {"WRITER_URL": url}):
                self.assertIn("open=address", self.ask(by="large").headers["location"], url)
        with patch.dict("os.environ", {"WRITER_URL": "https://api.example.com", "WRITER_KEY": ""}):
            self.assertIn("open=key", self.ask(by="large").headers["location"])
        for wrong in ("{", "[1]"):
            with patch.dict("os.environ", {"WRITER_EXTRA": wrong}):
                self.assertIn("open=extra", self.ask().headers["location"])
        self.assertEqual(Fake.seen, [])

    def test_provider_settings_and_motives(self):
        Fake.replies = [wrote(GOOD), checked("")]
        with patch.dict("os.environ", {"WRITER_EXTRA": '{"thinking": {"type": "disabled"}}'}):
            self.ask()
        self.assertEqual([b["thinking"] for _, _, b in Fake.seen], [{"type": "disabled"}] * 2)
        for q in (
            "Why Acme?",
            "What interests you about us?",
            "Tell us why you want to join",
            "What made you decide to apply?",
        ):
            self.assertTrue(draft.MOTIVE.search(q), q)
        self.assertFalse(draft.MOTIVE.search("What did you hand off to AI tools, what not, and why?"))

    def test_the_page_says_where_text_goes(self):
        def see():
            return self.client.get(f"/?view=board&target={self.lead}").text

        self.assertIn("内容不会发到外面", see())
        self.assertNotIn("除了你点", see())
        with patch.dict("os.environ", {"WRITER_URL": "https://api.example.com"}):
            self.assertIn("职位描述、你勾选的经历和写下的原因发给 api.example.com，", see())
            self.assertIn("除了你点「用 m 起草」时发给 api.example.com 的内容", see())

    def test_a_company_that_forbids_ai(self):
        self.send(
            {"q": "Why Acme?"}, ai=["We build AI.", "Please do not use AI assistants during the application process."]
        )
        self.assertIn("open=ai", self.ask().headers["location"])
        page = self.client.get(f"/?view=board&target={self.lead}").text
        self.assertIn("do not use AI assistants", page)
        self.assertEqual(Fake.seen, [])
        # Writing it by hand still works.
        self.post("open-confirm", id=self.rows()[0]["id"], body="My own words.")
        self.assertEqual(self.own(), [["Why Acme?", "My own words."]])

    def test_ai_notices(self):
        for s in ("Please answer without using AI.", "Do not use ChatGPT or other tools for your answers.", "AI-generated responses will be disqualified.",
                  "We ask that you refrain from using generative AI when completing this application.", "Tell us why, in your own words (no AI please).",
                  "Submitting writing from other humans or AI models as your own will result in permanent disqualification from employment.",
                  "We would love to hear this in your own words, without using AI."):  # fmt: skip
            self.assertTrue(draft.NO_AI.search(s), s)
        for s in ("How do you use AI in your work?", "We build AI agents for support teams.", "We do not use AI to make hiring decisions.",
                  "Describe an AI feature that did not work.", "Tell us about a tool you built without AI experience.",
                  "Which AI coding tools do you use?", "Your submission will not be penalized for using AI as long as it is done honestly.",
                  "We ask that you join live interviews without using AI tools so we can get to know you.",
                  "If you would prefer to opt out, we will review your application without AI assistance."):  # fmt: skip
            self.assertFalse(draft.NO_AI.search(s), s)

    def test_numbers_and_sources_are_checked_without_the_model(self):
        for bad in ({"text": "Failures fell to 0.01%.", "from": ["F1"]}, {"text": "I like this.", "from": []}, {"text": "I like this.", "from": ["F9"]},
                    {"text": "I have never used AI.", "from": ["F1"]}, {"text": "See https://x.example.", "from": ["F1"]}):  # fmt: skip
            Fake.replies = [wrote(bad), checked("")]
            self.ask()
            self.assertTrue(self.rows()[0]["sentences"][0]["why"], bad)

    def test_denials_stand_when_the_user_said_so(self):
        said = {"F1": "Uses an assistant for tests. Has not built agents that merge code."}
        self.assertEqual(
            draft.doubt({"text": "I have not built agents that merge code.", "from": ["F1"]}, said, ""), ""
        )
        self.assertEqual(draft.doubt({"text": "I do code review.", "from": ["F1"]}, {"F1": "Reviews code."}, ""), "")

    def test_a_missing_i_is_not_a_missing_fact(self):
        notes = {"F1": "Slow dashboard. Replayed a copy of traffic and found it. The team led the migration."}

        def see(text, claim):
            return draft.doubt({"text": text, "from": ["F1"]}, notes, claim)

        self.assertEqual(see("I replayed a copy of traffic.", "I replayed a copy of traffic"), "")
        self.assertTrue(see("I led the migration.", "I led the migration"))
        self.assertTrue(see("I replayed a copy of traffic alone.", "I replayed a copy of traffic alone"))
        self.assertTrue(see("I replayed it.", "I replayed"))

    def test_no_check_means_red(self):
        for replies in ([say("not json"), say("   ")], [checked(), checked()], [say("x", 500), say("x", 500)]):
            Fake.replies = [wrote(GOOD), *replies]
            self.ask()
            self.assertTrue(self.rows()[0]["sentences"][0]["why"], replies)
            Fake.replies = []

    def test_provider_trouble(self):
        for status, code in ((401, "key"), (402, "money"), (404, "model"), (400, "refused")):
            Fake.replies = [say("x", status)]
            got = self.ask()
            self.assertIn("open=" + code, got.headers["location"], status)
            page = self.client.get(got.headers["location"]).text
            self.assertNotIn("secret provider text", page)
        Fake.replies = [say("", 200, "length")] * 2
        self.assertIn("open=length", self.ask().headers["location"])
        Fake.replies = [say("   "), wrote(GOOD), checked("")]  # an empty answer is asked for once more
        self.ask()
        self.assertEqual(self.rows()[0]["body"], GOOD["text"])

    def test_a_new_draft_keeps_the_old_text(self):
        Fake.replies = [wrote(GOOD), checked(""), wrote(MADE_UP), checked("")]
        self.ask()
        self.ask(body="My careful edit.")
        [row] = self.rows()
        self.assertEqual((row["body"], row["before"]), (MADE_UP["text"], "My careful edit."))

    def test_too_long_is_not_confirmed(self):
        self.send({"q": "Why Acme?", "max": 10})
        self.assertIn(
            "open=long", self.post("open-confirm", id=self.rows()[0]["id"], body="x" * 11).headers["location"]
        )
        self.assertIn("open=blank", self.post("open-confirm", id=self.rows()[0]["id"], body=" ").headers["location"])
        self.assertEqual(self.own(), [])

    def test_answers_stay_with_their_job(self):
        self.send({"q": "Why us?"})
        self.post("open-confirm", id=self.rows()[0]["id"], body="Because Acme.")
        other = "https://jobs.ashbyhq.com/other/xyz-9"
        with closing(store.db(self.path)) as c, c:
            lead = board.save_lead(
                c,
                "me",
                {
                    "company": "Other",
                    "role": "Engineer",
                    "req_id": "xyz-9",
                    "url": other,
                    "description": "",
                    "found": "2026-12-23T10:00:00+00:00",
                },
            )
        self.assertEqual(self.own(other), [])
        # Another job's question cannot be changed through this job.
        self.assertEqual(
            self.client.post(
                "/board/open-delete", data={"token": web.TOKEN, "target": lead, "id": self.rows()[0]["id"]}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.post("applied", company="Acme", role="Engineer", req_id="abc-123", description="x").status_code, 303
        )
        self.assertEqual(self.own(), [["Why us?", "Because Acme."]])
        self.post("open-delete", id=self.rows()[0]["id"])
        self.assertEqual(self.rows(), [])

    def test_questions_from_the_extension(self):
        self.assertEqual(self.send({"q": "Why?"}, key="wrong").status_code, 403)
        self.assertEqual(
            self.send({"q": "Why?"}, url="https://jobs.ashbyhq.com/nobody/1").status_code, 400
        )  # not on the workbench
        for bad in ({"q": ""}, {"q": "x" * 1001}, {"q": 5}, "text", {"q": "a\nb"}, {"q": "a", "max": "9"}):
            self.assertEqual(self.send({"q": "Fine?"}, bad).status_code, 400, bad)
        self.assertEqual(self.rows(), [])
        self.assertEqual(
            self.send({"q": "Why Acme?"}, {"q": "why  acme? *"}, {"q": "Tell us more"}).json(),
            {"saved": 2, "forbids": ""},
        )
        self.assertEqual(
            self.send({"q": "Why Acme?"}).json(), {"saved": 0, "forbids": ""}
        )  # already there, and not overwritten
        self.assertEqual(self.send(*({"q": f"Q{n}?"} for n in range(31))).status_code, 400)
        self.post("open-add", q="Typed by hand?")
        self.assertEqual([r["q"] for r in self.rows()], ["Why Acme?", "Tell us more", "Typed by hand?"])

    def test_needs_the_page_token(self):
        self.send({"q": "Why?"})
        self.assertEqual(
            self.client.post("/board/open-draft", data={"target": self.lead, "id": self.rows()[0]["id"]}).status_code,
            403,
        )
        self.assertEqual(Fake.seen, [])


if __name__ == "__main__":
    unittest.main()
