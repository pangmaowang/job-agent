"""Small, local sparse retrieval over confirmed facts, never retrieved web text."""

import math
import re
from collections import Counter
from datetime import datetime

from .decision import DANGER, fresh, match_app

PRIVATE = re.compile(
    r"https?://\S+|www\.\S+|\S+@\S+|(?:token|secret|password)\s*[=:]\s*\S+|\+?\d[\d ()-]{8,}\d",
    re.IGNORECASE,
)
SENSITIVE = re.compile(
    r"salary|compensation|work authorization|citizenship|work permit|visa status|薪资|薪酬|年薪|国籍|签证|工作许可|身份号码",
    re.IGNORECASE,
)
STOP = {
    "the",
    "a",
    "and",
    "in",
    "to",
    "your",
    "you",
    "for",
    "of",
    "my",
    "have",
    "or",
    "an",
    "on",
    "is",
    "we",
    "please",
    "our",
    "with",
    "at",
    "will",
    "by",
    "are",
    "this",
    "that",
    "from",
    "as",
    "it",
    "i",
}
ALIASES = {
    "backend": (
        "后端",
        "api",
        "server",
        "service",
        "microservices",
        "服务端",
        "django",
        "fastapi",
    ),
    "frontend": (
        "前端",
        "react",
        "vue",
        "angular",
        "web",
        "界面",
        "javascript",
        "typescript",
    ),
    "data": ("数据", "sql", "spark", "etl", "warehouse", "pipeline"),
    "scale": (
        "scalability",
        "扩展",
        "吞吐",
        "distributed",
        "并发",
        "distributed systems",
    ),
    "leadership": (
        "mentor",
        "led",
        "协调",
        "协作",
        "团队",
        "conflict",
        "跨组",
        "behavioral",
    ),
}


def terms(text):
    words = set(re.findall(r"[a-z][a-z0-9+#]*", text.lower())) - STOP
    for token in re.findall(r"[一-龥]+", text):
        words.update(token[i : i + 2] for i in range(len(token) - 1))
    for key, group in ALIASES.items():
        if words.intersection(group):
            words.add(key)
    return words


def ranked(lines, query):
    """Cosine similarity with inverse document frequencies, stable on ties."""
    unique = list(dict.fromkeys(v.strip() for v in lines if v.strip() and not DANGER.search(v)))
    vocab = [terms(s) for s in unique]
    freq = Counter(t for row in vocab for t in row)
    weight = {t: (1 + math.log((len(unique) + 1) / (n + 1))) ** 2 for t, n in freq.items()}
    q = terms(query)

    def score(i):
        total = sum(weight[t] for t in vocab[i])
        return sum(weight[t] for t in vocab[i] & q) / math.sqrt(total or 1)

    return [unique[i] for i in sorted(range(len(unique)), key=score, reverse=True)]


def retrieve(case, out):
    job = next(a for a in case["applications"] if a["id"] == out["application_id"])
    m = case["message"]

    def clean(s):
        v = PRIVATE.sub(" ", s)
        if job.get("req_id"):
            v = re.sub(re.escape(job["req_id"]), " ", v, flags=re.IGNORECASE)
        return " ".join(v.split())

    # The current body has already been extracted in full. Use just its evidence here.
    role = clean(job["role"])
    evidence = clean(out["evidence"])
    query = " ".join([role, evidence, out["round"] or "", clean(fresh(m["body"]))])
    descriptions = ranked(job.get("description", "").splitlines(), query)
    jd = [clean(line) for line in descriptions if len(line) <= 400][:3]
    history = []
    for row in case.get("history", []):
        if (
            not m.get("thread_id")
            or row.get("thread_id") != m["thread_id"]
            or not m.get("sender")
            or row.get("sender") != m["sender"]
        ):
            continue
        if datetime.fromisoformat(row["received_at"]) >= datetime.fromisoformat(m["received_at"]):
            continue
        old = fresh(row["body"])
        if DANGER.search(old):
            continue
        linked = row.get("matched_app")
        if not linked:
            match = match_app(dict(case, history=[], assignment=None), row["subject"] + " " + old)
            linked = match and match["id"]
        if linked == job["id"]:
            history.append(clean(old))
    history = ranked(history, query)[:2]
    # Old mail can inform topic ranking but cannot supply facts, answers or deadlines.
    candidates = case["profile"].get("facts", [])
    facts = ranked(
        [
            v
            for v in candidates
            if len(v) <= 400 and not SENSITIVE.search(v) and not PRIVATE.search(v) and clean(v) == v.strip()
        ],
        query + " " + " ".join(jd + history),
    )

    def filtered(s):
        return " ".join(part for part in re.split(r"(?<=[。.!?])\s*", s) if not SENSITIVE.search(part))

    preferences = [r["content"] for r in case.get("memory", {}).get("preference", [])]
    return {
        **({"preferences": preferences} if preferences else {}),
        "role": filtered(role),
        "requirements": [filtered(x) for x in jd if filtered(x)],
        "evidence": filtered(evidence),
        "history_count": len(history),
        "facts": {f"F{i}": f for i, f in enumerate(facts[:5], 1)},
        "round": out["round"],
        "tasks": [a["kind"] for a in out["tasks"]],
    }
