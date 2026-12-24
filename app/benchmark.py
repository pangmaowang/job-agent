"""Opt-in Mac benchmark. Requires a local tokenizer.json matching the loaded model."""

import argparse
import json
import os
import platform
import re
import subprocess
import time
from datetime import datetime
from uuid import uuid4

import httpx

from .model import Qwen
from .store import ROOT


def metrics(pid):
    def run(*args):
        return subprocess.check_output(args, text=True, timeout=10).strip()

    swap = run("sysctl", "-n", "vm.swapusage")
    return {
        "rss_kib": int(run("ps", "-o", "rss=", "-p", str(pid))),
        "pressure": int(run("sysctl", "-n", "kern.memorystatus_vm_pressure_level")),
        "swap_mib": float(re.search(r"used =\s*([0-9.]+)M", swap)[1]),
    }


def thread(tok, target):
    first = "Initial invitation: August 5, 2027 at 9 AM PT."
    middle = "第一次改期，改为 2027 年 8 月 9 日上午 10 点（太平洋时间）。"
    last = "Final correction: August 12, 2027 at 1 PM PT."
    filler = "Please check the shared agenda. 本轮为技术交流，请备好纸笔。\n"
    ids = tok.encode(filler, add_special_tokens=False).ids
    pad = tok.decode((ids * (target // len(ids) + 1))[: (target - 256) // 2])
    return f"{uuid4().hex}\n{first}\n{pad}\n{middle}\n{pad}\n{last}", last


def measure(q, tok, text, evidence):
    prompt = "Extract the effective appointment as JSON with keys date (YYYY-MM-DD), time (HH:MM PT, 24h), evidence (full exact line of the last correction)."
    payload = {
        "model": q.name,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": text},
        ],
        "temperature": 0,
        "max_tokens": 256,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": False},
        # Same JSON mode as the app; without it the model may wrap output in ``` fences.
        "response_format": {"type": "json_object"},
    }
    start = time.perf_counter()
    first = None
    content = ""
    usage = {}
    with httpx.stream(
        "POST",
        q.url + "/chat/completions",
        json=payload,
        headers=q.headers,
        timeout=600,
        trust_env=False,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            record = json.loads(line[5:])
            if record.get("usage"):
                usage = record["usage"]
            for choice in record.get("choices", []):
                delta = choice.get("delta", {}).get("content")
                if delta:
                    first = first or time.perf_counter()
                    content += delta
    end = time.perf_counter()
    if not first:
        raise ValueError("empty stream")
    tokens = usage.get("completion_tokens") or len(tok.encode(content, add_special_tokens=False).ids)
    try:
        correct = json.loads(content) == {
            "date": "2027-08-12",
            "time": "13:00 PT",
            "evidence": evidence,
        }
    except ValueError:
        correct = False
    return {
        "prompt_tokens": usage.get("prompt_tokens"),
        "ttft": first - start,
        "seconds": end - start,
        "tokens_per_second": (tokens - 1) / max(0.0001, end - first),
        "correct": correct,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tokenizer")
    parser.add_argument("pid", type=int)
    parser.add_argument("--size", choices=[8192, 16384, 32768, 65536, 129024], type=int, required=True)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if platform.system() != "Darwin":
        raise SystemExit("需要 macOS")
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(args.tokenizer)
    q = Qwen()
    path = ROOT / "reports" / ("bench-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".jsonl")
    with path.open("x") as f:
        rows = []
        for run in range(max(args.runs, 5)):
            text, quote = thread(tok, args.size)
            for cache in ("new_prefix", "repeated_prefix"):
                row = {
                    "size": args.size,
                    "run": run,
                    "model": q.name,
                    "cache": cache,
                    "mtp": os.getenv("MTP"),
                    "revision": os.getenv("MODEL_REVISION"),
                    "kv": os.getenv("KV_PRECISION"),
                }
                before = metrics(args.pid)
                try:
                    row.update(measure(q, tok, text, quote))
                except (httpx.HTTPError, ValueError) as exc:
                    row["error"] = type(exc).__name__
                after = metrics(args.pid)
                row.update(
                    before=before,
                    after=after,
                    swap_delta=after["swap_mib"] - before["swap_mib"],
                )
                rows.append(row)
                print(json.dumps(row), file=f, flush=True)
                if after["pressure"] > 1:
                    raise SystemExit("内存压力升高，已停止本档。记录见 " + str(path))
        if any("error" in row for row in rows):
            raise SystemExit("未通过，详情见 " + str(path))
        slowest = min(r["tokens_per_second"] for r in rows)
        print(
            path,
            "最低 token/s",
            slowest,
            "最大首字耗时",
            max(r["ttft"] for r in rows),
            "最长总耗时",
            max(r["seconds"] for r in rows),
        )
        if slowest < 30 or not all(r["correct"] for r in rows):
            raise SystemExit("速度或事实核对未达标")


if __name__ == "__main__":
    main()
