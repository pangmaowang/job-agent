"""Single-user, loopback-only dashboard."""

import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager, closing
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    apply,
    assistant,
    board,
    dashboard,
    draft,
    ledger,
    memory,
    posting,
    public_web,
    route,
)
from .decision import DANGER, LABELS, TASKS
from .knowledge import PRIVATE, SENSITIVE
from .model import Qwen
from .services import Gmail, public_search, sync
from .store import (
    ROOT,
    apps,
    db,
    demo,
    dump,
    enqueue,
    get,
    put,
    save_app,
    work,
)

MODE = os.getenv("JOB_MODE", "demo")
DEMO = MODE == "demo"
ACCOUNT = os.getenv("GMAIL_ACCOUNT") or "manual"
PATH = ROOT / "data" / (MODE + ".sqlite")
TZ = ZoneInfo(os.getenv("JOB_TZ", "America/New_York"))
TOKEN = secrets.token_urlsafe()
TEMPLATES = Jinja2Templates(directory=ROOT / "app/templates")
ARTS = {
    "reply": "回复草稿",
    "interview_brief": "面试准备包",
    "checklist": "发送前检查",
    "project_summary": "项目摘要",
    "assessment_plan": "测评计划",
}
STATES = assistant.STATES


def clock(c):
    return datetime.fromisoformat(get(c, "demo_now")) if DEMO else datetime.now(TZ)


def stamp(value):
    if not value:
        return "—"
    if len(value) == 10:
        return value
    return datetime.fromisoformat(value).astimezone(TZ).strftime("%m/%d %H:%M")


def display(text):
    return re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", lambda m: stamp(m[0]), text)


TEMPLATES.env.filters["display"] = display
TEMPLATES.env.filters["evidence"] = lambda value: PRIVATE.sub("［私密内容见原信］", value)


def demo_search(q):
    for line in (ROOT / "eval/web.jsonl").read_text().splitlines():
        entry = json.loads(line)
        if entry["request"] == q:
            return entry["results"]
    return []


def schedule(c):
    now = clock(c)
    if get(c, "gmail") and time.time() >= get(c, "next_sync", 0):
        usual = int(os.getenv("SYNC_MINUTES", "15")) * 60
        try:
            api = Gmail(os.environ["GMAIL_TOKEN"])
            try:
                sync(
                    c,
                    api,
                    ACCOUNT,
                    os.environ["GMAIL_LABEL"],
                    int(os.getenv("LOOKBACK_DAYS", "30")),
                )
            finally:
                api.close()
            delay = usual
        except Exception as exc:  # noqa: BLE001 - keep the sync loop alive
            errors = get(c, "sync_errors", 0) + 1
            delay = min(30 * 2 ** min(errors, 10), usual)  # never gives up: a Mac is often offline for a while
            with c:
                put(c, "sync_errors", errors)
                put(c, "sync_reason", type(exc).__name__)
        with c:
            put(c, "next_sync", time.time() + delay)
    if c.execute("select 1 from jobs where attempts=0 and error is null limit 1").fetchone():
        return
    if now.strftime("%H:%M") >= os.getenv("BRIEF_TIME", "08:00") and get(c, "brief_date") != str(now.date()):
        with c:
            put(c, "brief_date", str(now.date()))
            put(
                c,
                "brief",
                [
                    dict(t)
                    for t in c.execute(
                        """select t.kind,t.due,t.event,m.body->>'$.subject' as subject from tasks t join messages m on t.event=m.id where t.state='open' order by due is null,due"""
                    )
                ],
            )


# The words come from mail, so they are passed as arguments and never become part of the script.
SHOW = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"


def notify(title, text):
    subprocess.run(["/usr/bin/osascript", "-e", SHOW, title, text], check=True, capture_output=True, timeout=10)


def remind(c, now, show=notify):
    """One notification per reminder time. After a sleep only the latest one shows, and none once the interview began."""
    for a in apps(c, ACCOUNT):
        if not a.get("interview_at") or datetime.fromisoformat(a["interview_at"]) <= now:
            continue
        passed = [r for r in a.get("reminders", []) if datetime.fromisoformat(r) <= now]
        # A new interview time brings new reminder times, so it is announced again.
        if not passed or get(c, "reminded:" + a["id"]) == passed[-1]:
            continue
        show(f"面试提醒 · {stamp(a['interview_at'])}", f"{a['company']} · {a['role']}")
        with c:
            put(c, "reminded:" + a["id"], passed[-1])


def reminder_worker(stop):
    """Its own thread, because reading mail can keep the others busy for minutes."""
    with closing(db(PATH)) as c:
        while not stop.is_set():
            try:
                remind(c, datetime.now(TZ))
            except (OSError, subprocess.SubprocessError, sqlite3.Error):
                pass  # not marked as shown, so the next round tries again
            stop.wait(30)


def discovery_worker(stop):
    with closing(db(PATH)) as c:
        while not stop.is_set():
            board.tick(c, ACCOUNT, clock(c))
            stop.wait(2)


def free_interview(q):
    from .materials import request_for

    approved = json.loads(os.getenv("PUBLIC_PAIRS", "[]"))
    if request_for(q, q["round"]) == q and [q["company"], q["role"]] in approved:
        return public_web.interview(q)
    return []


def background(stop):
    model = Qwen() if MODE == "local" else None
    if model:
        try:
            model.warm()  # oMLX loads weights lazily; pay that cost before the first email.
        except httpx.HTTPError:
            pass  # Server not up yet: the first job will load it.
    with closing(db(PATH)) as c:
        # Long-lived connection: refresh query statistics at the start and then hourly, so joins pick the right index
        c.execute("PRAGMA analysis_limit=1000")
        c.execute("PRAGMA optimize=0x10002")

        def search(q):
            if DEMO:
                return demo_search(q)
            if stop.is_set():
                return []
            if get(c, "network") and get(c, "mail_searx"):
                return free_interview(q)
            return public_search(q) if get(c, "search") else []

        tuned = time.monotonic()
        checked = 0.0
        while not stop.is_set():
            if model and time.monotonic() - checked > 30:
                with c:
                    put(c, "model_ok", model.ping())  # the page header shows ready or not connected from this
                checked = time.monotonic()
            if time.monotonic() - tuned > 3600:
                c.execute("PRAGMA optimize")
                tuned = time.monotonic()
            if not DEMO:
                schedule(c)
            if not work(c, search, model):
                stop.wait(0.7)


@asynccontextmanager
async def lifespan(app):
    PATH.parent.mkdir(mode=0o700, exist_ok=True)
    if MODE not in ("local", "demo", "rules"):
        raise ValueError("未知模式")
    if MODE == "local":
        Qwen()
    with closing(db(PATH)) as c:
        board.setup(c)
        if DEMO:
            demo(c)
    stop = threading.Event()
    worker = threading.Thread(target=background, args=(stop,), daemon=True)
    workers = [worker]
    if not DEMO:
        workers.append(threading.Thread(target=discovery_worker, args=(stop,), daemon=True))
        if sys.platform == "darwin":
            workers.append(threading.Thread(target=reminder_worker, args=(stop,), daemon=True))
    for thread in workers:
        thread.start()
    try:
        yield
    finally:
        stop.set()
        for thread in workers:
            thread.join(timeout=2)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def secure(request, call_next):
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


@app.get("/health")
def health():
    """For scripts and monitoring: mode, model connection, queued and failed counts."""
    with closing(db(PATH)) as c:
        queued, failed = c.execute("select count(*), count(error) from jobs").fetchone()
        return {
            "mode": MODE,
            "model_ok": get(c, "model_ok") if MODE == "local" else None,
            "queued": queued,
            "failed": failed,
            "last_sync": get(c, "sync"),
            "sync_error": get(c, "sync_reason") if get(c, "sync_errors") else None,
        }


@app.get("/style.css")
def style():
    return FileResponse(ROOT / "app/style.css")


@app.get("/english.js")
def english():
    return FileResponse(ROOT / "app/english.js")


@app.get("/ui.js")
def script():
    return FileResponse(ROOT / "app/ui.js")


def item(c, i):
    row = c.execute("select * from events join messages using(id) where id=?", (i,)).fetchone()
    if not row:
        raise HTTPException(404)
    d = dict(row)
    d.update(
        out=json.loads(row["result"]),
        info=json.loads(row["meta"]),
        mail=json.loads(row["body"]),
        choices=apps(c, row["account"]),
    )
    d["job"] = next((a for a in d["choices"] if a["id"] == row["app"]), {})
    d["sender_key"] = memory.sender_key(d["mail"].get("sender"))
    d["artifacts"] = c.execute("select * from artifacts where event=?", (i,)).fetchall()
    d["pending"] = c.execute("select * from jobs where id=?", (i,)).fetchone()
    d["tasks"] = c.execute("select * from tasks where event=?", (i,)).fetchall()
    d["history"] = c.execute(
        """select e.id,e.result->>'$.summary' as title from events e join messages m on e.id=m.id where m.account=? and e.app=? order by m.received desc""",
        (row["account"], row["app"]),
    ).fetchall()
    return d


def listing(c):
    """Load the home list in bulk: 2 queries instead of 5 or 6 per mail, and jobs are parsed once per account."""
    tasks, jobs = {}, {}
    for t in c.execute("select * from tasks order by id"):
        tasks.setdefault(t["event"], []).append(t)
    out = []
    for row in c.execute("select * from events join messages using(id) order by received desc,id desc"):
        if row["account"] not in jobs:
            jobs[row["account"]] = {a["id"]: a for a in apps(c, row["account"])}
        d = dict(row)
        d.update(
            out=json.loads(row["result"]),
            info=json.loads(row["meta"]),
            mail=json.loads(row["body"]),
            job=jobs[row["account"]].get(row["app"], {}),
            tasks=tasks.get(row["id"], []),
        )
        out.append(d)
    return out


@app.get("/")
@app.get("/event/{i}")
def home(request: Request, i: int = 0, view: str = "all", target: str = ""):
    with closing(db(PATH)) as c:
        now = clock(c)

        def remaining(val):
            if not val:
                return 1e12
            if len(val) == 10:
                return (datetime.fromisoformat(val).date() - now.date()).days * 24
            return (datetime.fromisoformat(val).timestamp() - now.timestamp()) / 3600

        events = listing(c)
        todo = [(e, t) for e in events for t in e["tasks"] if t["state"] == "open"]
        todo.sort(key=lambda p: remaining(p[1]["due"] or p[0]["out"]["interview_at"]))
        reviews = [e for e in events if e["out"]["review"]]
        meetings = sorted(
            [
                (a["interview_at"], a)
                for row in c.execute("select data from applications")
                if (a := json.loads(row[0])).get("interview_at") and remaining(a["interview_at"]) >= 0
            ]
        )
        errors = c.execute(
            """select j.*,m.body->>'$.subject' as subject from jobs j join messages m using(id)"""
        ).fetchall()
        problem = sum(bool(x["error"]) for x in errors) + bool(get(c, "sync_errors"))
        events.sort(
            key=lambda e: (
                not any(t["state"] == "open" for t in e["tasks"]),
                not e["out"]["review"],
            )
        )
        pending_ids = {x["id"] for x, _ in todo}
        filtered = {
            "review": reviews,
            "todo": [e for e in events if e["id"] in pending_ids],
            "all": events,
        }.get(view, events)
        if DEMO and view in ("board", "dashboard"):
            raise HTTPException(403)
        leads, registered = board.list_jobs(c, ACCOUNT)
        selected = board.job_for(c, ACCOUNT, target) if view == "board" and target else None
        versions = board.history(c, ACCOUNT, target) if selected else []
        desk = None if DEMO else assistant.Desk(c, ACCOUNT, now)
        params = {
            "dash": dashboard.build(desk) if view == "dashboard" else None,
            "doubts": desk.doubts if desk else [],
            "leads": leads,
            "selected": selected,
            "versions": versions,
            "open_rows": draft.listing(c, ACCOUNT, target) if selected else [],
            "open_problem": draft.PROBLEMS.get(request.query_params.get("open")),
            "open_at": request.query_params.get("at"),
            "writers": draft.writers(),
            "suggest": route.suggest,
            "unread": posting.PROBLEMS.get(request.query_params.get("unread")),
            "originals": c.execute(
                "select id,created from versions where account=? and kind='original' order by id desc",
                (ACCOUNT,),
            ).fetchall()
            if view == "board"
            else [],
            "contacts": board.CONTACT,
            "questions": apply.ANSWERS,
            "answers": get(c, "answers", {}),
            "had": apply.stamp(get(c, "answers", {})),
            "ready": apply.ready(c, PATH) if view == "board" else None,
            "pair": get(c, "pair"),
            "config": get(c, "discovery", board.DEFAULT),
            "network": get(c, "network"),
            "mail_searx": get(c, "mail_searx"),
            "scan": get(c, "scan", {}),
            "pending_research": get(c, "research"),
            "research_error": get(c, "research_error"),
            "timeline": [e for e in events if e["app"] == target and e["account"] == ACCOUNT] if selected else [],
            "token": TOKEN,
            "mode": MODE,
            "demo": DEMO,
            "view": view,
            "events": filtered,
            "entry": item(c, i) if i else None,
            "reviews": reviews,
            "todo": todo,
            "soon": sum(0 <= remaining(t["due"]) <= 48 for _, t in todo),
            "meetings": meetings,
            "problem": problem,
            "errors": errors,
            "now": now,
            "stamp": stamp,
            "remaining": remaining,
            "zone": str(TZ),
            "labels": LABELS,
            "news": dict(LABELS, rejected="拒信"),
            "tasks": TASKS,
            "arts": ARTS,
            "memories": memory.listing(c, ACCOUNT),
            "memory_kinds": memory.KINDS,
            "fixable": {k: v for k, v in LABELS.items() if k not in ("duplicate", "suspicious")},
            "states": STATES,
            "profile": get(c, "profile", {}),
            "gmail": get(c, "gmail"),
            "search": get(c, "search"),
            "synced": get(c, "sync"),
            "sync_error": get(c, "sync_reason") if get(c, "sync_errors") else None,
            "roles": registered,
            "brief": get(c, "brief"),
            "brief_date": get(c, "brief_date"),
            "model_ok": get(c, "model_ok", True),
        }
        return TEMPLATES.TemplateResponse(request=request, name="page.html", context=params)


@app.post("/board/{op}")
async def board_action(op: str, request: Request):
    from starlette.concurrency import run_in_threadpool

    f = await request.form()
    if DEMO or f.get("token") != TOKEN:
        raise HTTPException(403)
    if op == "resume":
        file = f.get("file")
        data = await file.read(apply.LIMIT + 1) if hasattr(file, "read") else b""
        try:
            with closing(db(PATH)) as c, c:
                apply.save_resume(c, PATH, file.filename if data else "", data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return RedirectResponse("/?view=board", 303)

    def execute():
        if op.startswith("open-"):
            return open_question(op.removeprefix("open-"), f)
        model = Qwen() if MODE == "local" and op in ("draft", "link") else None
        try:
            with closing(db(PATH)) as c, c:
                return board.operate(c, ACCOUNT, clock(c), op, f, model)
        finally:
            if model:
                model.client.close()

    try:
        target = await run_in_threadpool(execute)
    except posting.LinkError as exc:
        back = f.get("target", "")
        return RedirectResponse(f"/?view=board&unread={exc}" + ("&target=" + back if back.isalnum() else ""), 303)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return RedirectResponse("/?view=board" + ("&target=" + target if target else ""), 303)


def name_kinds(target, wait=0):
    """Have the local model name the kind of new open questions. A server that is off leaves them unnamed."""
    if MODE != "local":
        return

    def run():
        model = Qwen()
        try:
            route.tag(lambda: closing(db(PATH)), model, ACCOUNT, target)
        except httpx.HTTPError:
            pass
        finally:
            model.client.close()

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(wait)  # the model may be busy with mail; the page does not wait for that


def open_question(op, f):
    """The database is not held while the other side writes."""
    target = f.get("target", "")
    with closing(db(PATH)) as c:
        job = board.job_for(c, ACCOUNT, target)
        if not job:
            raise ValueError("找不到该岗位")
        if op == "add":
            with c:
                draft.add(c, ACCOUNT, target, [{"q": f.get("q", "")}])
            name_kinds(target, wait=4)
            return target + "#open"
        with c:
            row = draft.save(c, ACCOUNT, target, f)
        place = f"#open-{row['id']}"
        try:
            if op == "delete":
                with c:
                    c.execute("delete from open_questions where id=?", (row["id"],))
                return target + "#open"
            if op == "draft":
                found = draft.writers()
                # With two writers the user names one by the button they click. Nothing is sent on a guess.
                by = f.get("by") or (next(iter(found)) if len(found) == 1 else "")
                result = draft.write(draft.prepare(c, job, row), by)
                with c:
                    draft.drafted(c, draft.find(c, ACCOUNT, target, row["id"]), result)
            elif op == "confirm":
                with c:
                    draft.confirm(c, row, f.getlist("keep"))
            elif op != "save":
                raise ValueError("未知操作")
        except draft.Failed as exc:
            return f"{target}&open={exc}&at={row['id']}{place}"
        return target + place


def paired(c, request):
    """Only the user's own extension. A web page cannot send this header across sites."""
    key, given = get(c, "pair"), request.headers.get("x-job-agent-key", "")
    if DEMO or not key or not secrets.compare_digest(given.encode(), key.encode()):
        raise HTTPException(403, "配对码不对")


async def received(request, keep):
    """A small JSON body from the paired extension, handed to `keep`."""
    with closing(db(PATH)) as c, c:
        paired(c, request)
        try:
            body = b""
            async for part in request.stream():
                body += part
                if len(body) > 500_000:
                    raise ValueError("内容太多")
            data = json.loads(body)
            return keep(c, data if isinstance(data, dict) else {})
        except ValueError as exc:  # also broken JSON
            raise HTTPException(400, str(exc)) from exc


@app.post("/extension/answers")
async def extension_answers(request: Request):
    """Answers the user typed on a form and chose to keep."""
    return await received(request, lambda c, data: {"saved": apply.learn(c, data.get("items"))})


@app.post("/extension/questions")
async def extension_questions(request: Request):
    """Open questions the user picked on a form, for the job this page belongs to."""

    def keep(c, data):
        job, _ = apply.job_at(c, ACCOUNT, str(data.get("url") or ""))
        if not job:
            raise ValueError("这个岗位不在工作台里。请先在工作台粘贴它的链接")
        notice = draft.forbids(data.get("ai") or [])
        target.append(job["id"])
        return {"saved": draft.add(c, ACCOUNT, job["id"], data.get("items"), notice), "forbids": notice}

    target = []
    out = await received(request, keep)
    name_kinds(*target)
    return out


@app.get("/extension/pack")
def extension_pack(request: Request, url: str = ""):
    with closing(db(PATH)) as c:
        paired(c, request)
        try:
            return apply.pack(c, ACCOUNT, PATH, url)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.get("/draft/{version}")
def download_draft(version: int):
    with closing(db(PATH)) as c:
        row = c.execute(
            "select kind,body from versions where id=? and account=?",
            (version, ACCOUNT),
        ).fetchone()
    if DEMO or not row or row["kind"] not in ("letter", "resume", "original"):
        raise HTTPException(404)
    return Response(
        row["body"],
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{row["kind"]}-{version}.txt"'},
    )


@app.post("/ask/warm")
def warm_up(token: str = Form(""), lang: str = Form("")):
    """The user clicked into the question box. Failing here is fine: the question itself will tell."""
    if MODE != "local" or token != TOKEN:
        raise HTTPException(403)
    model = Qwen()
    try:
        assistant.warm(model, lang == "en")
    except httpx.HTTPError:
        pass
    finally:
        model.client.close()
    return {}


@app.post("/ask")
async def ask(request: Request):
    """Read-only questions. The connection used here cannot write."""
    from starlette.concurrency import run_in_threadpool

    f = await request.form()
    if MODE != "local" or f.get("token") != TOKEN:
        raise HTTPException(403)
    question = f.get("ask", "").strip()
    if not 1 <= len(question) <= 500:
        raise HTTPException(400, "问题应为 1–500 字")
    try:
        history = [(str(q)[:500], str(a)[:1500]) for q, a in json.loads(f.get("history") or "[]")[-2:]]
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, "对话记录无效") from exc

    def execute():
        model = Qwen()
        try:
            with closing(assistant.reader(PATH)) as c:
                return assistant.answer(model, c, ACCOUNT, datetime.now(TZ), question, history)
        finally:
            model.client.close()

    try:
        return await run_in_threadpool(execute)
    except httpx.HTTPError as exc:
        raise HTTPException(503, "模型没有响应，请确认已运行 make up") from exc


@app.post("/action/{op}")
async def action(op: str, request: Request):
    f = await request.form()
    if f.get("token") != TOKEN:
        raise HTTPException(403)
    try:
        i = int(f.get("id", 0))
    except (ValueError, TypeError):
        raise HTTPException(400, "无效编号") from None
    url = "/event/" + str(i) if i else "/"
    with closing(db(PATH)) as c, c:
        if op == "complete":
            c.execute(
                "update tasks set state='done' where id=? and state='open'",
                (int(f["task"]),),
            )
        elif op == "edit":
            c.execute(
                "update artifacts set content=?,edited=1 where id=? and event=?",
                (f["content"], int(f["art"]), i),
            )
        elif op == "regen":
            item(c, i)
            c.execute("insert or ignore into jobs(id,phase) values(?,'materials')", (i,))
        elif op == "retry":
            c.execute("update jobs set attempts=0,after=0,error=null where id=?", (i,))
            url = "/"
        elif op == "resolve":
            d = item(c, i)
            doubtful = d["out"]["label"] == "suspicious"
            label = f.get("label") if doubtful else None
            if not d["out"]["application_id"] and (label or not doubtful):
                chosen = next((a for a in d["choices"] if a["id"] == f.get("chosen")), None)
                near = d["info"].get("maybe") or {}
                if f.get("chosen") == "new" and near.get("role") and not label:
                    known = next((a for a in d["choices"] if a["id"] in near["apps"]), None)
                    if known:  # another job at the same company, named by this mail
                        chosen = ledger.entry(known["company"], near["role"])
                        save_app(c, d["account"], chosen)
                if not chosen and label != "irrelevant":
                    raise HTTPException(400, "请选择岗位")
                if label:
                    if label not in LABELS or label in ("duplicate", "suspicious"):
                        raise HTTPException(400, "类别无效")
                    if DANGER.search(d["mail"]["subject"] + "\n" + d["mail"]["body"]):
                        raise HTTPException(400, "来信含可疑指令，不能改类别")
                    put(c, "override:" + str(i), label)
                if chosen:
                    put(c, "assignment:" + str(i), chosen["id"])
                if not DEMO:
                    source = f"邮件 {i} 的手动确认"
                    try:
                        if chosen and "remember" in f and d["sender_key"]:
                            memory.remember(
                                c, d["account"], "sender", "sender", d["sender_key"],
                                chosen["company"], source,
                            )  # fmt: skip
                        if chosen and f.get("note", "").strip():
                            memory.remember(
                                c, d["account"], "judgement", "company",
                                chosen["company"], f["note"], source,
                            )  # fmt: skip
                    except ValueError as exc:
                        raise HTTPException(400, str(exc)) from exc
                c.execute("delete from events where id=?", (i,))
                c.execute("insert or replace into jobs(id,phase) values(?,'extract')", (i,))
                url = "/"
            else:
                d["out"]["review"] = False
                c.execute("update events set result=? where id=?", (dump(d["out"]), i))
        elif DEMO:
            raise HTTPException(403)
        elif op in ("memory_add", "memory_on", "memory_off", "memory_delete"):
            try:
                if op == "memory_add":
                    company = f.get("company", "").strip()
                    if f.get("kind") not in ("judgement", "preference"):
                        raise ValueError("记忆类型无效")
                    memory.remember(
                        c, ACCOUNT, f["kind"], "company" if company else "global",
                        company, f.get("content"), "设置页手动添加",
                    )  # fmt: skip
                elif op == "memory_delete":
                    memory.forget(c, ACCOUNT, int(f.get("memory", 0)))
                else:
                    memory.switch(c, ACCOUNT, int(f.get("memory", 0)), op == "memory_on")
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        elif op == "job":
            a = {k: f[k].strip() for k in ("company", "role", "req_id")}
            if not all(a.values()) or any(
                j["req_id"] == a["req_id"] and j["company"] == a["company"] for j in apps(c, ACCOUNT)
            ):
                raise HTTPException(400, "岗位重复或信息不全")
            save_app(
                c,
                ACCOUNT,
                dict(
                    a,
                    description=f.get("description", "").strip(),
                    id=uuid4().hex,
                    status="applied",
                    interview_at=None,
                    open_tasks=[],
                ),
            )
        elif op == "description":
            role = next((a for a in apps(c, ACCOUNT) if a["id"] == f.get("role_id")), None)
            if not role:
                raise HTTPException(404)
            role["description"] = f.get("description", "").strip()
            save_app(c, ACCOUNT, role)
        elif op == "import":
            mid = uuid4().hex
            try:
                with_date = (
                    datetime.fromisoformat(f["received"]).replace(tzinfo=TZ) if f.get("received") else datetime.now(TZ)
                )
            except ValueError:
                raise HTTPException(400, "收件时间无效") from None
            enqueue(
                c,
                ACCOUNT,
                {
                    "id": mid,
                    "thread_id": mid,
                    "received_at": with_date.isoformat(),
                    "sender": f["sender"],
                    "subject": f["subject"],
                    "body": f["body"],
                },
            )
        elif op == "profile":
            facts = [s.strip() for s in f["facts"].splitlines() if s.strip()]
            if any(len(s) > 400 or SENSITIVE.search(s) or PRIVATE.search(s) or DANGER.search(s) for s in facts):
                raise HTTPException(
                    400,
                    "项目事实应每行不超过 400 字，请移除联系方式、链接、薪资或敏感信息。",
                )
            put(
                c,
                "profile",
                dict(
                    facts=facts,
                    **{k: f.get(k, "").strip() for k in board.CONTACT},
                    resume_available="resume" in f,
                    **{
                        k: f[k].strip()
                        for k in (
                            "availability",
                            "salary",
                            "work_authorization",
                            "portfolio_url",
                        )
                    },
                ),
            )
        elif op == "settings":
            if "gmail" in f and not all(os.getenv(k) for k in ("GMAIL_TOKEN", "GMAIL_ACCOUNT", "GMAIL_LABEL")):
                raise HTTPException(400, "请先配置 Gmail 凭证、账号与标签")
            put(c, "gmail", "gmail" in f)
            put(c, "search", "search" in f)
            put(c, "next_sync", 0)
            put(c, "sync_errors", 0)
        elif op == "sync" and get(c, "gmail"):
            put(c, "next_sync", 0)
            put(c, "sync_errors", 0)
        else:
            raise HTTPException(400)
    return RedirectResponse(url, 303)


@app.get("/export/{i}")
def export(i: int):
    with closing(db(PATH)) as c:
        d = item(c, i)
    lines = ["# " + d["mail"]["subject"], d["out"]["summary"]]
    for art in d["artifacts"]:
        lines += ["## " + ARTS[art["kind"]], art["content"]]
    for source in d["info"]["sources"]:
        lines.append(f"[{source['id']}] {source['title']} · {source['url']}")
    return Response(
        "\n\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="job-agent-{i}.md"'},
    )
