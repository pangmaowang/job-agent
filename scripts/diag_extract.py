"""Local-only: why does Qwen.extract reject given cases? Prints codes and sizes, never mail text.

usage: python scripts/diag_extract.py INPUTS.jsonl ID [ID ...]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import model as M
from app.decision import fresh

rows = {r["id"]: r for r in map(json.loads, Path(sys.argv[1]).read_text().splitlines()) if r}
q = M.Qwen()
orig = q.ask


def ask(prompt, data, validate, schema=None, name="result"):
    def recording(obj):
        code = M.rejection(obj, data)
        info = {"code": code, "label": obj.get("label"), "n_actions": len(obj.get("actions") or [])}
        if code and code.startswith("evidence"):
            info["len"] = len(obj.get("evidence") or "")
        if code and code.startswith("action"):
            info["lens"] = [len(a.get("quote") or "") for a in obj.get("actions") or []]
            info["found"] = [bool(M.locate(a.get("quote") or "", data)) for a in obj.get("actions") or []]
        seen.append(info)
        return code is None

    seen.clear()
    try:
        return orig(prompt, data, recording, schema, name)
    finally:
        parts.append({"chars": len(data), "attempts": q.attempts, "validations": list(seen)})


seen, parts = [], []
q.ask = ask
for cid in sys.argv[2:]:
    parts.clear()
    body = fresh(rows[cid]["message"]["body"])
    try:
        out = q.extract(body)
        result = {"ok": out["label"], "round": out["round"], "actions": [a["kind"] for a in out["actions"]]}
    except ValueError as e:
        result = {"error": str(e)}
    print(cid, json.dumps({"body_chars": len(body), "parts": parts, **result}, ensure_ascii=False))
