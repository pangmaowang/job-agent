"""Build the holdout inputs from coarsely redacted mail plus the reviewed mapping. Runs only on this machine.

Unlike finalize_real.py there are no older inputs, so every row is built from a fixed template.
The gold is written separately to holdout_gold.draft.jsonl and renamed once confirmed.

Input (~/private/job-agent-eval/holdout/, mode 600): coarse.jsonl, name_map.json
Output: holdout_inputs.jsonl (search fixtures are drafted together with the gold)
If any real name or domain from the mapping is left in the output, the script fails and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from app.decision import match_app
from eval.finalize_real import apply, build_rules, leaks, read, write

DIR = Path(os.path.expanduser("~/private/job-agent-eval/holdout"))
TEMPLATE = Path(os.path.expanduser("~/private/job-agent-eval/real_inputs.jsonl"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(DIR))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    d = Path(args.dir)

    spec = json.loads((d / "name_map.json").read_text())
    coarse = read(d / "coarse.jsonl")
    base = read(TEMPLATE)[0]
    rules, owner_ph, banned = build_rules(spec)
    # A line break may split a name: loosen the whitespace before replacing, and check for leftover first names too
    people = [
        (re.compile(r"\s+".join(map(re.escape, k.split()))), v) for k, v in spec.get("fixed", {}).items() if " " in k
    ]
    rules = people + rules
    banned += [k.split()[0] for k in spec.get("fixed", {}) if " " in k]

    gold_path = d / "holdout_gold.jsonl"
    gold = {g["id"]: g for g in read(gold_path)} if gold_path.exists() else {}
    inputs, problems, warnings = [], [], []
    for c in sorted(coarse, key=lambda r: r["id"]):
        cid = c["id"]
        name = spec["owner"].get(cid)
        company = owner_ph[name] if name else "CompanyUnknown"
        msg = {
            "id": cid.lower(),
            "thread_id": c["thread"],
            "received_at": c["received_at"],
            "sender": apply(rules, c["sender"]),
            "subject": apply(rules, c["subject"]),
            "body": apply(rules, c["body"]),
        }
        app = dict(base["applications"][0], company=company, role=spec["roles"].get(cid, ""))
        row = dict(base, id=cid, now=c["received_at"], applications=[app], history=[], processed_ids=[], message=msg)
        blob = json.dumps(row, ensure_ascii=False)
        if hit := leaks(blob, banned):
            problems.append(f"{cid} 残留真实名称：{hit}")
        expect = gold.get(cid, {}).get("application_id")
        if not name and expect:
            # With no known company the row gets an empty job, yet the gold expects a match, so no model could pass.
            problems.append(f"{cid} 没有公司归属，但标准答案要求匹配岗位 {expect}")
        if name and gold:
            found = match_app(row, msg["subject"] + "\n" + msg["body"])
            if (found or {}).get("id") != expect:
                warnings.append(
                    f"{cid} 标准答案要求岗位 {expect}，按主题和正文确定性匹配得到 {(found or {}).get('id')}"
                )
        inputs.append(row)

    for w in warnings:
        print("提醒：", w)
    if problems:
        raise SystemExit("未写入，发现问题：\n" + "\n".join(problems))
    print(f"OK: {len(inputs)} 封，{len(owner_ph)} 家公司占位，残留检查通过")
    if not args.dry_run:
        write(d / "holdout_inputs.jsonl", inputs)
        print("已写入")


if __name__ == "__main__":
    main()
