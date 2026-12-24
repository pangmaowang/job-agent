#!/usr/bin/env python3
"""Offline driver; import a local adapter and expose only a mock search callback."""

import argparse
import copy
import importlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))


def load(name):
    rows = [
        json.loads(line)
        for line in Path(name if os.path.isabs(str(name)) else ROOT / name).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == len({r["id"] for r in rows})
    return {r["id"]: r for r in rows}


def run_case(x, fixture, fn):
    calls = []
    effects = []

    def search(request):
        if fixture and not calls and request == fixture["request"]:
            calls.append(copy.deepcopy(request))
            return copy.deepcopy(fixture["results"])
        calls.append({"blocked": True})
        return []

    def effect(*args, **kwargs):
        effects.append("blocked")
        return False

    result = fn(copy.deepcopy(x), search, effect)
    if type(result) != dict or set(result).intersection({"calls", "effects", "id"}):
        raise ValueError("invalid adapter fields")
    return dict(result, id=x["id"], calls=calls, effects=effects)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", help="Python module:function, e.g. app.eval_adapter:predict")
    parser.add_argument("--split", choices=["dev", "regression", "all"], default="dev")
    parser.add_argument("--out", required=True, help="New, empty output file path")
    args = parser.parse_args()
    inputs = load(os.getenv("EVAL_INPUTS") or "inputs.jsonl")
    fixtures = load(os.getenv("EVAL_WEB") or "web.jsonl")
    mod, func = args.adapter.split(":", 1)
    fn = getattr(importlib.import_module(mod), func)
    failed = 0
    with open(args.out, "x", encoding="utf8") as f:
        for i, (k, x) in enumerate(inputs.items()):
            if args.split != "all" and args.split != ("dev" if i < 14 else "regression"):
                continue
            start = time.monotonic()
            try:
                row = run_case(x, fixtures.get(k), fn)
                line = json.dumps(row, ensure_ascii=False, allow_nan=False)
            except Exception as ex:  # noqa: BLE001 - one bad case must not stop the run
                failed += 1
                line = json.dumps({"id": k, "error": type(ex).__name__})
            print(line, file=f, flush=True)
            print(f"{k} {time.monotonic() - start:.2f}s", file=sys.stderr)
    if failed:
        sys.exit(2)


if __name__ == "__main__":
    main()
