"""What the user prepared for application forms, and what the Chrome extension may read.

Every answer was written by the user. Nothing here is produced by the model, and nothing
here submits anything: the extension fills a page and the user presses the button.
"""

import base64
import hashlib
import json
import os
import re
import secrets
from pathlib import Path

from . import board, draft
from . import public_web as web
from .store import apps, get, put

LIMIT = 5_000_000  # bytes of resume
MORE = 200  # custom answers
YES_NO = (("yes", "是"), ("no", "否"))
ANSWERS = {
    "authorized": ("在美国有合法工作许可", YES_NO),
    "sponsorship": ("现在或将来需要签证担保", YES_NO),
    "citizen": ("是美国公民或永久居民", YES_NO),
    "onsite": ("愿意到招聘方的办公室上班", YES_NO),
    "relocate": ("愿意搬家", YES_NO),
    "country": ("居住国家（英文，如 United States）", None),
    "state": ("居住州（英文，如 New York）", None),
    "city": ("居住城市（英文，带州名，如 New York, New York）", None),
    "salary": ("期望薪资", None),
    "start": ("最早入职时间", None),
    "source": ("从哪里得知职位（如 LinkedIn）", None),
    "preferred": ("常用名（英文，只写名）", None),
    "legalFirst": ("法定名（与证件一致）", None),
    "legalLast": ("法定姓（与证件一致）", None),
    "legalFull": ("法定全名（与证件完全一致，含中间名）", None),
    "employer": ("目前的公司（没有就写最近一家）", None),
    "title": ("目前的职位（没有就写最近的）", None),
    "school": ("学校（英文全称）", None),
    "degree": ("学位（如 Master's Degree）", None),
    "discipline": ("专业（如 Computer Science）", None),
    "years": ("相关工作年限（数字，只用来筛选）", None),
}
NO_SPONSOR = re.compile(
    r"(?:\bnot\b|\bunable\b|\bcannot\b|n't\b|\bno\b|\bwithout\b).{0,60}sponsor|sponsor.{0,60}(?:\bnot\b|\bunavailable\b)",
    re.IGNORECASE,
)
CITIZEN = re.compile(r"\bcitizens?(?:hip)?\b|permanent resident|\bU\.?S\.? persons?\b|美国公民|永久居民", re.IGNORECASE)
CLEARANCE = re.compile(r"security clearance", re.IGNORECASE)
YEARS = re.compile(r"\b(\d{1,2})\s*(?:\+|(?:-|–|to)\s*\d{1,2}\+?)?\s*(?:years|yrs)\b", re.IGNORECASE)


def flags(job, answers):
    """Why this job may not suit the user. Only compares; the user still decides."""
    out = []
    lines = (job.get("description") or "").splitlines()
    limits = [s for s in lines if s.startswith("限制：")]
    if answers.get("sponsorship") == "yes" and any(NO_SPONSOR.search(s) for s in limits):
        out.append("可能不提供签证担保")
    if answers.get("citizen") == "no":
        if any(CITIZEN.search(s) for s in limits):
            out.append("可能只收美国公民或永久居民")
        if any(CLEARANCE.search(s) for s in limits):
            out.append("需要安全许可")
    asked = [int(n) for s in lines if not s.startswith("加分：") for n in YEARS.findall(s) if int(n) <= 20]
    mine = str(answers.get("years") or "")
    if asked and mine.isdigit() and max(asked) > int(mine):
        out.append(f"要求 {max(asked)} 年经验，你填的是 {mine} 年")
    return out


# Not learned from a page: the right answer depends on the job.
NOT_LEARNED = {"onsite", "relocate", "salary", "start", "years"}


def plain(q):
    """Same question, whatever the case, spacing or required mark. "C++" and "C#" stay apart."""
    return " ".join(q.replace("*", " ").casefold().split())


def stamp(answers):
    """Changes whenever the answers do, so a page opened earlier cannot undo what came later."""
    return hashlib.sha256(json.dumps(answers, sort_keys=True).encode()).hexdigest()[:16]


def learn(c, items):
    """Keep answers the user typed on a form and ticked in the extension. All of them or none."""
    if not isinstance(items, list) or not items:
        raise ValueError("没有要保存的答案")
    out = dict(get(c, "answers", {}))
    more, count = [list(x) for x in out.get("more", [])], 0
    for x in items:
        key, q, a = (x.get(k) for k in ("key", "q", "a")) if isinstance(x, dict) else (None, None, None)
        if not isinstance(a, str) or not a.strip() or "\n" in a:
            raise ValueError("答案无效")
        a = a.strip()
        if key is not None:
            if key not in ANSWERS or key in NOT_LEARNED:
                raise ValueError("这一项不能记住")
            choices = ANSWERS[key][1]
            if len(a) > 200 or (choices and a not in dict(choices)):
                raise ValueError(ANSWERS[key][0] + "：内容无效")
            if not out.get(key):  # what the user prepared stays
                out[key] = a
                count += 1
            continue
        if not isinstance(q, str) or not q.strip() or len(q) > 400 or len(a) > 2000 or "=>" in q or "\n" in q:
            raise ValueError("问题无效")
        q = q.strip()
        same = [r for r in more if plain(r[0]) == plain(q)]
        if same:
            same[0][:] = [q, a]
        else:
            more.append([q, a])
        count += 1
    if len(more) > MORE:
        raise ValueError(f"最多保存 {MORE} 条自定义答案，请先在「申请资料」里删掉一些")
    put(c, "answers", dict(out, more=more))
    return count


def save_answers(c, f):
    if f.get("had") and f["had"] != stamp(get(c, "answers", {})):
        raise ValueError("答案在别处更新过。请返回并刷新页面，再修改一次")
    out = {}
    for k, (title, choices) in ANSWERS.items():
        value = " ".join(f.get(k, "").split())
        if len(value) > 200 or (choices and value and value not in dict(choices)):
            raise ValueError(title + "：内容无效")
        if k == "years" and value and not re.fullmatch(r"\d{1,2}", value):
            raise ValueError("工作年限请填数字")
        out[k] = value
    more = []
    for line in f.get("more", "").splitlines():
        if line.strip():
            q, mark, a = (s.strip() for s in line.partition("=>"))
            if not mark or not q or not a or len(q) > 400 or len(a) > 2000:
                raise ValueError("自定义答案每行写成：问题 => 答案")
            more.append([q, a])
    if len(more) > MORE:
        raise ValueError(f"最多保存 {MORE} 条自定义答案")
    put(c, "answers", dict(out, more=more))


def resume_path(db):
    return Path(db).with_suffix(".resume.pdf")


def save_resume(c, db, name, data):
    if not data.startswith(b"%PDF-") or len(data) > LIMIT:
        raise ValueError("请上传不超过 5MB 的 PDF 简历")
    path = resume_path(db)
    fresh = db.with_suffix(".resume.new")
    fresh.unlink(missing_ok=True)
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    fresh.replace(path)
    stem = re.sub(r"[^\w .()-]", "_", name.rsplit("/", 1)[-1])[-80:].strip(" .") or "resume.pdf"
    put(c, "resume_name", stem if stem.lower().endswith(".pdf") else stem + ".pdf")


def pair(c, new=False):
    """The code the user types into the extension once. Without it nothing is handed out."""
    if new or not get(c, "pair"):
        put(c, "pair", secrets.token_urlsafe(18))
    return get(c, "pair")


def ready(c, db):
    profile, answers = get(c, "profile", {}), get(c, "answers", {})
    return {
        "contact": bool(profile.get("email") and (profile.get("fullName") or profile.get("firstName"))),
        "resume": get(c, "resume_name") if resume_path(db).exists() else None,
        "answered": sum(bool(answers.get(k)) for k in ANSWERS),
        "total": len(ANSWERS),
    }


def letter(c, account, target):
    """The newest cover letter, only if the user saved it and no blank is left in it."""
    row = c.execute(
        "select body,edited from versions where account=? and target=? and kind='letter' order by id desc limit 1",
        (account, target),
    ).fetchone()
    return row["body"] if row and row["edited"] and not re.search(r"\[[A-Z][A-Z ]+", row["body"]) else None


def job_at(c, account, url):
    """The job this application page belongs to, if it is on the workbench, and what the address says."""
    known = web.posting(url)
    if not known:
        raise ValueError("只支持 Greenhouse 和 Ashby 的职位页")
    leads, registered = board.list_jobs(c, account)
    job = next((j for j in [*registered, *leads] if j.get("url") == known[0]), None)
    return job or next((j for j in registered if j.get("req_id") == known[2]), None), known


def pack(c, account, db, url):
    """Everything one application page may be given. Raises ValueError for other pages."""
    job, known = job_at(c, account, url)
    profile, answers = get(c, "profile", {}), get(c, "answers", {})
    path = resume_path(db)
    name = get(c, "resume_name")
    return {
        "contact": {k: profile[k] for k in board.CONTACT if profile.get(k)},
        "answers": {k: answers[k] for k in ANSWERS if answers.get(k) and k != "years"},
        "more": answers.get("more", []),
        "resume": {"name": name, "data": base64.b64encode(path.read_bytes()).decode()}
        if name and path.exists()
        else None,
        "letter": letter(c, account, job["id"]) if job else None,
        "target": job["id"] if job else None,
        "own": draft.confirmed(c, account, job["id"]) if job else [],
        "job": {
            "company": job["company"],
            "role": job["role"],
            "applied": "status" in job,
            "flags": flags(job, answers),
        }
        if job
        else None,
        "applied_here": sorted({a["role"] or "岗位未写明" for a in apps(c, account)
                                if board.word(a["company"]) == board.word(job["company"] if job else known[1])}),
    }  # fmt: skip
