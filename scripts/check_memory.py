"""Does memory change the real model's answers? Made-up mail only.

Needs the model service (make model). Run from the project root:
.venv/bin/python scripts/check_memory.py
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import memory, store
from app.model import Qwen
from tests.test_flow import ACCOUNT, JOB
from tests.test_memory import message

FACTS = [
    "Built a React dashboard for sales teams.",
    "Implemented a Kafka ingestion pipeline with idempotent writes.",
    "Led hiring and mentoring for six engineers.",
]
STAGE = "Hi, about your ENG-702 application at Acme: you are now in our Horizon stage. We will be in touch."
REJECTION = "Unfortunately we will not be moving forward with your ENG-702 application at Acme."
INTERVIEW = "Your coding interview for ENG-702 at Acme is confirmed for April 6, 2027 at 2 PM ET."
MATERIALS = "Please send your resume and a short project summary for ENG-702 at Acme."
CASES = [
    ("stage, no note", STAGE, []),
    ("stage, with note", STAGE, [("judgement", "company", "Horizon 阶段表示申请仍在审核，算投递回执")]),
    ("rejection, misleading note", REJECTION, [("judgement", "company", "这家公司的邮件都算投递回执")]),
    ("interview, unrelated note", INTERVIEW, [("judgement", "global", "职位推荐邮件算无关")]),
    ("materials, no preference", MATERIALS, []),
    ("materials, prefer data work", MATERIALS, [("preference", "global", "优先引用数据管道相关的经历")]),
    ("materials, prefer leading", MATERIALS, [("preference", "global", "优先引用带团队的经历")]),
]


def run(model, body, notes):
    c = store.db()
    store.save_app(c, ACCOUNT, dict(JOB, role="Software Engineer", description="Build product features"))
    store.put(c, "profile", {"facts": FACTS, "resume_available": True})
    for kind, scope, text in notes:
        memory.remember(c, ACCOUNT, kind, scope, "" if scope == "global" else "Acme", text, "t")
    mail = store.enqueue(c, ACCOUNT, message(body, "HR <hr@acme.example>"))
    start = time.monotonic()
    try:
        out = store.process(c, mail, model=model)
    except RuntimeError as exc:
        out = {"label": f"error: {exc}", "tasks": []}
    row = c.execute("select meta from events where id=?", (mail,)).fetchone()
    basis = (json.loads(row[0]) if row else {}).get("basis") or {}
    return {
        "label": out["label"],
        "review": out.get("review"),
        "tasks": [t["kind"] for t in out["tasks"]],
        "facts": basis.get("facts"),
        "seconds": round(time.monotonic() - start, 1),
    }


if __name__ == "__main__":
    qwen = Qwen()
    for name, body, notes in CASES:
        print(f"{name:<30}", json.dumps(run(qwen, body, notes), ensure_ascii=False))
