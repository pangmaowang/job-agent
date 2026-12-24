"""Pull recruiting mail read-only from Gmail and write desensitized eval inputs.

Raw mail stays in memory. Only redacted text is written, to a private folder outside
the project (default ~/private/job-agent-eval, mode 700/600). Review the output by hand
before using it: regex redaction cannot catch every name.

  .venv/bin/python -m eval.import_gmail --token ~/private/job-agent-token.json
"""

import argparse
import json
import os
import re
from email.utils import getaddresses, parseaddr
from pathlib import Path

from app.services import Gmail, decode

QUERY = (
    "newer_than:{days}d -category:promotions -category:social ("
    "interview OR recruiter OR recruiting OR candidacy OR application OR "
    "assessment OR 面试 OR 招聘 OR 简历 OR 笔试 OR 投递)"
)
PROFILE = {
    "name": "Sam Example",
    "private_email": "sam.private@example.invalid",
    "facts": [
        "Built a transaction reconciliation service in Python.",
        "Maintained a React dashboard.",
    ],
    "resume_available": True,
    "availability": None,
    "work_authorization": None,
    "salary": None,
    "portfolio_url": None,
}
FREE_MAIL = {"gmail", "outlook", "hotmail", "yahoo", "icloud", "qq", "163", "126"}
PLATFORMS = {
    "greenhouse", "lever", "workday", "myworkday", "ashbyhq", "smartrecruiters",
    "icims", "linkedin", "jobvite", "successfactors", "taleo", "mokahr", "ashby",
    "rippling", "bamboohr", "workable", "workablemail", "breezy", "teamtailor",
    "recruitee", "jazzhr", "applytojob", "dayforce", "oraclecloud", "paylocity",
    "ultipro", "ukg", "avature", "eightfold", "pinpointhq", "dover", "wellfound",
    "brassring", "adp", "gem", "phenompeople", "hire", "hirebridge", "jobs",
}  # fmt: skip
ORG_NOISE = {
    "the", "hiring", "team", "recruiting", "recruitment", "talent", "acquisition",
    "careers", "career", "jobs", "job", "hr", "people", "notifications", "notification",
    "no-reply", "noreply", "application", "applications", "update", "inc", "inc.",
    "llc", "ltd", "corp", "fellowship", "program", "candidate", "experience", "your",
    "our", "my", "a", "an", "reminder", "important", "action", "required", "security",
    "confirm", "thanks", "thank", "re", "fw", "fwd", "we", "we’ve", "we've", "we're",
    "we’re", "received", "receipt", "confirmation", "here's", "here’s",
}  # fmt: skip
NAME = r"[\w&’'.-]*[A-Za-z0-9][\w&’'.-]*(?:,? (?:[A-Z0-9Ō][\w&’'.-]*|of|and|&))*"
SUBJECT_ORG = [  # tried in order; "at X" first so a role title is not taken for the company
    re.compile(r"\bat\s+(?P<org>" + NAME + r")(?:\s+(?i:has|is|was|have)\b|[!.,]|$)"),
    re.compile(
        r"(?i:applying to|application to|application at|application with|interest in|to join|"
        r"apply(?:ing)? with|update from|hello from|thank you from|thanks from)\s+"
        r"(?i:the\s+)?(?i:join(?:ing)?\s+)?(?P<org>" + NAME + ")"
    ),
    re.compile(
        r"^(?P<org>[A-Z0-9Ō][\w&’'.-]*(?: [A-Z0-9Ō][\w&’'.-]*)*)\s*"
        r"(?::|\||[-–—]\s| Job Application| Application| Has Received)"
    ),
]
ACRONYMS = {
    "AI", "HR", "ML", "US", "USA", "API", "CEO", "CTO", "PST", "EST", "EDT", "ET", "PT", "UTC",
    "FAQ", "EEO", "EOE", "OK", "ID", "QA", "UI", "UX", "SQL", "AWS", "GCP", "LLM", "FTE", "SWE",
    "IT", "PM", "AM", "NYC", "RE", "FW", "FYI", "CV", "PDF", "SMS", "MFA", "URL",
}  # fmt: skip
BARE_DOMAIN = re.compile(r"\b[\w-]+\.(?:com|org|io|ai|co|net|cn|dev|app)\b", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
PHONE = re.compile(r"(?<!\w)\+?\d[\d ()\-.]{7,}\d(?!\w)")
LONG_ID = re.compile(r"\b[A-Za-z]{0,4}[-#]?\d{5,}\b")
GREETING = re.compile(r"^(\s*(?i:hi|hello|dear|hey)\s+)([A-Z][\w'’-]+(?: [A-Z][\w'’-]+)?)", re.MULTILINE)
CN_GREETING = re.compile(r"(^|[\s，,。])([\u4e00-\u9fff]{2,4}?)(?=(?:同学)?(?:您好|你好))", re.MULTILINE)
GENERIC = {
    "hiring",
    "team",
    "candidate",
    "there",
    "all",
    "recruiting",
    "talent",
    "applicant",
    "sir",
    "madam",
    "friend",
    "everyone",
}
QUOTED = re.compile(
    r"^(?:On .{5,200}wrote:|-{2,}\s*Original Message|From: .+\nSent: |在.{2,80}写道[:：]).*",
    re.MULTILINE | re.DOTALL,
)
SIGNOFF = re.compile(
    r"^\s*(?:best|best regards|regards|kind regards|thanks|thank you|cheers|sincerely|"
    r"此致|祝好|谢谢|顺祝)[,，!！.]?\s*$",
    re.IGNORECASE,
)


class Redactor:
    """Keeps placeholders consistent across messages so threads still line up."""

    def __init__(self, me, keep_orgs=False):
        self.me = me.casefold()
        # keep_orgs: coarse redaction. Hides only personal details (names, mail, phones, links, ids); company names wait for the review
        self.keep_orgs = keep_orgs
        self.names = {}
        self.companies = {}
        self.people = 0

    def company(self, stem):
        key = stem.casefold()
        if key not in self.companies:
            n = len(set(self.companies.values()))
            tag = chr(ord("A") + n % 26) * (n // 26 + 1)  # A..Z, then AA..ZZ: never reused
            self.companies[key] = "Company" + tag
        return self.companies[key]

    def person(self, name):
        key = name.casefold()
        if key not in self.names:
            self.people += 1
            self.names[key] = "Person" + str(self.people)
        return self.names[key]

    def address(self, addr):
        local, _, domain = addr.lower().partition("@")
        if addr.casefold() == self.me:
            return PROFILE["private_email"]
        parts = domain.split(".")
        stem = parts[-2] if len(parts) >= 2 else domain
        if stem in FREE_MAIL:
            return "person@mail.example"
        if stem in PLATFORMS:
            return "no-reply@ats.example"
        role = "recruiting" if re.search(r"recruit|talent|career|job|hr|hire", local) else "contact"
        if self.keep_orgs:
            return role + "@" + domain
        return role + "@" + self.company(stem).lower() + ".example"

    def org(self, phrase):
        """Register a company name seen in a subject or display name."""
        words = phrase.strip(" \"'!.,:;").split()
        while words and words[-1].casefold().strip(",.") in ORG_NOISE:
            words.pop()
        while words and words[0].casefold() in ORG_NOISE:
            words.pop(0)
        phrase = " ".join(words).strip(" ,.")
        if len(phrase) < 2 or phrase.casefold().startswith(("company", "person", "sam")):
            return None
        squash = re.sub(r"\W", "", phrase.casefold())
        value = None
        for key, known in list(self.companies.items()):
            k = re.sub(r"\W", "", key)
            if k == squash or (min(len(k), len(squash)) >= 4 and (k in squash or squash in k)):
                value = known
                break
        value = value or self.company(phrase)
        self.companies.setdefault(phrase.casefold(), value)
        # Short form: "Maple Grove Credit Union" → "Maple Grove"
        if len(words) >= 3:
            self.companies.setdefault(" ".join(words[:2]).casefold(), value)
        return value

    def learn_subject(self, subject):
        for pattern in SUBJECT_ORG:
            m = pattern.search(subject)
            if m and self.org(m.group("org")):
                return self.org(m.group("org"))
        return None

    def learn(self, headers, platform=False):
        """Register names and company words from headers before redacting the body."""
        for name, addr in getaddresses(headers):
            if not addr:
                continue
            if addr.casefold() == self.me:
                for piece in [name, *name.split()]:
                    if len(piece) > 1:
                        self.names[piece.casefold()] = PROFILE["name"].split()[0]
                continue
            self.address(addr)
            stem = addr.split("@")[-1].split(".")[-2].casefold()
            m = re.match(r"\s*(.+?)\s+(?:from|at|@)\s+(.+)", name or "")
            if m and re.fullmatch(r"[A-Z][\w'’-]+(?: [A-Z][\w'’-]+)?", m.group(1)):
                self.person(m.group(1))
                self.org(m.group(2))
                continue
            for piece in re.split(r"\s*(?:\||\bvia\b|\s-\s)\s*", name or ""):
                piece = piece.strip(" \"'")
                if not piece:
                    continue
                if platform or piece.casefold() == stem or stem in piece.casefold().replace(" ", ""):
                    if not platform:
                        self.companies.setdefault(piece.casefold(), self.company(stem))
                    else:
                        self.org(piece)
                elif re.fullmatch(r"[A-Z][\w'’-]+(?: [A-Z][\w'’-]+){0,2}", piece) and not re.search(
                    r"recruit|talent|team|career|hiring|no.?reply|notification", piece, re.IGNORECASE
                ):
                    self.person(piece)
                    for part in piece.split():
                        self.names.setdefault(part.casefold(), self.person(piece))
                else:
                    self.org(piece)

    def text(self, s):
        s = QUOTED.split(s, maxsplit=1)[0]
        lines = s.splitlines()
        for i, line in enumerate(lines):
            if SIGNOFF.match(line):
                lines = lines[: i + 1]
                break
        s = "\n".join(line for line in lines if not line.lstrip().startswith(">")).strip()
        s = EMAIL.sub(lambda m: self.address(m.group()), s)
        s = URL.sub("https://link.example/redacted", s)
        s = BARE_DOMAIN.sub(lambda m: m.group() if m.group().endswith(".example") else "link.example", s)
        s = PHONE.sub("[电话]", s)
        s = LONG_ID.sub("[编号]", s)
        s = GREETING.sub(
            lambda m: (
                m.group(0) if m.group(2).split()[0].casefold() in GENERIC else m.group(1) + self.person(m.group(2))
            ),
            s,
        )
        s = CN_GREETING.sub(lambda m: m.group(1) + self.person(m.group(2)), s)
        for known, value in sorted(
            [*({} if self.keep_orgs else self.companies).items(), *self.names.items()], key=lambda kv: -len(kv[0])
        ):
            if len(known) < 2 or known.startswith(("company", "person")):
                continue
            # A name that is also an English word ("Notion", "Square") is replaced only when capitalized.
            plain = known in DICTIONARY
            pattern = "|".join(map(re.escape, {known.title(), known.upper()})) if plain else re.escape(known)
            s = re.sub(r"(?<![\w])(?:" + pattern + r")(?![\w])", value, s, flags=0 if plain else re.IGNORECASE)
        return s


def _dictionary():
    try:
        return {w.strip() for w in open("/usr/share/dict/words") if w[:1].islower()}
    except OSError:
        return set()


DICTIONARY = _dictionary()


def private_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def write(path, rows):
    fd = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


ROLE_PATTERNS = [
    r"(?:for|to|join us as) (?:the |our |an? )?(?:open )?(?:\[编号\] )?(?P<r>[A-Z][^.!\n]{3,80}?) (?:role|position|job)\b",
    r"position (?P<r>[A-Z][^.!\n]{3,60}?) - \[编号\]",
    r"application for (?:our )?(?P<r>[A-Z][^.!\n]{3,60}?)(?:[.!]| and | at )",
    r"Position: (?P<r>[^\n]{3,60})",
]


def guess_role(subject, body):
    """Guess the job title from the redacted body or subject. Empty when unsure, which matches by company."""
    for text in (body, subject):
        for pattern in ROLE_PATTERNS:
            m = re.search(pattern, text)
            if not m:
                continue
            role = re.sub(r"\s+", " ", m.group("r")).strip(" ,(")
            role = re.sub(r"^(?:(?:for|to) (?:the|our) )", "", role)
            role = re.split(r" at Company[A-Z]+\b", role)[0]
            if role in text and not role.startswith("Company"):
                return role
    return ""


def build(api, query, label, limit, extra=(), coarse=False, prefix="R"):
    me = api("profile")["emailAddress"]
    red = Redactor(me, keep_orgs=coarse)
    params = {"q": query, "maxResults": min(limit, 100)}
    if label:
        params["labelIds"] = label
    ids = []
    while len(ids) < limit:
        page = api("messages", **params)
        ids += [m["id"] for m in page.get("messages", [])]
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    msgs = [decode(api("messages/" + mid, format="raw")) for mid in ids[:limit]]
    # Pass 1: a sender domain that mails about two or more companies is a hiring platform.
    seen = {}
    probe = Redactor(me)
    for msg in msgs:
        _, sender = parseaddr(msg["sender"])
        stem = sender.split("@")[-1].split(".")[-2].casefold() if "@" in sender else ""
        org = probe.learn_subject(msg["subject"])
        if stem and org:
            seen.setdefault(stem, set()).add(org)
    PLATFORMS.update(stem for stem, orgs in seen.items() if len(orgs) >= 2)
    # Pass 2: learn every name first, so a company named in one subject is hidden everywhere.
    subject_org = []
    for msg in msgs:
        _, sender = parseaddr(msg["sender"])
        stem = sender.split("@")[-1].split(".")[-2].casefold() if "@" in sender else ""
        red.learn([msg["sender"]], platform=stem in PLATFORMS)
        subject_org.append(red.learn_subject(msg["subject"]))
    for term in extra:  # extra_terms.txt: one per line; "person: Name" for a person
        if term.casefold().startswith("person:"):
            name = term.split(":", 1)[1].strip()
            red.person(name)
            for part in name.split():
                red.names.setdefault(part.casefold(), red.person(name))
        else:
            red.org(term)
    rows, threads = [], {}
    for n, msg in enumerate(msgs, 1):
        name, sender = parseaddr(msg["sender"])
        body = red.text(msg["body"])
        if coarse:
            rows.append(
                {
                    "id": f"{prefix}{n:03d}",
                    "received_at": msg["received_at"],
                    "thread": "t" + str(threads.setdefault(msg["thread_id"], len(threads) + 1)),
                    "sender_name": red.text(name),
                    "sender": red.address(sender) if sender else "",
                    "subject": red.text(msg["subject"]),
                    "body": body,
                }
            )
            continue
        stem = sender.split("@")[-1].split(".")[-2].casefold() if "@" in sender else ""
        company = subject_org[n - 1] or (
            red.company(stem) if stem and stem not in PLATFORMS and stem not in FREE_MAIL else None
        )
        if not company:
            # When subject and sender say nothing, use the first company placeholder in the redacted subject or body
            hit = re.search(r"\bCompany[A-Z]{1,2}\b", red.text(msg["subject"]) + " " + body)
            company = hit.group(0) if hit else "UnknownCo"
        rows.append(
            {
                "id": f"{prefix}{n:03d}",
                "now": msg["received_at"],
                "timezone": "America/New_York",
                "profile": PROFILE,
                "applications": [
                    {
                        "id": "A",
                        "company": company,
                        "role": guess_role(red.text(msg["subject"]), body),
                        "req_id": None,
                        "status": "applied",
                        "interview_at": None,
                        "open_tasks": [],
                    }
                ],  # fmt: skip
                "history": [],
                "processed_ids": [],
                "message": {
                    "id": f"{prefix.lower()}{n:03d}",
                    "thread_id": "t" + str(threads.setdefault(msg["thread_id"], len(threads) + 1)),
                    "received_at": msg["received_at"],
                    "sender": red.address(sender) if sender else "",
                    "subject": red.text(msg["subject"]),
                    "body": body,
                },
            }
        )
    return rows


def review(rows):
    """Capitalized words that are not ordinary English: likely names the regexes missed."""
    words = DICTIONARY
    counts = {}
    for row in rows:
        m = row["message"]
        for w in re.findall(r"\b[A-Z][\w’'-]+\b", m["subject"] + " " + m["body"]):
            if w.casefold() in words or w.casefold().rstrip("s") in words:
                continue
            if w.startswith(("Company", "Person", "Sam")) or w in ACRONYMS:
                continue
            counts[w] = counts.get(w, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--token", type=Path, required=True)
    parser.add_argument("--label", help="Gmail label ID, e.g. Label_123 (optional)")
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--query", help="Gmail search query; overrides the default")
    parser.add_argument("--out", type=Path, default=Path("~/private/job-agent-eval").expanduser())
    parser.add_argument("--prefix", default="R", help="用例编号前缀，留出集用 H")
    parser.add_argument(
        "--coarse", action="store_true", help="只做本机粗脱敏（保留公司名），写 coarse.jsonl 供云端复核"
    )
    args = parser.parse_args()
    out = private_dir(args.out)
    extra_file = out / "extra_terms.txt"
    extra = [t.strip() for t in extra_file.read_text().splitlines() if t.strip()] if extra_file.exists() else []
    rows = build(
        Gmail(args.token),
        args.query or QUERY.format(days=args.days),
        args.label,
        args.limit,
        extra,
        args.coarse,
        args.prefix,
    )
    if args.coarse:
        write(out / "coarse.jsonl", rows)
        print(f"写入 {len(rows)} 封粗脱敏邮件（保留公司名）→ {out / 'coarse.jsonl'}")
        return
    write(out / "real_inputs.jsonl", rows)
    suspects = review(rows)
    fd = os.open(out / "review.txt", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write("# 可能残留的专有名词（不在系统词典里）。需要隐藏的写进 extra_terms.txt 后重跑。\n")
        file.writelines(f"{n}\t{w}\n" for w, n in suspects)
    print(f"可疑残留词 {len(suspects)} 个 → {out / 'review.txt'}")
    print(f"写入 {len(rows)} 封脱敏邮件 → {out / 'real_inputs.jsonl'}")
    print("请先人工通读，确认没有残留的真实姓名、公司或链接。")


if __name__ == "__main__":
    main()
