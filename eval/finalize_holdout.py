"""从粗脱敏邮件 + 复核后的映射 新建留出评测集的输入（只在本机运行）。

和 finalize_real.py 的区别：留出集没有旧版输入，所以按固定模板新建每一行；
标准答案另写在 holdout_gold.draft.jsonl，确认后改名。

输入（~/private/job-agent-eval/holdout/，权限 600）：coarse.jsonl、name_map.json
输出：holdout_inputs.jsonl（检索夹具随标准答案一起起草）
任何映射里的真实名称或域名在输出中残留，脚本直接失败，不写文件。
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
    # 人名可能被换行拆开，先把空白放宽再替换，并把每个人名的首词也列入残留检查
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
            # 公司不明时生成的是空壳岗位，标准答案却要求匹配上它，任何模型都答不对。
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
