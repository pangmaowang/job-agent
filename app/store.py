import json
import os
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import memory

ROOT = Path(__file__).resolve().parent.parent


def dump(x):
    return json.dumps(x, ensure_ascii=False)


def db(path=":memory:"):
    c = sqlite3.connect(path, timeout=20)
    c.row_factory = sqlite3.Row
    if path != ":memory:":
        # The page reads while the worker writes: WAL keeps them from blocking each other, and NORMAL loses no committed transaction under WAL (except on power loss)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
    c.execute("PRAGMA temp_store=MEMORY")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS applications(account TEXT,id TEXT,data TEXT,PRIMARY KEY(account,id));
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,account TEXT,mid TEXT,body TEXT,received REAL,UNIQUE(account,mid));
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,app TEXT,previous TEXT,result TEXT,meta TEXT);
    CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,event INTEGER,kind TEXT,due TEXT,state TEXT DEFAULT 'open');
    CREATE TABLE IF NOT EXISTS artifacts(id INTEGER PRIMARY KEY,event INTEGER,kind TEXT,content TEXT,edited INTEGER DEFAULT 0, UNIQUE(event,kind));
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,phase TEXT,attempts INTEGER DEFAULT 0,after REAL DEFAULT 0,error TEXT);
    CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,created REAL,docs TEXT);
    -- Only what the user confirmed by hand, see memory.py
    CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY,account TEXT NOT NULL,kind TEXT NOT NULL,scope_type TEXT NOT NULL,
        scope TEXT NOT NULL,content TEXT NOT NULL,source TEXT,created_at TEXT,last_used_at TEXT,active INTEGER DEFAULT 1);
    CREATE INDEX IF NOT EXISTS memory_active ON memory(account, active);
    -- Thread history, to-dos and the job queue rely on these indexes; without them every new mail scans whole tables
    CREATE INDEX IF NOT EXISTS messages_thread ON messages(account, json_extract(body,'$.thread_id'), received);
    CREATE INDEX IF NOT EXISTS events_app ON events(app);
    CREATE INDEX IF NOT EXISTS tasks_event ON tasks(event, state);
    CREATE INDEX IF NOT EXISTS tasks_open ON tasks(state, due);
    CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(attempts, after);
    """)
    return c


def get(c, key, default=None):
    row = c.execute("select value from settings where key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(c, key, val):
    c.execute("insert or replace into settings values(?,?)", (key, dump(val)))


def apps(c, account):
    return [json.loads(r[0]) for r in c.execute("select data from applications where account=?", (account,))]


def save_app(c, account, a):
    c.execute("insert or replace into applications values(?,?,?)", (account, a["id"], dump(a)))


def enqueue(c, account, m):
    new = c.execute(
        "insert or ignore into messages(account,mid,body,received) values(?,?,?,?)",
        (
            account,
            m["id"],
            dump(m),
            datetime.fromisoformat(m["received_at"]).timestamp(),
        ),
    )
    if new.rowcount:
        c.execute("insert into jobs(id,phase) values(?,'extract')", (new.lastrowid,))
        return new.lastrowid


def context(c, i):
    row = c.execute("select * from messages where id=?", (i,)).fetchone()
    account = row["account"]
    m = json.loads(row["body"])
    tz = os.getenv("JOB_TZ", "America/New_York")
    case = {
        "now": datetime.now(ZoneInfo(tz)).isoformat(),
        "timezone": tz,
        "profile": get(c, "profile", {}),
        "history": [],
        "processed_ids": [],
    }
    case.update(get(c, "context:" + account, {}))
    case.update(applications=apps(c, account), message=m)
    case["assignment"] = get(c, "assignment:" + str(i))
    case["override"] = get(c, "override:" + str(i))
    for a in case["applications"]:
        types = {
            str(t[0]): t[1]
            for t in c.execute(
                """select t.id,t.kind from tasks t join events e on e.id=t.event join messages m on m.id=e.id
        where m.account=? and e.app=? and t.state='open'""",
                (account, a["id"]),
            )
        }
        if types:
            a.update(open_tasks=list(types), task_types=types)
    case["history"] += [
        dict(json.loads(x[0]), matched_app=x[1])
        for x in c.execute(
            """select m.body,e.app from messages m join events e on m.id=e.id
    where m.account=? and e.app is not null and json_extract(m.body,'$.thread_id')=? and m.id!=? order by received desc limit 12""",
            (account, m["thread_id"], i),
        )
    ]
    case["memory"] = memory.recall(c, account, case)
    return account, case


def record(c, i, account, case, out, meta):
    a = next((a for a in case["applications"] if a["id"] == out["application_id"]), None)
    c.execute(
        "insert into events values(?,?,?,?,?)",
        (i, out["application_id"], a and a["status"], dump(out), dump(meta)),
    )
    if a:
        for task in out["close_tasks"]:
            c.execute("update tasks set state='closed' where id=? and state='open'", (task,))
        for t in out["tasks"]:
            due = t["due_at"] or meta["deadlines"].get(t["kind"], {}).get("date")
            c.execute(
                """insert into tasks(event,kind,due) select ?,?,? where not exists
            (select 1 from tasks t join events e on t.event=e.id join messages m on m.id=e.id
             where m.account=? and e.app=? and t.kind=? and t.due is ? and t.state='open')""",
                (i, t["kind"], due, account, a["id"], t["kind"], due),
            )
        if out["label"] != "receipt":
            a.update(
                status=out["status"],
                last_at=case["message"]["received_at"],
                open_tasks=[],
                task_types={},
            )
            if out["label"].startswith("interview") or out["label"] == "rejected":
                a.update(interview_at=out["interview_at"], reminders=[])
                if uid := case["message"].get("calendar", {}).get("uid"):
                    a["invite"] = uid  # recognises a later update or cancellation
                if out["interview_at"]:
                    stamp = datetime.fromisoformat(out["interview_at"]).astimezone(UTC)
                    a["reminders"] = [
                        (stamp - timedelta(hours=h)).astimezone(ZoneInfo(case["timezone"])).isoformat() for h in (24, 2)
                    ]
            save_app(c, account, a)
    c.execute(
        "update jobs set phase='materials',error=null,attempts=0,after=0 where id=?",
        (i,),
    )


def process(c, i, search=lambda q: [], model=None, case=None, register=False):
    from .workflow import run

    account, current = context(c, i)
    return run(c, i, account, case or current, search, model, register)


def publish(c, i, out, meta):
    """Publish the visible versions atomically. Never replace manually edited text."""
    with c:
        for art in out["materials"]:
            c.execute(
                """insert into artifacts(event,kind,content) values(?,?,?) on conflict(event,kind)
                do update set content=excluded.content where edited=0""",
                (i, art["kind"], art["text"]),
            )
        out["materials"] = [
            dict(row)
            for row in c.execute(
                "select kind,content as text from artifacts where event=? order by id",
                (i,),
            )
        ]
        c.execute("update events set result=?,meta=? where id=?", (dump(out), dump(meta), i))
        if not meta.get("failed"):
            c.execute("delete from jobs where id=?", (i,))


AGAIN = 60  # seconds until mail that found no model server is tried again


def work(c, search, model):
    from .model import Offline

    wait = "update jobs set error=?,after=? where id=?"  # the attempts stay as they are
    row = c.execute(
        """select j.* from jobs j join messages m on m.id=j.id where attempts<3 and after<=?
    order by phase='materials',received,j.id limit 1""",
        (time.time(),),
    ).fetchone()
    if not row:
        return False
    # A job that already met an absent server first asks whether it is back: starting over would repeat its web search.
    if model and row["error"] == Offline.__name__ and not model.up():
        with c:
            c.execute(wait, (Offline.__name__, time.time() + AGAIN, row["id"]))
        return True
    try:
        process(c, row["id"], search, model, register=True)
    except Offline as e:
        c.rollback()
        with c:
            c.execute(wait, (type(e).__name__, time.time() + AGAIN, row["id"]))
    except Exception as e:  # noqa: BLE001 - preserve the job on any adapter failure
        c.rollback()
        with c:
            c.execute(
                "update jobs set attempts=attempts+1,error=?,after=? where id=?",
                (type(e).__name__, time.time() + 15 * 2 ** row["attempts"], row["id"]),
            )
    return True


def seed(c, case, account):
    with c:
        i = enqueue(c, account, case["message"])
        if i:
            for a in case["applications"]:
                save_app(c, account, a)
            put(
                c,
                "context:" + account,
                {k: case[k] for k in ("timezone", "now", "profile", "processed_ids", "history")},
            )
        return i


def demo(c):
    def rows(name):
        return [json.loads(line) for line in (ROOT / "eval" / name).read_text().splitlines()]

    web = rows("web.jsonl")
    for x in rows("inputs.jsonl"):
        if x["id"] in ("J01", "J05", "J07", "J12"):
            i = seed(c, x, x["id"])
            if not i:
                # Upgrade only legacy demo material. Reuse its event, user edits and completed tasks.
                old = c.execute(
                    """select e.id from events e join messages m using(id)
                   where m.account=? and m.mid=? and json_extract(e.meta,'$.engine') is null""",
                    (x["id"], x["message"]["id"]),
                ).fetchone()
                i = old and old[0]
            if i:
                process(
                    c,
                    i,
                    lambda q: next((w["results"] for w in web if w["request"] == q), []),
                )
            with c:
                put(c, "demo_now", x["now"])
