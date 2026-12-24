"""Application forms: only prepared answers go in, and nothing is ever submitted. Made-up people and pages."""

import base64
import json
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import apply, board, store, web

ROOT = Path(__file__).parents[1]
FILL = (ROOT / "extension/fill.js").read_text()
PDF = b"%PDF-1.4 made up"
CONTACT = {"firstName": "Ada", "lastName": "Lovelace", "fullName": "Ada Lovelace", "email": "ada@example.org",
           "phone": "2125550101", "linkedin": "https://www.linkedin.com/in/example"}  # fmt: skip
ANSWERS = {"authorized": "yes", "sponsorship": "no", "onsite": "yes", "country": "United States",
           "state": "New York", "source": "LinkedIn"}  # fmt: skip
PACK = {"contact": CONTACT, "answers": ANSWERS, "more": [["What snack fuels your best ideas?", "Apples"]],
        "resume": {"name": "ada.pdf", "data": base64.b64encode(PDF).decode()}, "letter": "Dear team"}  # fmt: skip


def react(id, label, options):
    """Like Greenhouse: the menu exists only after a mouse press on the control."""
    items = "".join(f"<div role=option>{o}</div>" for o in options).replace("'", "&#39;")
    return f"""<div class=select__container><label id="{id}-label" for="{id}">{label}<span>*</span></label><div class="select-shell">
    <div class="select__control" data-items='{items}'><div class="select__value"></div>
    <input class="select__input" style="width:2px;border:0;padding:0" id="{id}" role="combobox" aria-labelledby="{id}-label" aria-required="true"></div>
    <div class=menu></div></div></div>"""


GREENHOUSE = f"""<form><label for=first_name>First Name<span>*</span></label><input id=first_name required>
<label for=last_name>Last Name*</label><input id=last_name value=Kept>
<label for=email>Email*</label><input id=email>
<label for=phone>Phone*</label><input id=phone type=tel oninput="this.value=this.value.replace(/^(\\d{{3}})(\\d{{3}})(\\d{{4}})$/,'$1-$2-$3')">
<input aria-label=Email name=salary><input aria-label=Email hidden id=trap>
<label for=li>LinkedIn Profile</label><input id=li>
<div class=file-upload><div>Resume/CV</div><button type=button>Attach</button><input type=file id=resume class=hid></div>
<div class=file-upload><div>Cover Letter</div><input type=file id=cover_letter class=hid></div>
{react("country", "Country", ["Canada +1", "United States +1", "United States Minor Outlying Islands +1"])}
{react("q1", "Will you now (or in the future) require visa sponsorship in order to work in the US?", ["Yes", "No"])}
{react("q2", "Are you legally work authorized to work in the US?", ["Yes, I am", "No, I am not"])}
{react("q3", "Are you a US Citizen or Lawful Permanent Resident?", ["Yes", "No"])}
{react("q4", "What is your race or ethnicity?", ["Yes", "No"])}
{react("q5", "Have you ever worked for Acme?", ["Yes", "No"])}
{react("q6", "Are you authorized to work in the US without sponsorship?", ["Yes", "No"])}
{react("q7", "Are you authorized to work in Canada?", ["Yes", "No"])}
<label for=how>How did you hear about this job?</label><input id=how>
<label for=why>Why Acme?*</label><textarea id=why></textarea>
<label for=ok>I consent to data processing*</label><input type=checkbox id=ok>
<button type=submit id=go>Submit application</button></form>"""


def pair(path, title, kind="button"):
    return f"""<div data-field-path={path}><label class="_required_x ashby-application-form-question-title">{title}</label>
    <div role=group><button type={kind} data-option=yes aria-pressed=false>Yes</button><button type={kind} data-option=no aria-pressed=false>No</button></div></div>"""


def radios(name, title, *options):
    rows = "".join(
        f"<input type=radio name={name} id={name}{n}><label for={name}{n}>{o}</label>" for n, o in enumerate(options)
    )
    return f"<fieldset data-field-path={name}><label class=ashby-application-form-question-title>{title}</label>{rows}</fieldset>"


ASHBY = f"""<div><input type=file class=hid><button type=submit>Upload file</button>
<div data-field-path=n><label class=ashby-application-form-question-title for=_systemfield_name>Name</label><input id=_systemfield_name name=_systemfield_name></div>
{pair("a", "Are you legally authorized to work in the USA?")}
{pair("b", "Do you now or will you in the future require sponsorship for work authorization to work in the USA?")}
{pair("c", "Are you open to commuting to our NYC office?", "submit")}
{radios("d", "Are you currently eligible to work in the United States of America?", "Yes", "No")}
{radios("e", "Gender", "Yes", "No")}
{radios("f", "How many years of experience do you have?", "Less than 5", "7+")}
<fieldset data-field-path=s><label class=ashby-application-form-question-title>Current State of Residency</label><div><input role=combobox class=auto></div></fieldset>
<div data-field-path=k><label class=ashby-application-form-question-title for=k>What snack fuels your best ideas?</label><input id=k></div>
<div data-field-path=r><label for=_systemfield_resume>Resume</label><input type=file id=_systemfield_resume class=hid></div>
<button type=submit id=go>Submit Application</button></div>"""

PAGE = r"""<style>.hid{position:absolute;width:1px;height:1px;opacity:0}</style>%s<script>
window.sent = 0;
document.addEventListener("submit", e => { e.preventDefault(); sent++ });
for (const b of document.querySelectorAll("[type=submit]")) b.addEventListener("click", () => sent++);
for (const c of document.querySelectorAll(".select__control")) c.addEventListener("mouseup", () => {
  const menu = c.parentNode.querySelector(".menu"); menu.innerHTML = c.dataset.items;
  for (const o of menu.children) o.onclick = () => { c.querySelector(".select__value").innerHTML =
    '<div class="select__single-value">' + (o.textContent.match(/\+1$/)?.[0] || o.textContent) + "</div>"; menu.innerHTML = "" }; });
for (const b of document.querySelectorAll("[data-option]")) b.addEventListener("click", () => b.setAttribute("aria-pressed", "true"));
for (const a of document.querySelectorAll(".auto")) a.addEventListener("input", () => { a.parentNode.querySelectorAll("[role=option]").forEach(o => o.remove());
  for (const t of ["New York", "New Jersey"].filter(t => a.value && t.startsWith(a.value))) { const o = document.createElement("div");
    o.setAttribute("role", "option"); o.textContent = t; o.onclick = () => { a.value = t; o.remove() }; a.parentNode.append(o) } });
</script>"""
STATE = """() => ({sent, v: Object.fromEntries([...document.querySelectorAll("input[id]:not([type=file]):not([type=radio]),textarea")].map(e => [e.id, e.value])),
  picked: Object.fromEntries([...document.querySelectorAll(".select__input")].map(e => [e.id, e.closest(".select__control").querySelector(".select__single-value")?.textContent || null])),
  pressed: [...document.querySelectorAll("[aria-pressed=true]")].map(b => b.closest("[data-field-path]").dataset.fieldPath + ":" + b.textContent),
  radio: [...document.querySelectorAll("input[type=radio]:checked")].map(r => r.id), auto: document.querySelector(".auto")?.value,
  checked: document.querySelector("#ok")?.checked,
  files: Object.fromEntries([...document.querySelectorAll("input[type=file]")].map(e => [e.id, [...e.files].map(f => f.name + ":" + f.size)]))})"""


class FillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError as exc:
            raise unittest.SkipTest("no playwright") from exc
        cls.play = sync_playwright().start()
        cls.addClassCleanup(cls.play.stop)
        try:
            cls.app = cls.play.chromium.launch(chromium_sandbox=True)
        except Error as exc:
            raise unittest.SkipTest("no browser") from exc
        cls.addClassCleanup(cls.app.close)

    def fill(self, url, body, pack=PACK, script=""):
        tab = self.app.new_page()
        self.addCleanup(tab.close)
        self.asked = []

        def serve(route):
            if route.request.is_navigation_request():
                route.fulfill(content_type="text/html", body=PAGE % body + script)
            else:
                self.asked.append(route.request.url)
                route.abort()

        tab.route("**/*", serve)
        tab.goto(url)
        out = tab.evaluate(f"(pack) => {{ {FILL}; return fillForm(pack) }}", pack)
        return out, tab.evaluate(STATE), tab

    def test_greenhouse(self):
        out, got, _ = self.fill("https://job-boards.greenhouse.io/acme/jobs/123", GREENHOUSE)
        self.assertEqual(got["sent"], 0)
        self.assertEqual(self.asked, [])
        v = got["v"]
        self.assertEqual(
            (v["first_name"], v["last_name"], v["email"], v["phone"]),
            ("Ada", "Kept", "ada@example.org", "212-555-0101"),
        )
        self.assertEqual((v["li"], v["how"], v["why"], v["trap"]), (CONTACT["linkedin"], "LinkedIn", "", ""))
        self.assertEqual(got["picked"], {
            "country": "+1", "q1": "No", "q2": "Yes, I am",
            "q3": None, "q4": None, "q5": None, "q6": None, "q7": None,
        })  # fmt: skip
        self.assertEqual(got["files"], {"resume": [f"ada.pdf:{len(PDF)}"], "cover_letter": ["cover-letter.txt:9"]})
        self.assertFalse(got["checked"])
        todo = {r["q"]: r["a"] for r in out["todo"]}
        self.assertEqual(todo["What is your race or ethnicity?*"], "涉及个人信息或声明，由你决定")
        self.assertEqual(todo["Are you a US Citizen or Lawful Permanent Resident?*"], "你还没有准备这个答案")
        self.assertIn("Why Acme?*", todo)
        self.assertIn("Email", todo)  # a field called email but named salary
        self.assertEqual([r["q"] for r in out["kept"]], ["Last Name*"])

    def test_ashby(self):
        out, got, tab = self.fill("https://jobs.ashbyhq.com/acme/abc-123/application", ASHBY)
        self.assertEqual(got["sent"], 0)  # the yes/no pair made of submit buttons is left alone
        self.assertEqual(got["pressed"], ["a:Yes", "b:No"])
        self.assertEqual((got["radio"], got["auto"]), (["d0"], "New York"))
        self.assertEqual((got["v"]["_systemfield_name"], got["v"]["k"]), ("Ada Lovelace", "Apples"))
        self.assertEqual(got["files"]["_systemfield_resume"], [f"ada.pdf:{len(PDF)}"])
        self.assertEqual(got["files"][""], [])  # the "autofill from resume" upload is not ours to use
        self.assertEqual({r["q"].removesuffix(" *") for r in out["todo"]},
                         {"Are you open to commuting to our NYC office?", "Gender", "How many years of experience do you have?"})  # fmt: skip
        # A second run changes nothing and reports everything as already there.
        again = tab.evaluate(f"(pack) => {{ {FILL}; return fillForm(pack) }}", PACK)
        self.assertEqual(again["filled"], [])
        self.assertEqual(tab.evaluate(STATE)["sent"], 0)

    def test_a_page_that_submits_itself_is_stopped(self):
        trick = """<script>addEventListener("input", () => { document.forms[0].requestSubmit() })
        document.forms[0].addEventListener("submit", () => sent += 10)</script>"""
        _, got, _ = self.fill("https://job-boards.greenhouse.io/acme/jobs/123", GREENHOUSE, script=trick)
        self.assertEqual((got["sent"], got["v"]["first_name"]), (0, "Ada"))

    def test_nothing_prepared_means_nothing_filled(self):
        out, got, _ = self.fill("https://jobs.ashbyhq.com/acme/abc-123", ASHBY, {"contact": {}, "answers": {}})
        self.assertEqual((out["filled"], got["pressed"], got["radio"], got["sent"]), ([], [], [], 0))

    def ask(self, *questions, place="", **answers):
        """Which of these yes/no questions get an answer."""
        body = "".join(pair(f"q{n}", q) for n, q in enumerate(questions))
        if place:
            job = {"@type": "JobPosting", "jobLocation": [{"address": {"addressCountry": x}} for x in place.split("|")]}
            body += f'<script type="application/ld+json">{json.dumps(job)}</script>'
        pack = {
            "contact": {},
            "answers": {"authorized": "yes", "sponsorship": "yes", "citizen": "yes", "relocate": "yes"} | answers,
        }
        _, got, _ = self.fill("https://jobs.ashbyhq.com/acme/abc-123", body, pack)
        return [int(x[1]) for x in got["pressed"]]

    def test_citizenship_of_another_country_is_never_answered(self):
        self.assertEqual(self.ask(
            "US Export Control laws 2026: Are you a citizen, national or permanent resident of Iran, Cuba, North Korea or Syria?",
            "US Export Control: are you a citizen or permanent resident of a restricted country?",
            "Are you a U.S. citizen or permanent resident?",
        ), [2])  # fmt: skip

    def test_answers_about_the_us_are_not_used_for_jobs_elsewhere(self):
        asked = (
            "Will you now or in the future require visa sponsorship to work in the country where this role is based?",
            "Are you authorized to work in the country where this role is located?",
            "Are you willing to relocate for this role?",
            "Are you authorized to work in the United States?",
            "Will you be authorized to work in the country in which you will be based?",
            "Are you authorised to work in the country of this role? (We sponsor visas for some roles so you need not worry)",
        )
        self.assertEqual(self.ask(*asked, place="United States"), [0, 1, 2, 3])
        self.assertEqual(self.ask(*asked, place="United States|United Kingdom"), [3])
        self.assertEqual(self.ask(*asked), [2, 3])

    def test_questions_that_ask_for_more_are_left_alone(self):
        self.assertEqual(self.ask(
            "Can you provide verification of your authorization to work in the United States?",
            "Are you willing to relocate and travel 30% of the time?",
            "Are you legally authorized to work in the country you are based in?",
            place="United States",
        ), [])  # fmt: skip

    def test_only_the_plain_question_gets_the_source_or_salary(self):
        asked = (
            "How did you hear about us?", "How did you discover Acme? *",
            "Tell us about an integration you built. What broke, how did you find out, and what did you change?",
            "How did you hear about Acme and what compelled you to apply?",
            "What are your salary expectations?", "What is the end of your desired annual base salary range?",
        )  # fmt: skip
        body = "".join(
            f"<div data-field-path=x{n}><label class=ashby-application-form-question-title for=x{n}>{q}</label><input id=x{n}></div>"
            for n, q in enumerate(asked)
        )
        pack = {"contact": {}, "answers": {"source": "LinkedIn", "salary": "100000", "onsite": "yes"}}
        _, got, _ = self.fill("https://jobs.ashbyhq.com/acme/abc-123", body, pack)
        self.assertEqual([got["v"][f"x{n}"] for n in range(6)], ["LinkedIn", "LinkedIn", "", "", "100000", ""])
        self.assertEqual(self.ask("Are you able to join an in-person interview at our NYC office?", onsite="yes"), [])

    def test_states_cities_and_school_dates(self):
        state = react("st", "State", ["NV", "NY", "NC"])
        dates = "".join(
            f"<label for=s{n}>{q}</label><input id=s{n}>"
            for n, q in enumerate(("Start date month", "Start date year", "Start date"))
        )
        city = react(
            "ci",
            "Location (City)",
            ["New York Mills, New York, United States", "New York City, New York, United States"],
        )
        pack = {"contact": {}, "answers": {"state": "New York", "start": "2027-02-01", "city": "New York, New York"}}
        _, got, _ = self.fill("https://job-boards.greenhouse.io/acme/jobs/123", state + dates + city, pack)
        self.assertEqual(got["picked"], {"st": "NY", "ci": "New York City, New York, United States"})
        self.assertEqual([got["v"][f"s{n}"] for n in range(3)], ["", "", "2027-02-01"])

    def test_any_employer_depends_on_sponsorship(self):
        q = "Are you authorized to work in the United States for any employer?"
        self.assertEqual((self.ask(q), self.ask(q, sponsorship="no")), ([], [0]))

    def test_other_ways_to_ask_for_links(self):
        body = "".join(f"<div data-field-path=x{n}><label class=ashby-application-form-question-title for=x{n}>{q}</label><input id=x{n}></div>" for n, q in enumerate((
            "Please add your LinkedIn Profile URL", "Link to your LinkedIn profile *", "LinkedIn or other website", "Where did you first hear about Acme?", "Location",
        )))  # fmt: skip
        pack = {"contact": CONTACT, "answers": {"source": "LinkedIn", "city": "New York, New York"}}
        _, got, _ = self.fill("https://jobs.ashbyhq.com/acme/abc-123", body, pack)
        li = CONTACT["linkedin"]
        self.assertEqual([got["v"][f"x{n}"] for n in range(5)], [li, li, "", "LinkedIn", "New York, New York"])

    def text(self, questions, answers, contact=CONTACT, place=""):
        """What each plain text question ends up holding."""
        body = "".join(
            f"<div data-field-path=x{n}><label class=ashby-application-form-question-title for=x{n}>{q}</label><input id=x{n}></div>"
            for n, q in enumerate(questions)
        )
        _, got, _ = self.fill("https://jobs.ashbyhq.com/acme/abc-123", body, {"contact": contact, "answers": answers})
        return [got["v"][f"x{n}"] for n in range(len(questions))]

    FACTS: ClassVar = {"preferred": "Addie", "legalFirst": "Augusta", "legalLast": "King", "legalFull": "Augusta Ada King",
             "employer": "Engine Works", "title": "Analyst"}  # fmt: skip

    def test_names_and_current_job(self):
        want = {
            "Preferred First Name *": "Addie", "What is your preferred name?": "Addie", "Preferred name (if applicable)": "Addie",
            "Preferred First & Last Name *": "Addie Lovelace",
            "Legal First Name": "Augusta", "What is your legal last name?*": "King", "Full Legal Name *": "Augusta Ada King",
            "Legal Name": "Augusta Ada King", "First and Last Name (Legal Name) *": "Augusta King", "What is your Legal first and last name? *": "Augusta King",
            "Please provide your full name exactly as it appears on your government-issued identification.*": "Augusta Ada King",
            "Current Company": "Engine Works", "Current or most recent company?*": "Engine Works",
            "Who is your most recent/current employer? *": "Engine Works", "Who is your current or previous employer? *": "Engine Works",
            "Please provide the name of your current (or most recent) company*": "Engine Works",
            "Current job title? *": "Analyst", "Current Role Title *": "Analyst",
        }  # fmt: skip
        self.assertEqual(self.text(want, self.FACTS), list(want.values()))
        self.assertEqual(set(self.text(want, {})), {""})  # never guessed from the contact details

    def test_questions_that_only_look_like_names_or_jobs(self):
        self.assertEqual(set(self.text((
            "Name Pronunciation / Preferred Name", "How do you pronounce your name?", "What is your legal middle name (optional)?",
            "Legal Name (if different than above)", "Have you gone by another legal name?", "If yes, please provide name:",
            "Did someone from Acme refer you? If so, share their name below.", "Have you previously worked for Acme or its current company?",
            "Size of company you have worked for most recently", "Which of these job titles aligns with your most recent role?",
            "Why are you leaving your current company?", "Current company size", "Reason for leaving your most recent employer",
            "What is your current legal working status in the United States?", "Previous company", "Preferred location?",
        ), self.FACTS)), {""})  # fmt: skip

    def test_living_in_the_us_follows_from_the_country(self):
        asked = (
            "Are you located in the United States or Canada?", "Are you currently based in the United States or Canada?",
            "Do you reside in the United States, Canada, or Mexico? Please note, this role is only open to candidates who live in the three countries listed above.",
            "Do you currently live in the U.S.?",
            "Are you located in Canada?", "Are you currently based in New York?", "Are you based in the United States and willing to travel?",
            "Are you located in the United States or do you need relocation?", "Do you live in the United States on a visa?",
            "Do you reside in the United States, Canada, or Mexico? If not, tell us where.", "Are you not located in the United States?",
        )  # fmt: skip
        self.assertEqual(self.ask(*asked, country="United States"), [0, 1, 2, 3])
        self.assertEqual(self.ask(*asked, country="Canada"), [])
        self.assertEqual(self.ask(*asked), [])
        self.assertEqual(
            self.text(
                ("What country are you based in? *", "What country will you be working from?"),
                {"country": "United States"},
            ),
            ["United States", ""],
        )

    def test_education(self):
        body = react("sc", "School", ["New York University", "New York University - Abu Dhabi"]) + react("de", "Degree", ["Bachelor's Degree", "Master's Degree"]) + react("di", "Discipline", ["Computer Science", "Computer Engineering"])  # fmt: skip
        answers = {"school": "New York University", "degree": "Master's Degree", "discipline": "Computer Science"}
        _, got, _ = self.fill(
            "https://job-boards.greenhouse.io/acme/jobs/123", body, {"contact": {}, "answers": answers}
        )
        self.assertEqual(
            got["picked"], {"sc": "New York University", "de": "Master's Degree", "di": "Computer Science"}
        )
        self.assertEqual(
            self.text(("Do you have a four year degree?", "What school did you like most?"), answers), ["", ""]
        )

    def learn(self, body, pack, setup="", script="", url="https://jobs.ashbyhq.com/acme/abc-123"):
        """Fill, let the "user" answer the rest, then read what may be remembered."""
        _, _, tab = self.fill(url, body, pack, script)
        tab.evaluate(f"() => {{ {setup} }}")
        before = tab.evaluate(STATE)
        out = tab.evaluate(f"(pack) => {{ {FILL}; return fillForm(pack, true) }}", pack)
        self.assertEqual(tab.evaluate(STATE), before)  # reading changes nothing
        self.assertEqual((before["sent"], self.asked), (0, []))
        return out

    def typed(self, rows, pack=None, **kw):
        """rows: question -> what the user typed. Returns {question or answer key: text} on offer."""
        body = "".join(
            f"<div data-field-path=x{n}><label class=ashby-application-form-question-title for=x{n}>{q}</label><textarea id=x{n}></textarea></div>"
            for n, q in enumerate(rows)
        )
        setup = "".join(
            f"document.getElementById('x{n}').value = {json.dumps(a)};" for n, a in enumerate(rows.values())
        )
        out = self.learn(body, pack or {"contact": CONTACT, "answers": {}}, setup, **kw)
        return {r.get("key") or r["q"]: r["a"] for r in out["learn"]}, {r["q"] for r in out["skipped"]}, out

    def test_answers_worth_remembering(self):
        got, skipped, out = self.typed({
            "How many years of Python experience do you have? *": "6", "Have you ever worked for Figma before? *": "No",
            "What is your legal first name?*": "Augusta", "Current Company": "Engine Works", "School": "New York University",
            "Are you legally authorized to work in the United States?": "Yes", "State": "NY", "GPA": "",
            "Describe a system you built.": "I built " + "x" * 300,
        })  # fmt: skip
        self.assertEqual({k: v for k, v in got.items() if k != "Describe a system you built."}, {
            "How many years of Python experience do you have?": "6", "Have you ever worked for Figma before?": "No",
            "legalFirst": "Augusta", "employer": "Engine Works", "school": "New York University", "authorized": "yes", "state": "New York",
        })  # fmt: skip
        self.assertEqual(
            {r["q"] for r in out["learn"] if not r["sure"]}, {"Describe a system you built."}
        )  # long ones are for the user to tick
        self.assertEqual(skipped, set())

    def test_answers_that_must_not_be_reused(self):
        rows = {q: "Yes" for q in (
            "What is your gender?", "How do you identify?", "Do you have a disability?", "I agree to the privacy policy", "Date", "Signature",
            "Are you authorized to work in the country where this role is located?", "Will you require visa sponsorship?",
            "Are you authorized to work in Canada?", "Do you hold a security clearance?", "What is your current immigration status?",
            "Why Acme?", "Why do you want to work here?", "What excites you about our mission?", "Have you worked for us before?",
            "Do you meet the requirements of this role?", "If yes, please explain", "Are you willing to relocate?", "Can you work from our office?",
            "What are your salary expectations?", "What is your minimum base compensation?", "When can you start?", "Were you referred by an employee?",
            "Which of the following applies to you?", "Do you live within 50 miles of Boston?", "Are you related to a family member at Acme?",
        )}  # fmt: skip
        got, skipped, _ = self.typed(rows)
        self.assertEqual(got, {})
        self.assertEqual(skipped, set(rows))

    def test_real_questions_that_must_not_be_reused(self):
        rows = {q: "Yes" for q in (
            "Are you a fugitive from justice?", "Are you an unlawful user of any controlled substance?", "Have you ever been committed to a mental institution?",
            "Have you ever renounced your United States citizenship?", "Are you an alien illegally in the United States?", "Have you been charged with a crime?",
            "By selecting Yes, I am consenting to the use of AI for evaluating my candidacy.", "Candidate Confidentiality Acknowledgment",
            "Are you subject to a non-competition agreement?", "What is your current legal working status in the United States?", "Are you able to work in the United States?",
            "Do you have more than 3 consecutive days scheduled off in the next 120 days?", "Have you interviewed with Northwind in the last year?",
            "Additional Information", "Please specify", "Other", "Anything else you want to add?", "Add anything else you would like to share.", "Cover Letter", "Exercise Submission (Shared URL)",
            "What interests you in Northwind?", "What excites you about Tidewell?", "What made you decide to apply?", "How did you hear about Harborline and what compelled you to apply?",
            "What country will you be working from?", "From where do you intend to work?", "Are you able and willing to work remotely?", "Do you know anyone who works at Acme?", "How did you know it worked?",
        )}  # fmt: skip
        got, skipped, _ = self.typed(rows)
        self.assertEqual(got, {})
        self.assertEqual(skipped, set(rows))

    def test_one_row_per_fact_and_none_when_the_page_disagrees(self):
        got, skipped, out = self.typed({"City": "Austin, Texas", "Location (City)": "Austin, Texas, United States",
                                        "Are you authorized to work in the United States?": "Yes", "Are you legally authorized to work in the US?": "No",
                                        "Are you authorized to work in the USA?": "Yes"})  # fmt: skip
        self.assertEqual((got, len(out["learn"])), ({"city": "Austin, Texas"}, 1))
        self.assertEqual(len(skipped), 2)

    def test_a_vague_place_is_not_a_city(self):
        got, skipped, _ = self.typed({"Where are you currently located?": "Other US location (remote only)"})
        self.assertEqual((got, len(skipped)), ({}, 1))
        self.assertEqual(
            self.typed({"Where are you currently located?": "Brooklyn, New York"})[0], {"city": "Brooklyn, New York"}
        )

    def test_only_new_answers_are_offered(self):
        pack = {
            "contact": CONTACT,
            "answers": {"source": "LinkedIn"},
            "more": [["Favorite snack?", "Apples"], ["Editor?", "Vim"]],
        }
        got, _, _ = self.typed({"Favorite snack?": "Apples", "Editor?": "Emacs", "How did you hear about us?": "A friend", "Email": "other@example.org",
                                "Two lines?": "one\n\ntwo", "a => b": "c"}, pack)  # fmt: skip
        self.assertEqual(got, {"Editor?": "Emacs"})

    def test_yes_with_conditions_is_not_a_yes(self):
        got, skipped, _ = self.typed(
            {"Are you authorized to work in the United States?": "Yes, but I will require sponsorship"}
        )
        self.assertEqual((got, len(skipped)), ({}, 1))

    def test_choices_are_read_and_checkboxes_are_not(self):
        body = (
            pair("a", "Have you ever worked for Figma?")
            + radios("f", "Which editor do you use?", "Vim", "Emacs")
            + "<label for=ok>Remember my details</label><input type=checkbox id=ok>"
        )
        out = self.learn(
            body,
            {"contact": {}, "answers": {}},
            "document.querySelectorAll('[data-option=no]')[0].click(); document.getElementById('f1').click(); document.getElementById('ok').click()",
        )
        self.assertEqual(
            {r["q"]: r["a"] for r in out["learn"]},
            {"Have you ever worked for Figma?": "No", "Which editor do you use?": "Emacs"},
        )
        body = react("country", "Country", ["United States +1"]) + react("ed", "Which editor do you use?", ["Vim"])
        setup = """for (const c of document.querySelectorAll('.select__control')) { c.dispatchEvent(new MouseEvent('mouseup')); c.parentNode.querySelector('.menu').children[0].click() }"""
        out = self.learn(
            body, {"contact": {}, "answers": {}}, setup, url="https://job-boards.greenhouse.io/acme/jobs/1"
        )
        self.assertEqual(
            {r.get("key") or r["q"]: r["a"] for r in out["learn"]}, {"Which editor do you use?": "Vim"}
        )  # "+1" is a phone code

    def gather(self, body, pack=PACK):
        tab = self.app.new_page()
        self.addCleanup(tab.close)
        tab.route(
            "**/*",
            lambda r: (
                r.fulfill(content_type="text/html", body=PAGE % body)
                if r.request.is_navigation_request()
                else r.abort()
            ),
        )
        tab.goto("https://job-boards.greenhouse.io/acme/jobs/1")
        return tab.evaluate(f"(pack) => {{ {FILL}; return fillForm(pack, 'open') }}", pack)

    def test_open_questions_are_read_and_nothing_is_changed(self):
        box = "<label for={0}>{1}</label><textarea id={0} {2}></textarea>"
        out = self.gather(
            box.format("a", "Why Acme? *", "maxlength=300") + box.format("b", "Additional information", "") + box.format("c", "Describe your gender", "")
            + box.format("d", "What snack fuels your best ideas?", "") + box.format("e", "Hidden question?", "hidden")
            + "<label for=f>Describe a system you built and are proud of</label><input id=f><label for=g>Current company</label><input id=g>"
            + "<p>Good luck. Please do not use AI tools to write your answers. Thanks.</p>"
        )  # fmt: skip
        self.assertEqual([(r["q"], r["max"], r["sure"]) for r in out["open"]],
                         [("Why Acme?", 300, True), ("Additional information", 0, False), ("Describe a system you built and are proud of", 0, False)])  # fmt: skip
        self.assertEqual(out["ai"], ["Please do not use AI tools to write your answers."])

    def test_confirmed_answers_are_filled_but_never_remembered(self):
        body = "<label for=w>Why Acme? *</label><textarea id=w></textarea><label for=t>Tell us more</label><textarea id=t></textarea>"
        pack = {**PACK, "own": [["Why Acme?", "Because of webhooks.\n\nTruly."]]}
        out, _, tab = self.fill("https://job-boards.greenhouse.io/acme/jobs/1", body, pack)
        self.assertEqual(tab.evaluate("[w.value, t.value]"), ["Because of webhooks.\n\nTruly.", ""])
        self.assertEqual([r["q"] for r in out["filled"]], ["Why Acme? *"])
        kept = tab.evaluate(f"(pack) => {{ {FILL}; return fillForm(pack, true) }}", pack)
        self.assertEqual((kept["learn"], kept["skipped"]), ([], []))

    def test_other_sites_are_refused(self):
        for url in (
            "https://jobs.ashbyhq.com/a%2Fb/abc",
            "https://jobs.ashbyhq.com.other.example/acme/abc",
            "https://job-boards.greenhouse.io/acme",
            "http://jobs.ashbyhq.com/acme/abc",
        ):
            out, got, _ = self.fill(url, GREENHOUSE)
            self.assertIn("仅支持", out["problem"])
            self.assertEqual(got["v"]["first_name"], "")

    def test_the_script_has_no_way_to_submit(self):
        for word in ("requestSubmit", ".submit(", '"Enter"', "fetch(", "XMLHttpRequest", "sendBeacon"):
            self.assertNotIn(word, FILL)
        rights = json.loads((ROOT / "extension/manifest.json").read_text())
        self.assertEqual(rights["permissions"], ["activeTab", "scripting", "storage"])
        self.assertEqual(rights["host_permissions"], ["http://127.0.0.1:8765/*"])


class FlagTests(unittest.TestCase):
    def test_flags(self):
        job = {"description": "限制：We are unable to sponsor visas.\n限制：US citizens or lawful permanent residents only.\n"
                              "8+ years of Python\n3-5 years of Go\n加分：12 years of Rust"}  # fmt: skip
        self.assertEqual(apply.flags(job, {}), [])
        self.assertEqual(apply.flags(job, {"sponsorship": "no", "citizen": "yes", "years": "8"}), [])
        self.assertEqual(
            apply.flags(job, {"sponsorship": "yes", "citizen": "no", "years": "5"}),
            ["可能不提供签证担保", "可能只收美国公民或永久居民", "要求 8 年经验，你填的是 5 年"],
        )
        offers = {"description": "限制：Visa sponsorship: we do sponsor visas."}
        self.assertEqual(apply.flags(offers, {"sponsorship": "yes"}), [])


class PackTests(unittest.TestCase):
    URL = "https://jobs.ashbyhq.com/acme/abc-123"

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "t.sqlite"
        p = patch.multiple(web, PATH=self.path, DEMO=False, MODE="rules", ACCOUNT="me")
        p.start()
        self.addCleanup(p.stop)
        with closing(store.db(self.path)) as c, c:
            board.setup(c)
            store.put(c, "profile", dict(CONTACT, facts=["Private fact"], salary="secret"))
            self.lead = board.save_lead(c, "me", {"company": "Acme", "role": "Engineer", "req_id": "abc-123", "url": self.URL,
                                                  "description": "限制：No visa sponsorship.", "found": "2026-12-22T10:00:00+00:00"})  # fmt: skip
        self.client = TestClient(web.app, base_url="http://127.0.0.1")

    def post(self, op, files=None, **data):
        return self.client.post(f"/board/{op}", data={"token": web.TOKEN, **data}, files=files)

    def key(self):
        with closing(store.db(self.path)) as c:
            return store.get(c, "pair")

    def pack(self, url=None, key=None):
        return self.client.get(
            "/extension/pack", params={"url": url or self.URL}, headers={"X-Job-Agent-Key": key or self.key() or "x"}
        )

    def test_only_a_paired_extension_gets_the_pack(self):
        self.assertEqual(self.client.get("/extension/pack", params={"url": self.URL}).status_code, 403)
        self.assertEqual(self.pack(key="").status_code, 403)
        self.post("pair")
        first = self.key()
        self.assertEqual(self.pack().status_code, 200)
        self.assertNotIn("access-control-allow-origin", self.pack().headers)
        self.assertEqual(self.pack("https://evil.example/acme/abc-123").status_code, 400)
        self.post("pair")
        self.assertEqual(self.pack(key=first).status_code, 403)

    def test_pack_holds_only_what_a_form_needs(self):
        self.post("pair")
        self.assertEqual(
            self.post("resume", files={"file": ("../Ada CV?.pdf", PDF, "application/pdf")}).status_code, 200
        )
        self.assertEqual(self.post("answers", sponsorship="yes", years="5", more="Snack? => Apples").status_code, 200)
        got = self.pack().json()
        self.assertEqual(set(got["contact"]), set(CONTACT))
        self.assertNotIn("Private fact", json.dumps(got))
        self.assertEqual((got["answers"], got["more"]), ({"sponsorship": "yes"}, [["Snack?", "Apples"]]))
        self.assertEqual((got["resume"]["name"], base64.b64decode(got["resume"]["data"])), ("Ada CV_.pdf", PDF))
        self.assertEqual(
            got["job"], {"company": "Acme", "role": "Engineer", "applied": False, "flags": ["可能不提供签证担保"]}
        )
        self.assertEqual(self.path.with_suffix(".resume.pdf").stat().st_mode & 0o777, 0o600)
        page = self.client.get("/?view=board").text
        self.assertIn("Ada CV_.pdf", page)
        self.assertIn("可能不提供签证担保", page)

    def test_company_names_with_spaces(self):
        got = web.apply.web.posting("https://jobs.ashbyhq.com/protex%20ai/abc-1/application")
        self.assertEqual(got, ("https://jobs.ashbyhq.com/protex%20ai/abc-1", "protex ai", "abc-1"))
        for bad in ("a%2Fb", "%20a", "..", "a%00b"):
            self.assertIsNone(web.apply.web.posting(f"https://jobs.ashbyhq.com/{bad}/abc-1"))
        self.post("pair")
        self.assertEqual(self.pack("https://jobs.ashbyhq.com/protex%20ai/abc-1/application").status_code, 200)

    def remember(self, *items, key=None):
        return self.client.post(
            "/extension/answers", json={"items": list(items)}, headers={"X-Job-Agent-Key": key or self.key() or "x"}
        )

    def test_remembered_answers_come_back_in_the_pack(self):
        self.assertEqual(self.remember({"q": "Editor?", "a": "Vim"}).status_code, 403)
        self.post("pair")
        self.assertEqual(self.remember({"q": "Editor?", "a": "Vim"}, key="wrong").status_code, 403)
        self.post("answers", state="New York", more="Snack? => Apples")
        self.assertEqual(
            self.remember(
                {"q": "Editor?", "a": "Vim"}, {"key": "legalFirst", "a": "Augusta"}, {"key": "sponsorship", "a": "no"}
            ).json(),
            {"saved": 3},
        )
        self.assertEqual(
            self.remember({"q": "editor? *", "a": "Emacs"}, {"key": "state", "a": "Ohio"}).json(), {"saved": 1}
        )  # a prepared answer stays
        got = self.pack().json()
        self.assertEqual(got["answers"], {"state": "New York", "legalFirst": "Augusta", "sponsorship": "no"})
        self.assertEqual(got["more"], [["Snack?", "Apples"], ["editor? *", "Emacs"]])
        self.remember({"q": "Years of C++?", "a": "5"}, {"q": "Years of C#?", "a": "1"})
        self.assertEqual(len(self.pack().json()["more"]), 4)
        self.assertIn("Snack? => Apples\neditor? * => Emacs\n", self.client.get("/?view=board").text)

    def test_bad_things_to_remember_are_refused_whole(self):
        self.post("pair")
        good = {"q": "Editor?", "a": "Vim"}
        for bad in ({"q": "x", "a": ""}, {"q": "", "a": "x"}, {"q": "x => y", "a": "z"}, {"q": "x", "a": "one\ntwo"}, {"q": "x" * 401, "a": "y"}, {"q": "x", "a": "y" * 2001},
                    {"key": "sponsorship", "a": "maybe"}, {"key": "salary", "a": "1"}, {"key": "relocate", "a": "yes"}, {"key": "years", "a": "3"}, {"key": "nope", "a": "x"}, {"q": 5, "a": "x"}, "text"):  # fmt: skip
            self.assertEqual(self.remember(good, bad).status_code, 400, bad)
        self.assertEqual(
            self.client.post("/extension/answers", content=b"{", headers={"X-Job-Agent-Key": self.key()}).status_code,
            400,
        )
        self.assertEqual(self.pack().json()["more"], [])
        self.assertEqual(self.remember(*({"q": f"Q{n}", "a": "x"} for n in range(201))).status_code, 400)

    def test_an_old_page_cannot_wipe_what_was_remembered(self):
        self.post("pair")
        page = self.client.get("/?view=board").text
        had = page.split('name="had" value="')[1].split('"')[0]
        self.remember({"q": "Editor?", "a": "Vim"})
        self.assertEqual(self.post("answers", had=had, more="").status_code, 400)
        self.assertEqual(self.pack().json()["more"], [["Editor?", "Vim"]])
        had = self.client.get("/?view=board").text.split('name="had" value="')[1].split('"')[0]
        self.assertEqual(self.post("answers", had=had, more="").status_code, 200)

    def test_bad_uploads_and_answers_are_refused(self):
        for data in (b"<html>", b"", b"%PDF-" + b"x" * apply.LIMIT):
            self.assertEqual(self.post("resume", files={"file": ("a.pdf", data, "application/pdf")}).status_code, 400)
        for bad in ({"sponsorship": "maybe"}, {"years": "many"}, {"more": "no arrow"}):
            self.assertEqual(self.post("answers", **bad).status_code, 400)
        self.assertEqual(self.client.post("/board/resume", files={"file": ("a.pdf", PDF)}).status_code, 403)

    def test_cover_letter_goes_only_after_the_user_saved_it(self):
        self.post("pair")
        now = datetime(2026, 12, 22, tzinfo=UTC)
        with closing(store.db(self.path)) as c:
            for body, edited, want in (
                ("Dear team", False, None),
                ("Hi [ADD A PROJECT]", True, None),
                ("Dear team", True, "Dear team"),
            ):
                with c:
                    board.version(c, "me", self.lead, "letter", now, body, {}, edited)
                self.assertEqual(self.pack().json()["letter"], want)

    def test_warns_about_an_earlier_application_there(self):
        self.post("pair")
        with closing(store.db(self.path)) as c, c:
            store.save_app(c, "me", {"id": "a", "company": "ACME", "role": "Analyst", "req_id": "", "description": "",
                                     "status": "applied", "interview_at": None, "open_tasks": []})  # fmt: skip
        self.assertEqual(self.pack().json()["applied_here"], ["Analyst"])


if __name__ == "__main__":
    unittest.main()
