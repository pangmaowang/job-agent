"""An outage must not lose mail, and an interview must be announced once. Made-up data, no network."""

import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import httpx

from app import services, web
from app import store as s
from app.model import Offline, Qwen

NOW = datetime.fromisoformat("2027-04-05T12:00:00-04:00")
MAIL = {
    "id": "m",
    "thread_id": "t",
    "received_at": "2027-04-01T12:00:00-04:00",
    "subject": "Acme",
    "sender": "hr@example.org",
    "body": "We received your application.",
}


class Outage(unittest.TestCase):
    def setUp(self):
        self.c = s.db()
        self.addCleanup(self.c.close)
        self.now = 1_000_000.0
        clock = patch("time.time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def job(self):
        return dict(self.c.execute("select attempts,error from jobs").fetchone())

    def pass_time(self, seconds, step, act):
        for _ in range(0, seconds, step):
            act()
            self.now += step

    def test_an_absent_model_server_uses_up_no_attempts(self):
        with self.c:
            s.enqueue(self.c, "a", MAIL)
        model = Mock()
        model.up.return_value = False
        with patch.object(s, "process", side_effect=Offline("x")) as process:
            self.pass_time(86400, 60, lambda: s.work(self.c, None, model))
            self.assertEqual(process.call_count, 1)  # later rounds only knock
            self.assertEqual(self.job(), {"attempts": 0, "error": "Offline"})
        model.up.return_value = True
        with patch.object(s, "process") as process:
            self.assertTrue(s.work(self.c, None, model))
            process.assert_called_once()

    def test_other_failures_still_stop_after_three(self):
        with self.c:
            s.enqueue(self.c, "a", MAIL)
        with patch.object(s, "process", side_effect=ValueError) as process:
            self.pass_time(3600, 15, lambda: s.work(self.c, None, Mock()))
        self.assertEqual((process.call_count, self.job()["attempts"]), (3, 3))

    def test_client_tells_absent_from_broken(self):
        def reply(what):
            def answer(request):
                if isinstance(what, Exception):
                    raise what
                return httpx.Response(what, json={})

            return Qwen(transport=httpx.MockTransport(answer))

        for away in (httpx.ConnectError("x"), httpx.ConnectTimeout("x"), 502, 503):
            with self.subTest(away), self.assertRaises(Offline):
                reply(away).chat([], [])
            self.assertFalse(reply(away).up())
        for broken in (httpx.ReadTimeout("x"), 500):  # may be this very mail, so it counts
            with self.subTest(broken), self.assertRaises(httpx.HTTPError) as caught:
                reply(broken).chat([], [])
            self.assertNotIsInstance(caught.exception, Offline)

    def test_model_lost_while_writing_uses_up_no_attempts(self):
        """The workflow keeps such failures to itself, so this goes through the real one."""
        job = {"id": "x", "req_id": "ENG-7", "company": "Acme", "role": "Data Engineer", "status": "applied"}
        job["open_tasks"] = []
        body = "Please send your resume for ENG-7."
        with self.c:
            s.save_app(self.c, "a", job)
            s.enqueue(self.c, "a", dict(MAIL, subject="Acme ENG-7", body=body))
        model = Mock(budget=12288)
        model.extract.return_value = {
            "label": "next_step",
            "round": None,
            "evidence": body,
            "actions": [{"kind": "send_materials", "quote": body}],
        }
        model.ask.side_effect = Offline("x")
        with patch("app.workflow.ledger.link", return_value=(None, False, None)):
            s.work(self.c, lambda q: [], model)
        self.assertEqual(self.c.execute("select count(*) from events").fetchone()[0], 1)
        self.assertEqual(self.job(), {"attempts": 0, "error": "Offline"})

    def test_sync_comes_back_after_a_day_offline(self):
        with self.c:
            s.put(self.c, "gmail", True)
        env = {"GMAIL_TOKEN": "x", "GMAIL_LABEL": "x", "SYNC_MINUTES": "15"}
        away = patch.object(web, "Gmail", side_effect=httpx.ConnectError("x"))
        with patch.dict(os.environ, env), patch.object(web, "DEMO", False), away as gmail:
            self.pass_time(86400, 30, lambda: web.schedule(self.c))
            self.assertGreater(gmail.call_count, 90)
            gmail.side_effect = None
            with patch.object(web, "sync") as sync:
                self.pass_time(15 * 60, 30, lambda: web.schedule(self.c))
                sync.assert_called_once()

    def test_expired_sign_in_is_named(self):
        def answer(code, error):
            client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(code, json={"error": error})))
            path = Mock()
            path.return_value.expanduser.return_value = Mock(
                stat=lambda: Mock(st_mode=0o600),
                read_text=lambda: s.dump(
                    {"scopes": [services.SCOPE], "client_id": "x", "client_secret": "x", "refresh_token": "x"}
                ),
            )
            with patch.object(services, "Path", path), patch.object(services.httpx, "Client", return_value=client):
                services.Gmail("x")

        with self.assertRaises(services.SignInNeeded):
            answer(400, "invalid_grant")
        with self.assertRaises(httpx.HTTPStatusError):
            answer(401, "invalid_client")


class Reminders(unittest.TestCase):
    def setUp(self):
        self.c = s.db()
        self.addCleanup(self.c.close)
        self.show = Mock()

    def book(self, at):
        times = [(at - timedelta(hours=h)).isoformat() for h in (24, 2)]
        job = {
            "id": "x",
            "company": "Acme",
            "role": "Data Engineer",
            "interview_at": at.isoformat(),
            "reminders": times,
        }
        with self.c:
            s.save_app(self.c, web.ACCOUNT, job)

    def shown(self, **ahead):
        self.show.reset_mock()
        web.remind(self.c, NOW + timedelta(**ahead), self.show)
        return self.show.call_count

    def test_each_time_once(self):
        self.book(NOW + timedelta(hours=30))
        self.assertEqual([self.shown(hours=h) for h in (0, 6, 7, 28, 29, 30, 40)], [0, 1, 0, 1, 0, 0, 0])

    def test_after_a_sleep_only_the_latest(self):
        self.book(NOW + timedelta(hours=1))
        self.assertEqual([self.shown(), self.shown(minutes=5)], [1, 0])

    def test_new_time_is_announced_again_and_cancelled_is_not(self):
        self.book(NOW + timedelta(hours=1))
        self.shown()
        self.book(NOW + timedelta(hours=20))
        self.assertEqual(self.shown(), 1)
        with self.c:
            s.save_app(self.c, web.ACCOUNT, {"id": "x", "company": "Acme", "role": "", "interview_at": None})
        self.assertEqual(self.shown(hours=19), 0)

    def test_failed_notification_is_tried_again(self):
        self.book(NOW + timedelta(hours=1))
        with self.assertRaises(OSError):
            web.remind(self.c, NOW, Mock(side_effect=OSError))
        self.assertEqual(self.shown(), 1)

    def test_words_from_mail_stay_out_of_the_script(self):
        with patch.object(web.subprocess, "run") as run:
            web.notify("t", '" & (do shell script "id") & "')
        command = run.call_args.args[0]
        self.assertEqual(command[2:], [web.SHOW, "t", '" & (do shell script "id") & "'])


if __name__ == "__main__":
    unittest.main()
