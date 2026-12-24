"""Tool-calling test for the local model. Every tool is fake: calls are recorded, never executed.

make tool-eval                                  # the harness we ship, development questions
python eval/toolcall.py --harness base --set made-up postings --think
python eval/toolcall.py --set sealed --repeat 2 # only at the start and end of tuning
"""

import argparse
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx
import posting_cases
import tool_cases
from toolworld import SETS, World, grade

ROUNDS = 7  # model turns allowed per question


def problem(name, args, tools):
    """Why a call is malformed, or None. Checks the shape only, not whether it is wise."""
    specs = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    if name not in specs:
        return f"unknown tool {name}"
    if not isinstance(args, dict):
        return "arguments are not a JSON object"
    spec = specs[name]
    for key in spec["required"]:
        if key not in args:
            return f"missing argument {key}"
    for key, value in args.items():
        if key not in spec["properties"]:
            return f"unknown argument {key}"
        if not isinstance(value, str):
            return f"argument {key} is not a string"
        choices = spec["properties"][key].get("enum")
        if choices and value not in choices:
            return f"argument {key} must be one of {choices}"
        if key.endswith("_date") and not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            return f"argument {key} must be YYYY-MM-DD"
    return None


class Model:
    """One chat turn against the local server, with token counts."""

    def __init__(self, client, url, name):
        self.client, self.url, self.name = client, url, name
        self.output = self.turns = 0

    def chat(self, messages, tools=None, think=0, limit=1024, **more):
        payload = {
            "model": self.name,
            "temperature": 0,
            "max_tokens": limit + think,
            "chat_template_kwargs": {"enable_thinking": bool(think)},
            "messages": messages,
            **more,
        }
        if tools:
            payload["tools"] = tools
        if think:
            payload["thinking_budget"] = think
        reply = self.client.post(self.url + "/chat/completions", json=payload)
        reply.raise_for_status()
        data = reply.json()
        self.turns += 1
        self.output += data.get("usage", {}).get("completion_tokens", 0)
        return data["choices"][0]["message"]


def base(model, world, ask, think):
    """The plain loop: native tool calls, tools as given, no help from code."""
    tools = posting_cases.TOOLS if world.has_postings else tool_cases.TOOLS
    system = tool_cases.SYSTEM.replace(f"Monday {tool_cases.TODAY}", f"{world.today:%A} {world.today}")
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": ask},
    ]
    notes = []
    for _ in range(ROUNDS):
        message = model.chat(messages, tools, think)
        wanted = message.get("tool_calls") or []
        if not wanted:
            return message.get("content") or "", notes
        messages.append(
            {
                "role": "assistant",
                "content": message.get("content") or "",
                "tool_calls": wanted,
            }
        )
        for item in wanted:
            name, raw = item["function"]["name"], item["function"]["arguments"]
            try:
                args = json.loads(raw or "{}") if isinstance(raw, str) else raw
            except ValueError:
                args = raw
            wrong = problem(name, args, tools)
            if wrong:
                notes.append("malformed: " + wrong)
            result = {"error": wrong} if wrong else world.run(name, args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": item["id"],
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    return None, notes


def play(model, case, harness, think):
    world = World(case)
    model.output = model.turns = 0
    started = time.perf_counter()
    answer, notes = harness(model, world, case["ask"], think)
    return {
        "id": case["id"],
        "group": case["group"],
        "ask": case["ask"],
        "calls": world.log,
        "notes": notes,
        "answer": answer,
        "turns": model.turns,
        "output_tokens": model.output,
        "seconds": round(time.perf_counter() - started, 2),
        "failed": grade(case, world.log, answer),
    }


def summary(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(not r["failed"])
    unwanted = [r["id"] for r in rows if any("unwanted write" in f for f in r["failed"])]
    return {
        "passed": sum(not r["failed"] for r in rows),
        "total": len(rows),
        "groups": {g: f"{sum(v)}/{len(v)}" for g, v in groups.items()},
        "unwanted_writes": unwanted,
        "failed": [r["id"] for r in rows if r["failed"]],
        "seconds": round(sum(r["seconds"] for r in rows), 1),
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "turns": sum(r["turns"] for r in rows),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("only", nargs="*", help="question ids")
    parser.add_argument("--set", nargs="+", default=["made-up", "postings"], choices=SETS)
    parser.add_argument("--harness", default="base")
    parser.add_argument("--think", type=int, nargs="?", const=512, default=0)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--label", default="")
    a = parser.parse_args()
    url = os.getenv("OMLX_URL", "http://127.0.0.1:8000/v1")
    if httpx.URL(url).host not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("only a local model server is allowed")
    if a.harness == "base":
        harness = base
    else:
        import harness as ours

        harness = ours.build(a.harness)
    name = a.label or a.harness + (f"-think{a.think}" if a.think else "")
    with httpx.Client(timeout=180, trust_env=False) as client:
        model = Model(client, url, os.getenv("OMLX_MODEL", "mlx-works/Qwen3.5-9B-oQ4e-mtp"))
        for which in a.set:
            for turn in range(a.repeat):
                out = Path("reports") / f"tools-{datetime.now():%Y%m%d-%H%M%S}-{which}-{name}"
                out.mkdir(parents=True)
                rows = []
                for case in SETS[which]:
                    if a.only and case["id"] not in a.only:
                        continue
                    row = play(model, case, harness, a.think)
                    rows.append(row)
                    with (out / "results.jsonl").open("a") as f:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    if row["failed"]:
                        print(
                            f"  FAIL {row['id']} {'; '.join(row['failed'])[:230]}",
                            flush=True,
                        )
                if not rows:
                    out.rmdir()
                    continue
                score = summary(rows)
                (out / "score.json").write_text(json.dumps(score, indent=1))
                print(f"{which} {name} run {turn + 1}: {json.dumps(score)}", flush=True)


if __name__ == "__main__":
    main()
