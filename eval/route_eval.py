"""How well the router names 40 real application questions. Needs the local model.

.venv/bin/python eval/route_eval.py dev|sealed
"""

import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from route_cases import DEV, SEALED

from app import draft
from app.model import Qwen
from app.route import TABLE, kind


def main(cases):
    model, start = Qwen(), time.monotonic()
    got = [kind(model, q) for _, q in cases]
    spent = time.monotonic() - start
    want = [k for k, _ in cases]
    for w, g, (_, q) in zip(want, got, cases, strict=True):
        if w != g:
            print(f"{'WRONG PLACE' if TABLE[w] != TABLE[g] else 'wrong kind '} want {w}, got {g}: {q}")
    right = Counter(w for w, g in zip(want, got, strict=True) if w == g)
    print(
        "kind right:", sum(right.values()), "of", len(cases), {k: f"{right[k]}/{n}" for k, n in Counter(want).items()}
    )
    place = [TABLE[k] for k in want]
    for name, answers in {
        "router": [TABLE[g] for g in got],
        "rules in use before": ["you" if draft.PERSONAL.search(q) else "large" for _, q in cases],
        "always local": ["local"] * len(cases),
        "always large": ["large"] * len(cases),
    }.items():
        print(f"{name}: right place {sum(a == b for a, b in zip(place, answers, strict=True))}/{len(cases)}")
    print(f"{spent:.1f}s, {spent / len(cases):.2f}s each")


if __name__ == "__main__":
    main({"dev": DEV, "sealed": SEALED}[sys.argv[1]])
