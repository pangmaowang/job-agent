"""Combine coarsely redacted mail and the reviewed mapping into the final real-mail set. Runs only on this machine.

Input (all in ~/private/job-agent-eval/, mode 600):
  coarse.jsonl        output of import_gmail --coarse: the user's identity is already replaced, company names are kept
  name_map.json       mapping written while reviewing it: company alias or domain to placeholder, job and company of each mail
  real_inputs.jsonl   older inputs, used only for fields such as profile, now and timezone
  real_gold.jsonl     confirmed gold; only text such as key_quote is updated to the new placeholders
  real_web.jsonl      search fixtures, with company names kept in step

Output: overwrites real_inputs.jsonl, real_gold.jsonl and real_web.jsonl (older versions are saved as *.bak).
If any real name or domain from the mapping is left in the output, the script fails and writes nothing.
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
    """(replacement rules, longest first; company name to placeholder; every real word to check for leftovers)."""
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
        # Word boundaries only beside letters and digits, so names that start with a symbol or special letter still match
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
        # Aliases of up to 3 characters are matched as whole words with case, longer names without case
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
