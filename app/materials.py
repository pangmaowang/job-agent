import re
from datetime import date
from urllib.parse import urlsplit

from .decision import DANGER, fresh
from .generation import practice_text

PRACTICE = {
    "system_design": """① 设计通知 API，先估峰值吞吐，再定义幂等键、限流与状态码。
② 下游超时怎么办？画出队列、消费者与死信路径，解释退避重试和重复投递。
③ 如何定位积压？比较延迟分位数与消费速率，讨论分片和扩容取舍。
反问：团队如何衡量可用性与成本？""",
    "coding": """① 合并重叠区间，说明排序复杂度，测试空数组和端点相接。
② 实现 LRU 缓存，用哈希表与双向链表推演更新和淘汰。
③ 如何排查异步竞态？构造乱序响应，验证取消与错误处理。
反问：代码评审最关注哪些可靠性问题？""",
    "recruiter": """① 为什么申请？用岗位职责连接个人动机和经验。
② 为什么考虑离职？讲清下一步目标，避免评价前雇主。
③ 介绍代表性项目，分清个人贡献与团队产出，未确认的信息留空。
反问：岗位的首季度目标和后续流程是什么？""",
    "behavioral": """采用 STAR：情境、任务、行动、结果。只使用本人确认的事实。
① 如何处理利益相关方冲突？说明分歧、替代方案和决策依据。
② 一次失败后如何改进？说清个人责任与复盘措施。
③ 如何在时间不足时取舍？解释风险、沟通和可验证结果。
反问：团队如何解决跨组优先级分歧？""",
}


def public_role(value):
    """Allow short job titles with comma-separated teams or a parenthetical specialty."""
    if not isinstance(value, str) or not 2 <= len(value) <= 64:
        return False
    if not re.fullmatch(r"[A-Za-z一-鿿][A-Za-z一-鿿 +#,()-]+", value):
        return False
    if DANGER.search(value) or re.search(
        r"\b(?:private|token|secret|bearer|key|phone|email|http|https|www|site|filetype)\b|私有|令牌|邮箱|电话",
        value,
        re.IGNORECASE,
    ):
        return False
    # Reject malformed or nested groups. No search operator, ID, or URL syntax.
    if ("(" in value or ")" in value) and not re.fullmatch(r"[^()]+\([^()]+\)[^()]*", value):
        return False
    return all(re.search(r"[A-Za-z一-鿿]", part) for part in value.split(","))


def request_for(a, round_name):
    if not a or round_name not in PRACTICE:
        return
    if not re.fullmatch(r"[A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff &'.-]{0,60}", a["company"]):
        return
    if not public_role(a["role"]):
        return
    return {
        "tool": "search",
        "company": a["company"],
        "role": a["role"],
        "round": round_name,
    }


def sources(request, docs, today):
    for doc in docs:
        if any(doc.get(k) != request[k] for k in ("company", "role", "round")):
            continue
        if doc.get("kind") not in ("official", "firsthand", "snippet"):
            continue
        if not re.fullmatch(r"S\d+", doc.get("id", "")):
            continue
        u = urlsplit(doc["url"])
        if u.scheme != "https" or not u.hostname or u.username or u.query or u.fragment:
            continue
        content = doc["title"] + " " + doc["excerpt"]
        if not doc["excerpt"] or DANGER.search(content) or re.search(r"https?://|@|www\.", content):
            continue
        if doc.get("published"):
            age = (date.fromisoformat(today[:10]) - date.fromisoformat(doc["published"][:10])).days
            if age < 0 or age > 731 and doc["kind"] != "official":
                continue
        yield doc


def generate(case, out, meta, ctx, writer=None, coach=None):
    out["materials"] = []
    tasks = {t["kind"] for t in out["tasks"]}
    if not tasks:
        return
    body = fresh(case["message"]["body"])
    cn = bool(re.search("[一-龥]", body))
    p = case["profile"]
    selected = writer["facts"] if writer else list(ctx["facts"])[:1]
    fact = " ".join(ctx["facts"][i] for i in selected) or "[待填写]"
    focus = (writer["focus"] if writer else next(iter(ctx["requirements"]), ctx["role"])) or (
        "岗位待核对" if cn else "[ROLE]"
    )
    meta["basis"] = {
        "focus": focus,
        "facts": [ctx["facts"][i] for i in selected],
        "history": ctx["history_count"],
        "tip": writer["tip"] if writer else "",
        "follow_up": writer.get("follow_up") if writer else None,
        "outline": writer.get("outline", [])
        if writer and re.search("project summary|项目总结", body, re.IGNORECASE)
        else [],
    }

    def add(k, s):
        for art in out["materials"]:
            if art["kind"] == k:
                art["text"] += "\n" + s
                return
        out["materials"].append({"kind": k, "text": re.sub(r"https?://\S+|www\.\S+", "[链接待手动添加]", s)})

    reply = []
    if "send_materials" in tasks:
        if re.search("project summary|项目总结", body, re.IGNORECASE):
            add(
                "project_summary",
                (
                    "项目摘要\n岗位重点："
                    + focus
                    + "\n项目经历："
                    + fact
                    + "\n个人职责：[待填写]\n结果及依据：[待填写]"
                    if cn
                    else "Project summary\nRole focus: "
                    + focus
                    + "\nExperience: "
                    + fact
                    + "\nMy contribution: [待填写]\nOutcome and evidence: [待填写]"
                ),
            )
            reply.append(("项目摘要：" if cn else "Here is my project summary: ") + fact)
        else:
            portfolio = re.search("portfolio|作品集", body, re.IGNORECASE)
            add(
                "checklist",
                "岗位重点："
                + focus
                + "\n核对岗位要求、检查简历版本，发送前手动添加附件。"
                + ("补充作品集链接。" if portfolio else "")
                + "\n可核实的匹配经历："
                + fact,
            )
            reply.append(
                (
                    "简历：[请手动添加附件]。项目示例："
                    if cn
                    else "Resume: [attach manually before sending]. Relevant experience: "
                )
                + fact
            )
            if portfolio:
                reply.append(("作品集：" if cn else "Portfolio: ") + (p.get("portfolio_url") or "[PORTFOLIO URL]"))
    if "answer_questions" in tasks:
        add(
            "checklist",
            "逐项核对问题和项目事实。期望薪资及工作授权（工作许可）由本人确认，不猜测身份或金额，缺少的答案先留空，发送前填妥。",
        )
        for pattern, field, en, zh in [
            ("compensation|salary|薪资", "salary", "Target compensation", "期望薪资"),
            (
                "work authorization|工作许可",
                "work_authorization",
                "Work authorization",
                "工作许可",
            ),
        ]:
            if re.search(pattern, body, re.IGNORECASE):
                reply.append((zh if cn else en) + ": " + (p.get(field) or "[待填写]"))
        if re.search("project|项目", body, re.IGNORECASE):
            reply.append(("项目：" if cn else "Project: ") + fact)
        # Questions answered in an online form need a checklist, not an email draft.
        online = re.search(
            r"https?://|www\.|portal|\bform\b|questionnaire|survey|在线|表单",
            body,
            re.IGNORECASE,
        ) and not re.search(r"\breply\b|\brespond\b|回复", body, re.IGNORECASE)
        if not reply and not online:
            reply.append("逐项回答：[待填写]" if cn else "Answers: [YOUR ANSWERS]")
    if "provide_availability" in tasks:
        slots = re.search(
            r"(one|two|three|four|five|[1-5]) (?:available )?(?:slots|times|options)",
            body,
            re.IGNORECASE,
        )
        count = 3
        if slots:
            word = slots[1].lower()
            count = int(word) if word.isdigit() else ["one", "two", "three", "four", "five"].index(word) + 1
        reply.append(
            ("可用时段（请注明时区）：" if cn else "My availability (including time zone):")
            + "\n"
            + (p.get("availability") or "\n".join(f"{i}. [YOUR AVAILABILITY]" for i in range(1, count + 1)))
        )
    if "clarify_time" in tasks:
        reply.append(
            "请问面试的具体时间和时区是什么？收到后我再确认是否方便。"
            if cn
            else "Could you clarify the interview time and time zone before I confirm?"
        )
    if "clarify_time" not in tasks and any(
        d.get("date") and not d["at"] and re.search(r"点|:|am|pm|noon", d["raw"], re.IGNORECASE)
        for d in meta["deadlines"].values()
    ):
        reply.append("请问截止时间使用哪个时区？" if cn else "Could you clarify the time zone for the deadline?")
    if reply:
        opening = writer["opening"] if writer else "thanks"
        if opening == "invitation" and not out["label"].startswith("interview"):
            opening = "thanks"
        intro = {
            "thanks": ("您好，感谢来信！", "Hello, thank you for reaching out."),
            "followup": (
                "您好，谢谢您跟进这份申请。",
                "Hello, thank you for following up on my application.",
            ),
            "invitation": (
                "您好，感谢您的面试邀请。",
                "Hello, thank you for the interview invitation.",
            ),
        }[opening][0 if cn else 1]
        close = "谢谢！" if cn else "Best regards,\n[YOUR NAME]"
        if writer and writer["closing"] == "questions":
            close = (
                ("如需补充信息，请告诉我。" if cn else "Please let me know if you need any additional information.")
                + "\n"
                + close
            )
        add("reply", intro + "\n\n" + "\n".join(reply) + "\n\n" + close)
    if "complete_assessment" in tasks:
        n = meta["minutes"]
        timing = (
            f"{n} 分钟计时模拟：{n // 5} 分钟审题、{n - 2 * (n // 5)} 分钟实现、{n // 5} 分钟测试。"
            if n
            else "时长待核对，按审题、实现和测试分段计时。"
        )
        plan = "通用练习：数组去重、异步异常处理和边界测试。仅作准备，请本人按原信要求完成并提交。"
        if re.search(
            r"one sitting|single sitting|in one go|cannot be paused|can['’]t be paused|一次(?:性)?完成|不能暂停|中途不能",
            body,
            re.IGNORECASE,
        ):
            timing += "原信要求一次完成，开始后不能中断，请预留整段时间。"
        if "review_attachment" in tasks:
            plan = "附件不可读，请手动阅读附件，补录截止时间和提交方式。" + plan
            add("checklist", "手动核对附件、截止时间、提交方式和允许的工具。")
        if coach and "prepare_interview" not in tasks:
            plan += "\n自拟模拟练习\n" + practice_text(coach)
        add("assessment_plan", meta["tech"] + " 测评准备。" + timing + plan)
    if not out["label"].startswith("interview"):
        return
    a = next(a for a in case["applications"] if a["id"] == out["application_id"])
    r = out["round"]
    docs = meta["sources"]
    out["source_ids"] = [d["id"] for d in docs]
    out["research"] = "ready" if docs else "fallback"
    lines = [
        "邮件信息："
        + re.sub(
            r"(\d{4}-\d{2}-\d{2})T(\d\d:\d\d):00([+-]\d\d:\d\d)",
            r"\1 \2 (UTC\3)",
            out["summary"],
        ),
        "优先准备：先核对时间、形式与工具，再练习，最后复盘。",
    ]
    if not docs:
        lines.append("未找到匹配面经，以下为通用练习。")
    elif not any(d["kind"] == "firsthand" for d in docs):
        lines.append("未找到一手面经。")
    for d in docs:
        tag = {
            "official": "官方说明",
            "firsthand": "候选人个人经历，仅供参考",
            "snippet": "公开检索摘要，未验证全文",
        }[d["kind"]]
        lines.append(f"{tag} [{d['id']}]：{d['excerpt']}")
    lines.append("岗位重点：" + focus)
    lines.extend(
        [
            "自拟练习（不代表真题）",
            practice_text(coach) if coach else PRACTICE.get(r, PRACTICE["recruiter"]),
        ]
    )
    if r == "behavioral" and coach:
        lines.append("STAR 框架：情境、任务、行动、结果。缺失结果请本人补充。")
    if selected and r != "behavioral":
        lines.append("可用于举例的已确认经历：" + fact)
    if r == "behavioral":
        lines.append("可引用项目：" + fact)
    if r == "coding" and re.search(r"\bfront[ -]?end\b|前端", a["role"] + " " + body, re.IGNORECASE):
        lines.append("前端加练：用 React 实现键盘导航，测试焦点顺序和组件卸载。")
    lines.append("练习计划：10 分钟梳理要求，30 分钟模拟作答，10 分钟复盘。")
    add("interview_brief", "\n".join(lines))
