"""Serial LangGraph orchestration. Private data stays in the per-run context."""

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from . import ledger, memory, store
from .decision import decide, match_app
from .generation import InvalidPlan, coaching, writing
from .knowledge import retrieve
from .materials import generate, request_for, sources
from .model import Offline


class State(TypedDict):
    route: str


@dataclass
class Run:
    db: sqlite3.Connection
    event: int
    account: str
    case: dict
    search: Callable
    model: object
    out: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)
    context: dict = field(default_factory=dict)
    plan: list = field(default_factory=list)
    writer: dict | None = None
    coach: dict | None = None
    register: bool = False  # the evaluations run without it

    def step(self, name, detail):
        self.meta.setdefault("steps", []).append({"name": name, "detail": detail})

    def remembered(self, items):
        """Show which of the user's notes were used, and when they last were."""
        if items:
            seen = self.meta.setdefault("memory", [])
            seen += [r for r in items if r["id"] not in {s["id"] for s in seen}]
            with self.db:
                memory.touch(self.db, [r["id"] for r in items])

    def next(self):
        return {"route": self.plan.pop(0) if self.plan else "publish"}


def load(state: State, runtime: Runtime[Run]):
    run = runtime.context
    row = run.db.execute("select result,meta from events where id=?", (run.event,)).fetchone()
    if not row:
        return {"route": "analyze"}
    run.out, run.meta = map(json.loads, row)
    run.meta["steps"] = [s for s in run.meta.get("steps", []) if s["name"] in {"岗位管理", "邮件分析", "投递登记"}]
    run.step("恢复事件", "使用已保存的岗位和任务")
    return {"route": "supervise"}


def enroll(run, replay):
    """Link mail that matched no application, adding one if needed; note the interview place."""
    job, new, found = ledger.link(run.case, run.out, run.model)
    if not job and found and (near := ledger.maybe(run.case["applications"], found)):
        run.meta["maybe"] = near
    if job:
        apps = [a for a in run.case["applications"] if a["id"] != job["id"]]
        run.case.update(applications=[*apps, job], assignment=job["id"])
        with run.db:
            store.save_app(run.db, run.account, job)
            store.put(run.db, "assignment:" + str(run.event), job["id"])
        run.out, run.meta = decide(run.case, replay)
        run.step("投递登记", "从邮件新增一条投递" if new else "按公司和岗位归到已有投递")
    if run.out["interview_at"]:
        a = next(a for a in run.case["applications"] if a["id"] == run.out["application_id"])
        where = ledger.place(run.model, run.case["message"])
        if where or run.out["label"] != "interview_rescheduled":
            a["interview_place"] = where


def analyze(state: State, runtime: Runtime[Run]):
    run = runtime.context
    model = ledger.Replay(run.model) if run.model and run.register else run.model
    run.out, run.meta = decide(run.case, model)
    if run.model and run.register:
        enroll(run, model)
    known = run.case.get("memory", {})
    used = list(known.get("judgement", [])) if run.model else []
    if run.out["application_id"] and "sender" in known:
        m = run.case["message"]
        if not match_app(dict(run.case, memory={}), m["subject"] + "\n" + m["body"]):
            used.append(known["sender"])
    run.remembered(used)
    if run.out["label"] in ("duplicate", "irrelevant"):
        with run.db:
            run.db.execute("delete from jobs where id=?", (run.event,))
        return {"route": "stop"}
    run.step("邮件分析", "本地提取与校验" if run.model else "离线规则")
    return {"route": "commit"}


def commit(state: State, runtime: Runtime[Run]):
    run = runtime.context
    run.step(
        "岗位管理",
        "已记录事件和任务" if run.out["application_id"] else "等待本人核对，岗位未变更",
    )
    with run.db:
        store.record(run.db, run.event, run.account, run.case, run.out, run.meta)
    return {"route": "supervise"}


def supervise(state: State, runtime: Runtime[Run]):
    run = runtime.context
    run.meta["failed_before"] = bool(run.meta.get("failed"))
    run.meta.update(
        failed=[],
        material_errors={},
        sources=[],
        engine="LangGraph",
        mode="本地 Qwen" if run.model else "离线规则",
    )
    tasks = {t["kind"] for t in run.out["tasks"]}
    if run.out["application_id"] and tasks:
        run.plan.append("retrieve")
        if run.out["label"] in (
            "interview_invite",
            "interview_confirmed",
            "interview_rescheduled",
        ):
            run.plan.append("research")
        if tasks & {
            "send_materials",
            "answer_questions",
            "provide_availability",
            "clarify_time",
        }:
            run.plan.append("write")
        if tasks & {"prepare_interview", "complete_assessment"}:
            run.plan.append("coach")
        run.plan.append("assemble")
    return run.next()


def knowledge(state: State, runtime: Runtime[Run]):
    run = runtime.context
    run.context = retrieve(run.case, run.out)
    # Use exact input equality before resuming a completed local generation.
    if run.model and run.meta.get("failed_before") and run.meta.get("resume_context") == run.context:
        run.writer = run.meta.get("resume_writer")
        run.coach = run.meta.get("resume_coach")
    for key in ("resume_context", "resume_writer", "resume_coach", "failed_before"):
        run.meta.pop(key, None)
    run.step(
        "本地资料",
        f"候选经历 {len(run.context['facts'])} 条 · 岗位要求 {len(run.context['requirements'])} 条",
    )
    return run.next()


def research(state: State, runtime: Runtime[Run]):
    run = runtime.context
    job = next(
        (a for a in store.apps(run.db, run.account) if a["id"] == run.out["application_id"]),
        None,
    )
    q = request_for(job, run.out["round"])
    if not q or job["status"] in ("rejected", "waiting"):
        run.step("面经检索", "已跳过")
        return run.next()
    key = store.dump(q)
    cached = run.db.execute(
        "select docs from cache where key=? and created>?",
        (key, time.time() - 7 * 86400),
    ).fetchone()
    try:
        raw = json.loads(cached[0]) if cached else run.search(q)
        docs = list(sources(q, raw, run.case["now"]))[:5]
        run.meta["sources"] = docs
        if not cached and docs:
            with run.db:
                run.db.execute(
                    "insert or replace into cache values(?,?,?)",
                    (key, time.time(), store.dump(docs)),
                )
        run.step("面经检索", ("复用缓存" if cached else "可用来源") + f" {len(docs)} 条")
    except Exception:  # noqa: BLE001 - a provider failure must not drop the invitation
        run.step("面经检索", "检索失败，使用通用练习")
        run.meta["failed"].append("search")
    return run.next()


def write(state: State, runtime: Runtime[Run]):
    run = runtime.context
    if run.writer:
        run.step("回复撰写", "复用本次已验证的写作方案")
        return run.next()
    if run.model:
        try:
            run.writer = writing(run.model, run.context)
            run.remembered(run.case.get("memory", {}).get("preference", []))
        except Exception as exc:  # noqa: BLE001 - preserve the other branch and retry
            run.meta["failed"].append("write")
            run.meta["material_errors"]["write"] = exc.reason if isinstance(exc, InvalidPlan) else type(exc).__name__
    run.step(
        "回复撰写",
        "本地模型选材与组织" if run.writer else "已降级为模板" if run.model else "资料模板",
    )
    return run.next()


def coach(state: State, runtime: Runtime[Run]):
    run = runtime.context
    if run.coach and run.meta.get("resume_sources") == run.meta["sources"]:
        run.step("练习辅导", "复用本次已验证的练习")
        return run.next()
    run.coach = None
    if run.model:
        try:
            run.coach = coaching(run.model, run.context, run.meta["sources"])
        except Exception as exc:  # noqa: BLE001 - preserve the other branch and retry
            run.meta["failed"].append("coach")
            run.meta["material_errors"]["coach"] = exc.reason if isinstance(exc, InvalidPlan) else type(exc).__name__
    run.step(
        "练习辅导",
        "本地模型生成" if run.coach else "已降级为模板" if run.model else "分轮次模板",
    )
    return run.next()


def assemble(state: State, runtime: Runtime[Run]):
    run = runtime.context
    generate(run.case, run.out, run.meta, run.context, run.writer, run.coach)
    run.step("材料整理", f"{len(run.out['materials'])} 份 · 待本人确认")
    return run.next()


def publish(state: State, runtime: Runtime[Run]):
    run = runtime.context
    run.meta.pop("resume_sources", None)
    if run.meta["failed"] and (run.writer or run.coach):
        run.meta.update(
            resume_context=run.context,
            resume_writer=run.writer,
            resume_coach=run.coach,
            resume_sources=run.meta["sources"],
        )
    store.publish(run.db, run.event, run.out, run.meta)
    return {"route": "stop"}


def build():
    graph = StateGraph(State, context_schema=Run)
    nodes = {
        "load": load,
        "analyze": analyze,
        "commit": commit,
        "supervise": supervise,
        "retrieve": knowledge,
        "research": research,
        "write": write,
        "coach": coach,
        "assemble": assemble,
        "publish": publish,
    }
    graph.add_edge(START, "load")
    edges = {
        "load": ["analyze", "supervise"],
        "analyze": ["commit", "stop"],
        "commit": ["supervise"],
        "supervise": ["retrieve", "publish"],
        "retrieve": ["research", "write", "coach", "assemble"],
        "research": ["write", "coach", "assemble"],
        "write": ["coach", "assemble"],
        "coach": ["assemble"],
        "assemble": ["publish"],
        "publish": ["stop"],
    }
    for key, fn in nodes.items():
        graph.add_node(key, fn)
        graph.add_conditional_edges(
            key,
            lambda state: state["route"],
            {r: END if r == "stop" else r for r in edges[key]},
        )
    return graph.compile()


GRAPH = build()


def run(c, i, account, case, search, model, register=False):
    job = Run(c, i, account, case, search, model, register=register)
    with tracing_context(enabled=False):
        GRAPH.invoke({"route": "load"}, context=job)
    if Offline.__name__ in job.meta.get("material_errors", {}).values():
        raise Offline("model server")
    if "search" in job.meta.get("failed", []):
        raise TimeoutError("检索失败")
    if job.meta.get("failed"):
        raise RuntimeError("材料生成失败")
    return job.out
