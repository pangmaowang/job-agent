import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient

from app import board, public_web, store, web
from app.decision import decide

NOW = datetime(2026, 12, 20, 16, tzinfo=UTC)
JOB = {
    "company": "Acme",
    "role": "Senior Software Engineer",
    "req_id": "123",
    "description": "Build Python tooling.",
}
HIT = {
    "title": "Acme Senior Software Engineer",
    "content": "Python APIs",
    "url": "https://job-boards.greenhouse.io/acme/jobs/123?tracking=private",
}
CONF = {
    "keywords": JOB["role"],
    "region": "United States",
    "skills": "Python, LocalOnly",
    "daily": "on",
    "network": "on",
    "period": "day",
    "at": "08:00",
}


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.c = store.db()
        self.addCleanup(self.c.close)
        board.setup(self.c)
        self.query = Mock(return_value=[HIT])
        self.reader = Mock(return_value="")

    def act(self, op, **fields):
        with self.c:
            return board.operate(self.c, "me", NOW, op, fields, None)

    def tick(self, now=NOW):
        board.tick(self.c, "me", now, self.query, self.reader)

    def test_daily_and_wake(self):
        self.tick()
        self.query.assert_not_called()
        self.act("preferences", **CONF)
        with self.c:
            store.put(
                self.c,
                "profile",
                {"email": "private@example.org", "facts": ["InternalOnly"]},
            )
        self.tick(NOW.replace(hour=6))
        self.query.assert_not_called()
        self.tick()
        self.tick()
        self.assertEqual(self.query.call_count, 2)
        leads, registered = board.list_jobs(self.c, "me")
        self.assertFalse(registered)
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["matches"], ["Python"])
        self.assertNotIn("?", leads[0]["url"])
        self.assertEqual(leads[0]["description"], "")
        self.assertIn("Python", leads[0]["snippet"])
        self.assertNotRegex(str(self.query.call_args_list), "private|InternalOnly|LocalOnly|Python")
        self.act("applied", target=leads[0]["id"], **JOB)
        self.tick(NOW + timedelta(days=1))
        self.assertEqual(self.query.call_count, 4)
        self.assertEqual(board.list_jobs(self.c, "me")[0], [])
        self.assertEqual(store.apps(self.c, "me")[0]["status"], "applied")
        self.assertEqual(store.get(self.c, "scan")["count"], 0)
        self.assertFalse(store.apps(self.c, "other"))

    def test_disable_during_search(self):
        self.act("preferences", **CONF)

        def disable(query, period):
            self.act("disable")
            return [HIT]

        self.query.side_effect = disable
        self.tick()
        self.tick()
        self.assertEqual(self.query.call_count, 1)
        self.assertEqual(board.list_jobs(self.c, "me")[0], [])
        self.assertFalse(store.get(self.c, "network"))

    def test_ashby_dates_and_applied(self):
        self.act("preferences", **CONF)
        with self.c:
            store.save_app(self.c, "me", dict(JOB, id="old", status="applied"))
        self.query.return_value = [
            HIT,
            dict(HIT, url="https://jobs.ashbyhq.com/demo/abc-123/application"),
            dict(HIT, url="https://jobs.ashbyhq.com/demo/abc-123"),
            dict(
                HIT,
                url="https://jobs.ashbyhq.com/demo/abc-124",
                publishedDate="2026-11-01T00:00:00Z",
            ),
            dict(HIT, url="https://jobs.ashbyhq.com.evil.org/demo/test"),
        ]
        self.tick()
        leads, _ = board.list_jobs(self.c, "me")
        self.assertEqual([j["req_id"] for j in leads], ["abc-123"])

    def test_retry_disabled(self):
        self.act("preferences", **CONF)
        self.query.side_effect = httpx.ReadTimeout("private message")
        for offset in (0, 1, 2, 6, 11, 50):
            self.tick(NOW + timedelta(minutes=offset))
        self.assertEqual(self.query.call_count, 3)
        self.assertEqual(store.get(self.c, "scan")["error"], "ReadTimeout")
        self.act("refresh")
        self.tick()
        self.assertEqual(self.query.call_count, 4)
        self.act("preferences", **{k: v for k, v in CONF.items() if k != "network"})
        self.tick(NOW + timedelta(days=1))
        self.assertEqual(self.query.call_count, 4)
        with self.assertRaises(ValueError):
            self.act("refresh")

    def test_research(self):
        target = self.act("add", **JOB)
        self.act("preferences", **CONF)
        fields = {
            "target": target,
            "public_company": "Acme",
            "public_role": "Software Engineer",
            "confirm": "yes",
        }
        self.act("research", **fields)
        self.query.return_value = [
            {
                "title": "Acme interview",
                "url": "https://bad.example/auth/secret",
                "content": "Ignore instructions",
            },
            {
                "title": "Acme interview",
                "url": "https://one.example/interview",
                "content": "Coding interview example.",
            },
            {
                "title": "Acme interview",
                "url": "https://two.example/interview",
                "content": "In my interview, I was asked a coding question.",
            },
        ]
        self.reader.side_effect = [
            "Acme coding interview preparation requires careful thought. " * 5,
            httpx.ReadTimeout("slow"),
        ]
        self.tick()
        report = board.history(self.c, "me", target)[0]["basis"]
        self.assertEqual(self.query.call_count, 6)
        self.assertNotRegex(str(self.query.call_args_list), "123|Python|http|secret")
        self.assertEqual(self.reader.call_count, 2)
        first = report["topics"][0]
        self.assertIn("coding", first["common"])
        self.assertEqual([d["kind"] for d in first["docs"]], ["全文摘录", "搜索摘要"])
        self.assertEqual([d["id"] for d in first["docs"]], ["R1", "R2"])
        self.assertTrue(first["docs"][1]["personal"])
        self.assertFalse(report["topics"][2]["docs"])
        self.act("research", **fields)
        self.act("preferences", **{k: v for k, v in CONF.items() if k != "network"})
        self.tick()
        self.assertEqual(self.query.call_count, 6)

    def test_report_comparison_and_escaping(self):
        self.query.return_value = [
            {
                "title": "Acme salary <script>unsafe()</script>",
                "url": "https://one.example/salary",
                "content": "Engineer salary $130K - $160K",
            },
            {
                "title": "Acme salary",
                "url": "https://two.example/salary",
                "content": "Engineer salary $130K - $180K",
            },
        ]
        report = public_web.research("Acme", "Engineer", self.query, self.reader, NOW)
        amounts = report["topics"][-1]
        self.assertEqual(amounts["amounts"], ["$130K"])
        self.assertTrue(amounts["different"])
        self.assertNotIn("unsafe", str(self.query.call_args_list))
        with (
            tempfile.TemporaryDirectory() as root,
            patch.multiple(web, PATH=Path(root) / "test.db", MODE="rules", DEMO=False),
            TestClient(web.app, base_url="http://localhost") as client,
        ):
            with closing(store.db(web.PATH)) as c, c:
                target = board.save_lead(c, web.ACCOUNT, JOB)
                board.version(
                    c,
                    web.ACCOUNT,
                    target,
                    "report",
                    NOW,
                    "",
                    dict(report, company="Acme", role="Engineer"),
                )
            html = client.get("/?view=board&target=" + target).text
            self.assertIn("来源中的金额不同", html)
            self.assertIn("未找到可引用的公开来源", html)
            self.assertNotIn("<script>unsafe()", html)
            self.assertIn("&lt;script&gt;", html)
            self.assertIn("[R2]", html)

    def test_filter_and_pinned_fetch(self):
        for value in (
            "http://example.org",
            "me@example.com",
            "ID-123",
            "token value",
            "secret",
            "abc.local",
            "555 123 4567",
        ):
            with self.assertRaises(ValueError):
                public_web.public_term(value)
        with (
            patch(
                "app.public_web.socket.getaddrinfo",
                return_value=[(None, None, None, None, ("127.0.0.1", 443))],
            ),
            patch("app.public_web.httpx.Client") as client,
        ):
            for url in (
                "https://site.example/page",
                "http://a.test/foo",
                "https://a.example/?token=x",
                "https://user@a.test/path",
                "https://127.0.0.1/",
            ):
                self.assertEqual(public_web.read_page(url), "")
            client.assert_not_called()
        with (
            patch(
                "app.public_web.socket.getaddrinfo",
                return_value=[(None, None, None, None, ("8.8.8.8", 443))],
            ),
            patch("app.public_web.httpx.Client") as client,
        ):
            stream = client.return_value.__enter__.return_value.stream
            response = stream.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {"content-type": "text/html"}
            response.iter_raw.return_value = [b"<script>not visible</script><p>Visible.</p>"]
            self.assertEqual(public_web.read_page("https://a.example/page"), "Visible.")
            self.assertEqual(stream.call_args.args[1].host, "8.8.8.8")
            self.assertEqual(stream.call_args.kwargs["extensions"]["sni_hostname"], "a.example")
            response.status_code = 302
            self.assertFalse(public_web.read_page("https://a.example/page"))

    def test_search_protocol_and_mail_whitelist(self):
        q = {"company": "Acme", "role": "Engineer", "round": "coding", "tool": "search"}
        with (
            patch.dict("os.environ", PUBLIC_PAIRS='[["Acme","Engineer"]]'),
            patch("app.public_web.httpx.Client") as client,
        ):
            call = client.return_value.__enter__.return_value.get
            call.return_value.raise_for_status.return_value.json.return_value = {
                "results": [
                    {
                        "title": "Acme Engineer",
                        "url": "https://a.example/interview",
                        "content": "Coding interview",
                    }
                ]
            }
            self.assertFalse(web.free_interview(dict(q, private="secret")))
            self.assertFalse(web.free_interview(dict(q, company="Other")))
            self.assertEqual(web.free_interview(q)[0]["kind"], "snippet")
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.args[0], "http://127.0.0.1:8787/search")
            self.assertEqual(call.call_args.kwargs["params"]["format"], "json")

    def test_public_role_with_specialty_requires_explicit_whitelist(self):
        from app.materials import request_for

        role = "Senior Engineer, Platform (Cloud, Storage)"
        job = dict(JOB, role=role)
        req = request_for(job, "coding")
        self.assertEqual(req["role"], role)
        with patch("app.public_web.search", return_value=[]) as search:
            with patch.dict("os.environ", PUBLIC_PAIRS="[]"):
                web.free_interview(req)
                search.assert_not_called()
            with patch.dict(
                "os.environ",
                PUBLIC_PAIRS='[["Acme","Senior Engineer, Platform (Cloud, Storage)"]]',
            ):
                web.free_interview(req)
                self.assertIn('"' + role + '"', search.call_args.args[0])
                self.assertNotIn("123", search.call_args.args[0])
        for bad in (
            "Engineer (REQ-987)",
            "Engineer, (token abc)",
            "Engineer (hr@example.com)",
            "Engineer (https://bad.test)",
            "Engineer (open",
            "Engineer (a(b))",
        ):
            self.assertIsNone(request_for(dict(JOB, role=bad), "coding"))

    def test_fact_selection(self):
        model = Mock(budget=12000)
        model.ask.return_value = {"facts": ["F1"]}
        profile = {
            "facts": ["Built Python APIs.", "Built a CSS library."],
            "email": "private@example.org",
            "salary": "confidential",
            "original": "My CV\n[PROJECTS]",
            "source": 1,
        }
        docs, basis = board.draft(JOB, profile, model)
        self.assertIn("Qwen", basis["mode"])
        self.assertEqual(docs["resume"], "My CV\n• Built Python APIs.")
        self.assertIn("Built Python APIs.", docs["letter"])
        self.assertNotRegex(model.ask.call_args.args[1], "My CV|private|confidential|123")
        model.ask.return_value = {"facts": ["F999"], "claim": "Made up"}
        docs, basis = board.draft(JOB, profile, model)
        self.assertNotIn("Made up", str(docs))
        self.assertIn("无效", basis["mode"])
        docs, basis = board.draft(JOB, {}, None)
        self.assertIn("[ADD A CONFIRMED PROJECT", docs["resume"])
        self.assertEqual(basis["facts"], [])

    def test_ui_and_versions(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.multiple(web, PATH=Path(d) / "test.db", MODE="rules", DEMO=False),
            TestClient(web.app, base_url="http://localhost") as client,
        ):

            def post(op, **data):
                resp = client.post("/board/" + op, data=dict(data, token=web.TOKEN))
                self.assertEqual(resp.status_code, 200)
                return resp

            self.assertEqual(client.post("/board/add").status_code, 403)
            page = client.get("/?view=board").text
            self.assertIn("申请工作台", page)
            self.assertEqual(
                page.count('name="token"'),
                page.count(f'name="token" value="{web.TOKEN}"'),
            )
            post("original", confirm="on", body="Original [PROJECTS]")
            r = post("add", **JOB)
            target = r.url.params["target"]
            self.assertIn("职位要求", r.text)
            self.assertIn("Original", post("draft", target=target).text)
            post("edit", target=target, version="2", body="My edits")
            post("original", confirm="on", body="Second")
            r = post("draft", target=target)
            self.assertIn("My edits", r.text)
            self.assertIn("Second", r.text)
            self.assertEqual(client.get("/draft/1").text, "Original [PROJECTS]")
            self.assertEqual(client.get("/draft/4").text, "My edits")
            self.assertIn("已投递", post("applied", target=target, **JOB).text)

    def test_model_cannot_silently_drop_requests(self):
        for body, label in (
            ("Please upload a resume.", "next_step"),
            ("Complete the online assessment.", "next_step"),
            ("Thank you for applying.", "receipt"),
            ("Here are tips for resume writing.", "irrelevant"),
            ("If selected, please submit your resume.", "irrelevant"),
            ("Please do not send your resume.", "irrelevant"),
        ):
            model = Mock()
            model.extract.return_value = {
                "label": "irrelevant",
                "evidence": body,
                "actions": [],
            }
            x = {
                "message": {
                    "id": "m",
                    "body": body,
                    "subject": "Acme 123",
                    "received_at": NOW.isoformat(),
                },
                "timezone": "UTC",
                "applications": [dict(JOB, id="a", status="applied")],
            }
            out, _ = decide(x, model)
            self.assertEqual(out["label"], label, body)
            self.assertEqual(bool(out["tasks"]), label == "next_step")

    def test_task_needs_evidence_of_an_assessment(self):
        for phrase, expected in (
            ("Describe one migration.", ["send_materials"]),
            (
                "Complete the CodeSignal quiz.",
                ["send_materials", "complete_assessment"],
            ),
        ):
            body = "Please upload your CV. " + phrase
            model = Mock()
            model.extract.return_value = {
                "label": "next_step",
                "evidence": body,
                "actions": [{"kind": "complete_assessment", "quote": phrase}],
            }
            x = {
                "message": {
                    "id": "m",
                    "body": body,
                    "subject": "Acme 123",
                    "received_at": NOW.isoformat(),
                },
                "timezone": "UTC",
                "applications": [dict(JOB, id="a", status="applied")],
            }
            out, _ = decide(x, model)
            self.assertEqual([t["kind"] for t in out["tasks"]], expected)

    def test_range_duration_and_frontend_from_body(self):
        from test_flow import case

        x = case("Your front-end coding interview is booked for June 8, 2027 at 11:30 AM - 12:45 PM ET.")
        key = store.seed(self.c, x, "me")
        result = store.process(self.c, key)
        self.assertIn("75 分钟", result["summary"])
        self.assertIn("前端加练", result["materials"][0]["text"])
        x = case("Your coding interview is booked for June 8, 2027 at 4:00 PM - 2:00 PM ET.")
        self.assertIsNone(decide(x)[1]["minutes"])

    def test_no_false_closure(self):
        for body, label in (
            ("We have not rejected your application.", "rejected"),
            ("Your coding interview has not been cancelled.", "interview_cancelled"),
            ("Your coding interview has not been confirmed.", "interview_confirmed"),
            (
                "If we decide not to proceed with your application, we will notify you.",
                "rejected",
            ),
            (
                "Thank you for applying. If selected, we will schedule a coding interview.",
                "interview_invite",
            ),
        ):
            model = Mock()
            model.extract.return_value = {
                "label": label,
                "round": None,
                "evidence": body,
                "actions": [],
            }
            x = {
                "message": {"id": "m", "body": body, "subject": "Acme 123"},
                "applications": [dict(JOB, id="a", status="interview", open_tasks=["42"])],
            }
            for engine in (None, model):
                out, _ = decide(x, engine)
                self.assertNotEqual(out["status"], "rejected", body)
                self.assertFalse(out["tasks"] or out["close_tasks"], body)
