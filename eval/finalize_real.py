"""把粗脱敏邮件 + 复核后的映射 合成最终的真实评测集（只在本机运行）。

输入（都在 ~/private/job-agent-eval/，权限 600）：
  coarse.jsonl        import_gmail --coarse 的输出：用户身份已在本机替换，保留公司名
  name_map.json       复核粗脱敏结果时写下的映射：公司别名/域名 → 占位符、每封的岗位、每封所属公司
  real_inputs.jsonl   旧版输入，只借用 profile / now / timezone 等结构字段
  real_gold.jsonl     已确认的标准答案，只按新占位符更新 key_quote 等文本
  real_web.jsonl      检索夹具，同步公司名

输出：覆盖 real_inputs.jsonl / real_gold.jsonl / real_web.jsonl（旧版另存 *.bak）。
任何映射里的真实名称或域名在输出中残留，脚本直接失败，不写文件。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import string
from pathlib import Path

DIR = Path(os.path.expanduser("~/private/job-agent-eval"))


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write(path: Path, rows: list[dict]) -> None:
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def placeholder(i: int) -> str:
    letters = string.ascii_uppercase
    return "Company" + (letters[i] if i < 26 else letters[i // 26 - 1] + letters[i % 26])


def build_rules(spec: dict) -> tuple[list[tuple[re.Pattern, str]], dict[str, str], list[str]]:
    """返回 (按长度降序的替换规则, 公司主名→占位符, 所有需要检查残留的真实词)。"""
    rules: list[tuple[str, str, bool]] = []
    owner_ph: dict[str, str] = {}
    banned: list[str] = []
    for i, (aliases, domains) in enumerate(spec["companies"]):
        ph = placeholder(i)
        owner_ph[aliases[0]] = ph
        for d in domains:
            rules.append((d, ph.lower() + ".example", False))
            banned.append(d)
        for a in aliases:
            rules.append((a, ph, True))
            banned.append(a)
    for src, dst in spec.get("fixed", {}).items():
        rules.append((src, dst, True))
    rules.sort(key=lambda r: len(r[0]), reverse=True)
    compiled = []
    for src, dst, word in rules:
        # 词边界只用在字母数字边上，名称以符号或特殊字母开头时也能匹配
        left = r"(?<![A-Za-z0-9])" if word and src[0].isalnum() else ""
        right = r"(?![A-Za-z0-9])" if word and src[-1].isalnum() else ""
        compiled.append((re.compile(left + re.escape(src) + right), dst))
    return compiled, owner_ph, banned


def apply(rules: list[tuple[re.Pattern, str]], text: str) -> str:
    for pattern, dst in rules:
        text = pattern.sub(dst, text)
    return text


def leaks(text: str, banned: list[str]) -> list[str]:
    hits = []
    for term in banned:
        # 3 个字符以下的别名按大小写敏感整词查，长名按不区分大小写查
        flags = 0 if len(term) <= 4 else re.IGNORECASE
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", text, flags):
            hits.append(term)
    return hits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(DIR))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    d = Path(args.dir)

    spec = json.loads((d / "name_map.json").read_text())
    coarse = {r["id"]: r for r in read(d / "coarse.jsonl")}
    old = {r["id"]: r for r in read(d / "real_inputs.jsonl")}
    gold = read(d / "real_gold.jsonl")
    web = read(d / "real_web.jsonl")
    rules, owner_ph, banned = build_rules(spec)

    inputs, old_to_new, problems = [], {}, []
    for cid in sorted(coarse):
        c, base = coarse[cid], old[cid]
        company = owner_ph[spec["owner"][cid]]
        old_to_new[cid] = (base["applications"][0]["company"], company)
        msg = dict(base["message"])
        msg.update(
            sender=apply(rules, c["sender"]),
            subject=apply(rules, c["subject"]),
            body=apply(rules, c["body"]),
        )
        row = dict(base, message=msg)
        app = dict(base["applications"][0], company=company, role=spec["roles"].get(cid, ""))
        row["applications"] = [app] + base["applications"][1:]
        blob = json.dumps(row, ensure_ascii=False)
        if hit := leaks(blob, banned):
            problems.append(f"{cid} 残留真实名称：{hit}")
        if company.lower() not in (msg["sender"] + msg["subject"] + msg["body"]).lower():
            problems.append(f"{cid} 发件人和正文里都找不到 {company}")
        inputs.append(row)

    by_id = {r["id"]: r for r in inputs}
    new_gold = []
    for g in gold:
        old_c, new_c = old_to_new[g["id"]]
        text = json.dumps(g, ensure_ascii=False)
        text = re.sub(rf"\b{old_c}\b", new_c, text)
        for src, dst in spec.get("fixed", {}).items():
            text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(src)}(?![A-Za-z0-9])", dst, text)
        g2 = json.loads(text)
        m = by_id[g["id"]]["message"]
        quote = g2.get("key_quote") or ""
        if quote and quote not in m["subject"] + "\n" + m["body"]:
            problems.append(f"{g['id']} key_quote 不在新正文里：{quote!r}")
        new_gold.append(g2)

    new_web = []
    for w in web:
        w2 = json.loads(json.dumps(w))
        w2["request"]["company"] = old_to_new[w["id"]][1]
        w2["request"]["role"] = spec["roles"].get(w["id"], w2["request"].get("role", ""))
        new_web.append(w2)

    if problems:
        raise SystemExit("未写入，发现问题：\n" + "\n".join(problems))
    print(f"OK: {len(inputs)} 封，{len(owner_ph)} 家公司占位，残留检查通过")
    if not args.dry_run:
        write(d / "real_inputs.jsonl", inputs)
        write(d / "real_gold.jsonl", new_gold)
        write(d / "real_web.jsonl", new_web)
        print("已写入（旧版另存为 *.bak）")


if __name__ == "__main__":
    main()
