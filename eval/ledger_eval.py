"""Can the local model name the employer and job in real, redacted mail? Needs make up.

.venv/bin/python eval/ledger_eval.py [real | holdout]      Everything stays on this Mac.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.ledger import PROGRESS, identify, key
from app.model import Qwen

which = sys.argv[1] if len(sys.argv) > 1 else "real"
base = Path("~/private/job-agent-eval").expanduser() / ("" if which == "real" else which)


def rows(kind):
    return [json.loads(x) for x in (base / f"{which}_{kind}.jsonl").read_text().splitlines()]


model, count, start = Qwen(), Counter(), time.monotonic()
for case, gold in zip(rows("inputs"), rows("gold"), strict=True):
    if gold["label"] not in PROGRESS:
        continue
    job, found = case["applications"][0], identify(model, case["message"])
    company = key(found["company"]) == key(job["company"])
    role = key(found["role"]) == key(job["role"])
    count.update(total=1, company=company, role=role)
    if not (company and role):
        print(case["id"], "want", (job["company"], job["role"]), "got", tuple(found.values()))
print(dict(count), f"{time.monotonic() - start:.0f}s")
