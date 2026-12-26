"""Interview times from calendar files, from the raw mail to the saved application. Made-up data, no network."""

import base64
import json
import unittest
from contextlib import suppress
from email.message import EmailMessage

from app import store as s
from app.invite import events, moment, summarize
from app.services import decode

APP = {"id": "a", "company": "Acme", "role": "Data Engineer", "req_id": "ENG-7", "status": "applied",
       "interview_at": None, "open_tasks": []}  # fmt: skip
TEXT = "Your coding interview for ENG-7 at Acme is scheduled. Details are in the calendar invite."
AT, LATER = "2027-04-06T14:00:00-04:00", "2027-04-08T10:00:00-04:00"


def ics(start="DTSTART:20270406T180000Z", end="DTEND:20270406T190000Z", method="REQUEST", uid="one@x", title="Coding interview", extra=""):  # fmt: skip
    return "\r\n".join(
        x for x in (
            "BEGIN:VCALENDAR", "METHOD:" + method,
            "BEGIN:VTIMEZONE", "TZID:Eastern Standard Time", "BEGIN:STANDARD", "DTSTART:16010101T020000",
            "END:STANDARD", "END:VTIMEZONE",
            "BEGIN:VEVENT", "UID:" + uid, start, end, "SUMMARY:" + title, extra,
            "BEGIN:VALARM", "TRIGGER:-PT15M", "SUMMARY:Reminder", "END:VALARM", "END:VEVENT", "END:VCALENDAR", "",
        ) if x or x == ""
    )  # fmt: skip


MOVED = ics("DTSTART:20270408T140000Z", "DTEND:20270408T150000Z")
CANCEL = ics(method="CANCEL")


class Says:
    """A model that always answers the same label."""

    def __init__(self, label, actions=()):
        self.label, self.actions = label, list(actions)

    def extract(self, body, notes=()):
        return {"label": self.label, "round": "coding", "evidence": body[:60], "actions": self.actions}


class Files(unittest.TestCase):
    def read(self, *args, **kw):
        return summarize(events(ics(*args, **kw)))

    def test_time_zones(self):
        utc = "2027-04-06T18:00:00+00:00"
        for params, value in (
            ("", "20270406T180000Z"),
            (";TZID=America/New_York", "20270406T140000"),
            (';TZID="Eastern Standard Time"', "20270406T140000"),
            (";TZID=China Standard Time", "20270407T020000"),
        ):
            with self.subTest(params):
                self.assertEqual(moment(params, value).isoformat(), utc)

    def test_no_time_is_guessed(self):
        for params, value in (
            ("", "20270406T140000"),  # no zone
            (";TZID=My Zone", "20270406T140000"),
            (";TZID=../../etc/passwd", "20270406T140000"),
            (";TZID=America", "20270406T140000"),
            (";VALUE=DATE", "20270406"),
            (";TZID=America/New_York", "20271107T013000"),  # this hour happens twice
            (";TZID=America/New_York", "20270314T023000"),  # and this one never
            ("", "20271399T990000Z"),
            ("", "00010101T000000Z"),
        ):
            with self.subTest(params + value):
                self.assertIsNone(moment(params, value))

    def test_fields(self):
        folded = ics(extra="DESCRIPTION:DTSTART:2030\r\n 0101T000000Z")
        self.assertEqual(
            summarize(events(folded)),
            {"cancelled": False, "uid": "one@x", "start": "2027-04-06T18:00:00+00:00", "minutes": 60,
             "title": "Coding interview"},
        )  # fmt: skip
        self.assertTrue(self.read(method="CANCEL")["cancelled"])
        self.assertTrue(self.read(extra="STATUS:CANCELLED")["cancelled"])
        self.assertIsNone(self.read(method="REPLY"))
        self.assertIsNone(summarize(events("END:VEVENT\nnot a calendar")))

    def test_several_events(self):
        both = events(ics()) + events(ics("DTSTART:20270408T140000Z", uid="two@x"))
        self.assertIsNone(summarize(both)["start"])
        self.assertEqual(summarize(events(ics()) * 2)["start"], "2027-04-06T18:00:00+00:00")
        self.assertEqual(summarize(events(CANCEL) + events(ics(uid="two@x")))["uid"], "two@x")


class Mail(unittest.TestCase):
    def setUp(self):
        self.c = s.db()
        self.addCleanup(self.c.close)
        s.save_app(self.c, "me", dict(APP))
        self.n = 0

    def send(self, file, body=TEXT, model=None, attach=True, inline=True, subject="Acme"):
        self.n += 1
        e = EmailMessage()
        e["Subject"], e["From"] = subject, "hr@example.org"
        e.set_content(body)
        if inline:
            e.add_alternative(file, subtype="calendar")
        if attach:
            e.add_attachment(file.encode(), maintype="application", subtype="ics", filename="invite.ics")
        raw = {
            "raw": base64.urlsafe_b64encode(e.as_bytes()).decode(),
            "id": str(self.n),
            "threadId": str(self.n),
            "internalDate": str(1806595200000 + self.n * 60000),
        }
        i = s.enqueue(self.c, "me", decode(raw))
        with suppress(RuntimeError):  # the made-up model only reads mail, it writes no material
            s.process(self.c, i, model=model)
        out = json.loads(self.c.execute("select result from events where id=?", (i,)).fetchone()[0])
        return out, json.loads(self.c.execute("select data from applications").fetchone()[0])

    def test_time_only_in_the_file(self):
        for attach, inline in ((True, True), (True, False), (False, True)):  # Google, a bare file, Outlook
            for model in (None, Says("interview_invite"), Says("next_step"), Says("irrelevant")):
                with self.subTest(attach=attach, inline=inline, model=model and model.label):
                    self.setUp()
                    out, app = self.send(ics(), attach=attach, inline=inline, model=model)
                    self.assertEqual((out["label"], out["interview_at"]), ("interview_confirmed", AT))
                    self.assertEqual([t["kind"] for t in out["tasks"]], ["prepare_interview"])
                    self.assertEqual((app["status"], app["interview_at"], len(app["reminders"])), ("interview", AT, 2))
                    self.assertIn("60 分钟", out["summary"])

    def test_moved_then_cancelled(self):
        for model in (None, Says("irrelevant"), Says("interview_confirmed")):
            with self.subTest(model=model and model.label):
                self.setUp()
                self.send(ics())
                # Calendar updates name neither the company nor the job: the id finds it.
                out, app = self.send(MOVED, "This event has been updated.", model, subject="Updated invitation")
                self.assertEqual((out["label"], app["interview_at"]), ("interview_rescheduled", LATER))
                gone = CANCEL.replace("0406T18", "0408T14").replace("0406T19", "0408T15")
                out, app = self.send(gone, "This event has been changed.", model, subject="Event")
                self.assertEqual((out["label"], app["interview_at"]), ("interview_cancelled", None))
                self.assertEqual((app["status"], app["reminders"]), ("waiting", []))

    def test_same_event_again_changes_nothing(self):
        self.send(ics())
        out, app = self.send(ics(), "This event has been updated.")
        self.assertEqual((out["label"], app["interview_at"]), ("interview_confirmed", AT))

    def test_cancelling_the_old_slot_keeps_the_new_one(self):
        self.send(ics())
        self.send(ics("DTSTART:20270408T140000Z", "DTEND:20270408T150000Z", uid="two@x"))
        for body in (
            "Your interview for ENG-7 at Acme was cancelled.",
            "Your interview for ENG-7 at Acme was rescheduled.",
        ):
            out, app = self.send(CANCEL, body)
            self.assertTrue(out["review"])
            self.assertEqual((app["interview_at"], app["status"]), (LATER, "interview"))

    def test_new_time_in_the_text_beats_the_cancelled_slot(self):
        self.send(ics())
        out, app = self.send(
            CANCEL, "Your interview for ENG-7 at Acme was rescheduled to April 8, 2027 at 10:00 AM ET."
        )
        self.assertEqual((out["label"], app["interview_at"]), ("interview_rescheduled", LATER))

    def test_rejection_beats_the_file(self):
        self.send(ics())
        body = "We are not moving forward with your application for ENG-7 at Acme, so the interview is cancelled."
        for model in (None, Says("rejected")):
            out, app = self.send(CANCEL, body, model)
            self.assertEqual((out["label"], app["status"], app["interview_at"]), ("rejected", "rejected", None))

    def test_two_times_ask_the_user(self):
        out, _ = self.send(
            ics(), "Your coding interview for ENG-7 at Acme is confirmed for April 7, 2027 at 2:00 PM ET."
        )
        self.assertEqual((out["interview_at"], out["review"]), (AT, True))
        self.assertIn("不一致", out["summary"])

    def test_unknown_zone_asks_the_user(self):
        out, app = self.send(ics("DTSTART;TZID=My Zone:20270406T140000"))
        self.assertIsNone(app["interview_at"])
        self.assertTrue(out["review"])
        self.assertIn("review_attachment", [t["kind"] for t in out["tasks"]])

    def test_other_events_are_no_interview(self):
        body = "Please complete the online assessment for ENG-7 at Acme."
        out, app = self.send(ics(title="Benefits webinar"), body, Says("next_step"))
        self.assertEqual((out["label"], app["interview_at"], out["review"]), ("next_step", None, True))
        self.assertIn("review_attachment", [t["kind"] for t in out["tasks"]])

    def test_label_chosen_by_the_user_stays(self):
        i = s.enqueue(self.c, "me", {
            "id": "x", "thread_id": "x", "received_at": "2027-04-01T12:00:00-04:00", "subject": "Acme",
            "sender": "hr@example.org", "body": TEXT, "attachments": [], "calendar": summarize(events(ics())),
        })  # fmt: skip
        s.put(self.c, "override:" + str(i), "interview_invite")
        out = s.process(self.c, i)
        self.assertEqual(out["label"], "interview_invite")
        self.assertIn("review_attachment", [t["kind"] for t in out["tasks"]])  # its time is not dropped silently

    def test_forwarded_mail_stays_closed(self):
        inner = EmailMessage()
        inner.set_content("x")
        inner.add_attachment(ics().encode(), maintype="text", subtype="calendar", filename="a.ics")
        e = EmailMessage()
        e.set_content("See below")
        e.add_attachment(inner)
        raw = base64.urlsafe_b64encode(e.as_bytes()).decode()
        self.assertNotIn("calendar", decode({"raw": raw, "id": "1", "threadId": "1", "internalDate": "0"}))


if __name__ == "__main__":
    unittest.main()
