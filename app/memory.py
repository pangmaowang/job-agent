"""Small memory of what the user confirmed. Nothing here is ever learned from mail text.

sender      a sender's domain (or address) belongs to a company; written on assignment
judgement   a note for the classifier, typed by the user
preference  a note for the reply writer, typed by the user

Memory is advice: it never skips the injection filter or the checks in decision.py.
"""

import re
from datetime import UTC, datetime
from email.utils import parseaddr

from .decision import DANGER, match_app
from .knowledge import PRIVATE, SENSITIVE

KINDS = {"sender": "发件人归属", "judgement": "判断提示", "preference": "回复偏好"}
LIMIT = 120
# Many employers send from these, so the domain alone says nothing about the company.
SHARED = re.compile(
    r"(?:^|\.)(?:(?:my)?workday(?:jobs)?|greenhouse(?:-mail)?|lever|ashbyhq|icims|smartrecruiters"
    r"|jobvite|successfactors|taleo|oraclecloud|workable(?:mail)?|bamboohr|breezy|recruitee"
    r"|teamtailor(?:-mail)?|personio|linkedin|indeed(?:email)?|glassdoor|ziprecruiter|joinhandshake"
    r"|google|gmail|googlemail|outlook|hotmail|live|yahoo|icloud|proton(?:mail)?|qq|163|126|foxmail"
    r"|calendly|goodtime|codesignal|hackerrank(?:mail)?|hackerrankforwork|karat)\.[a-z.]+$"
)
GENERIC = re.compile(
    r"^(?:no-?_?reply|do-?_?not-?_?reply|notifications?|jobs?|careers?|hr|recruiting|recruitment"
    r"|talent|hiring|support|info|hello|mail(?:er)?|team|admin|postmaster)(?:[+._-].*)?$"
)


def sender_key(sender):
    """What to remember a sender by: its domain, its address on a shared platform, or None."""
    address = parseaddr(sender or "")[1].lower()
    local, _, host = address.rpartition("@")
    if not local or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
        return None
    if SHARED.search(host):
        return None if GENERIC.match(local) else address
    return host


def remember(c, account, kind, scope_type, scope, content, source):
    """Store one confirmed item. A newer item replaces the active one of the same scope."""
    content, scope = " ".join((content or "").split()), (scope or "").strip()
    if kind not in KINDS or scope_type not in ("global", "company", "sender"):
        raise ValueError("记忆类型无效")
    if (kind == "sender") != (scope_type == "sender") or bool(scope) == (scope_type == "global"):
        raise ValueError("记忆范围无效")
    if not content or len(content) > LIMIT:
        raise ValueError(f"记忆内容应为 1–{LIMIT} 字")
    if kind != "sender" and any(p.search(content) for p in (DANGER, PRIVATE, SENSITIVE)):
        raise ValueError("记忆里请勿包含链接、联系方式、薪资、密码或指令类内容")
    c.execute(
        "update memory set active=0 where account=? and kind=? and scope_type=? and scope=?",
        (account, kind, scope_type, scope),
    )
    c.execute(
        """insert into memory(account,kind,scope_type,scope,content,source,created_at)
        values(?,?,?,?,?,?,?)""",
        (account, kind, scope_type, scope, content, source, datetime.now(UTC).isoformat()),
    )


def switch(c, account, ident, active):
    row = c.execute("select * from memory where id=? and account=?", (ident, account)).fetchone()
    if not row:
        raise ValueError("记忆不存在")
    if active:
        c.execute(
            "update memory set active=0 where account=? and kind=? and scope_type=? and scope=?",
            (account, row["kind"], row["scope_type"], row["scope"]),
        )
    c.execute("update memory set active=? where id=?", (int(active), ident))


def forget(c, account, ident):
    c.execute("delete from memory where id=? and account=?", (ident, account))


def listing(c, account):
    return c.execute("select * from memory where account=? order by active desc, id desc", (account,)).fetchall()


def recall(c, account, case):
    """Active items that apply to this message, at most two notes per kind."""
    rows = c.execute(
        "select id,kind,scope_type,scope,content from memory where account=? and active=1",
        (account,),
    ).fetchall()
    if not rows:
        return {}
    found = {}
    if key := sender_key(case["message"].get("sender")):
        # careers.acme.com also matches a remembered acme.com.
        keys = [key] if "@" in key else [key.split(".", n)[-1] for n in range(key.count("."))]
        by_key = {r["scope"]: dict(r) for r in rows if r["kind"] == "sender"}
        if hit := next((by_key[k] for k in keys if k in by_key), None):
            found["sender"] = hit
    m = case["message"]
    job = match_app(dict(case, memory=found), m["subject"] + "\n" + m["body"])
    company = job["company"] if job else found.get("sender", {}).get("content")
    for kind in ("judgement", "preference"):
        notes = [
            dict(r)
            for r in rows
            if r["kind"] == kind and (r["scope_type"] == "global" or (company and r["scope"] == company))
        ]
        if notes:
            # The company note comes last, next to the data it is about.
            found[kind] = sorted(notes, key=lambda r: r["scope_type"] != "global")
    return found


def touch(c, ids):
    c.executemany(
        "update memory set last_used_at=? where id=?",
        [(datetime.now(UTC).isoformat(), i) for i in ids],
    )
