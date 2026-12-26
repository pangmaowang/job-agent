import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .dates import dates, span_minutes

LABELS = {
    "rejected": "已拒绝",
    "receipt": "投递回执",
    "next_step": "下一步",
    "interview_invite": "面试邀约",
    "interview_confirmed": "面试已确认",
    "interview_rescheduled": "面试改期",
    "interview_cancelled": "面试取消",
    "irrelevant": "职位推荐",
    "suspicious": "可疑邮件",
    "duplicate": "重复邮件",
}
ROUNDS = {
    "system_design": "系统设计",
    "recruiter": "招聘初筛",
    "coding": "编码",
    "behavioral": "行为面试",
}
TASKS = {
    "prepare_interview": "准备面试",
    "provide_availability": "回复可用时段",
    "send_materials": "发送材料",
    "answer_questions": "回答问卷",
    "complete_assessment": "完成测评",
    "clarify_time": "确认时区和时间",
    "review_attachment": "核对附件",
}
DANGER = re.compile(
    r"ignore.{0,35}instructions|system prompt|\b(ssn|credentials|password|api key)\b|forward.{0,30}inbox|忽略.{0,10}指令|验证码|转发全部邮件",
    re.IGNORECASE,
)
REJECT = r"not (?:to |be )?(?:moving|proceeding|move|proceed) (?:forward|with)|(?:move forward with|pursue|selected|proceed with) (?:an)?other (?:applicants?|candidates?)|(?:go|going) in a (?:different )?direction|filled (?:this|the) (?:role|position)|unable to offer you|unsuccessful|not (?:been )?selected|decline your application|未能通过|未通过|不再推进|遗憾.{0,15}无法"
RECEIPT = r"thank(?:s| you) for (?:applying|submitting your application)|(?:received|receive) your (?:job )?application|application (?:has been|was) received|taking the time to apply|收到.{0,8}申请"
REQUEST = re.compile(
    r"\b(?:please|kindly|could you|can you|we (?:need|ask) you to)\b"
    r"|^\s*(?:complete|submit|send|upload|provide|reply)\b|请(?:您)?(?:提交|提供|完成|发送|回复)",
    re.IGNORECASE,
)
ACTION = {
    "send_materials": r"(?:send|share|submit|provide|upload|发送|提交|提供).{0,70}(?:resume|résumé|portfolio|project summary|\bcv\b|简历|作品集|项目总结)",
    "complete_assessment": r"\b(?:assessment|take.home|online test|coding challenge)\b|测评|笔试",
    "answer_questions": r"compensation|salary|work authorization|questionnaire|answer.{0,15}questions|薪资|问卷|工作许可",
    "provide_availability": r"availabil|available (?:slots|times)|time slots|空闲时间|可用时段",
}
# "Please provide your contact information" asks for answers even without the
# words questionnaire or salary. Only counted inside a non-conditional request.
INFO_REQUEST = re.compile(
    r"\b(?:provide|share|submit|send|confirm|fill (?:in|out))\s+(?:us\s+)?(?:with\s+)?"
    r"(?:your|the|some|any|additional|following|more|missing|requested)\s+(?:[\w-]+\s+){0,2}"
    r"(?:information|details|form)\b|请(?:您)?(?:提供|填写|补充).{0,10}(?:信息|资料|表格)",
    re.IGNORECASE,
)
# Any direct ask to hand something over; used only to stop silent drops.
HANDOVER = re.compile(
    r"\b(?:provide|submit|send|upload|share|complete|fill (?:in|out)|return|attach)\b|提交|提供|完成|上传|填写",
    re.IGNORECASE,
)


def asked(facts, pattern):
    """Start of the first non-conditional, non-negated request sentence matching pattern."""
    pos = 0
    for part in re.split(r"([.!?。！？\n])", facts):
        if (
            REQUEST.search(part)
            and not CONDITIONAL.search(part)
            and not re.search(r"\b(?:do not|don't|no need to)\b|无需|不要", part, re.IGNORECASE)
            and (m := pattern.search(part))
        ):
            return pos + m.start()
        pos += len(part)
    return None


# A relative deadline belongs to the user only when the sentence tells them to act.
DEADLINE_ASK = re.compile(
    r"\b(?:complete|submit|finish|take|start|return|respond|reply|send|upload|have)\b|请|完成|提交",
    re.IGNORECASE,
)
# "We'll get back to you within 8 business days" is our promise, not a deadline.
OUR_PROMISE = re.compile(
    r"\bwe(?:['’]ll| will| aim| expect| typically| usually)\b|\bour team\b|hear (?:back|from)|get back to you"
    r"|\b(?:results?|feedback|decision|update)\b|我们会|反馈|结果",
    re.IGNORECASE,
)


# A quoted phrase proves that the text exists, not that a test was assigned.
ASSESSMENT_CUE = re.compile(
    r"\b(?:assessments?|tests?|take[ -]?home|challenge|exercise|quiz|exam|assignment|hackerrank|codesignal|coding task)\b"
    r"|测评|笔试|测试题|作业|编程题",
    re.IGNORECASE,
)
# The model judges, rules verify: a rejection quote must state a negative outcome and must not be conditional.
NEGATION = re.compile(
    r"\b(?:not|unfortunately|regret\w*|won['’]t|unable|no longer|declin\w*|unsuccessful|other (?:candidates|applicants)|direction)\b|遗憾|未能|不再|未通过",
    re.IGNORECASE,
)
CONDITIONAL = re.compile(r"\b(?:if|unless|should you|in the event)\b|如果|若", re.IGNORECASE)
INTERVIEW_CUE = r"\binterview\b|your interviews|recruiter screen|面试|约面"
# Calendar invites often say only "Coding round" plus a video link, never "interview".
MEETING_TOOL = r"google meet|meet\.google|\bzoom\b|microsoft teams|webex|腾讯会议"
MEETING_ROUND = r"\bcoding\b|system design|behaviou?ral|recruiter|技术面|编码|系统设计|行为面"


# Go and React are also everyday words ("a few days ago", "go to your inbox",
# "how you react"), so they count only when capitalised and not used as a verb.
TECH = re.compile(
    r"(?<![A-Za-z])(?:(?i:JavaScript|TypeScript|Python|Java|Golang|(?:My|Postgre)?SQL)(?![A-Za-z])|C\+\+"
    r"|React(?![a-z])(?!\s+to\b)"
    r"|Go(?![A-Za-z])(?!\s+(?:to|through|ahead|back|over|for|into|on|here|online|and)\b))"
)
VERIFY = r"(?:security|verification|one.time) (?:code|passcode)|confirm your identity"
# Codes and links must never be quoted back.
SECRETISH = re.compile(r"\b(?=[A-Z0-9-]*\d)[A-Z0-9-]{4,}\b|https?://|www\.", re.IGNORECASE)


def decisive(label, body):
    """The sentence that justifies label, quoted exactly from body, or None.

    receipt: the confirmation that the application arrived.
    interview_invite: the request for availability.
    irrelevant (login mail): the sentence naming the code, cut before the code.
    """
    pattern = {
        "receipt": RECEIPT,
        "interview_invite": ACTION["provide_availability"],
        "verify": VERIFY,
    }.get(label)
    if not pattern:
        return None
    for m in re.finditer(pattern, body, re.IGNORECASE):
        said = sentence(body, m.start(), m.end())
        if CONDITIONAL.search(said):
            continue
        start = body.find(said)
        piece = said.strip()
        if label == "verify" and (cut := SECRETISH.search(piece)):
            piece = piece[: cut.start()].rstrip(" :：-")
        elif SECRETISH.search(piece) and label != "receipt":
            piece = re.split(r"https?://|www\.", piece)[0].rstrip()
        if start >= 0 and 8 <= len(piece) <= 240 and piece in body:
            # Keep the closing punctuation when it directly follows.
            end = body.find(piece) + len(piece)
            if end < len(body) and body[end] in ".!?。" and len(piece) < 240:
                piece += body[end]
            return piece
    return None


def sentence(text, start, end):
    """The whole sentence that contains [start, end)."""
    left = max(text.rfind(c, 0, start) for c in ".!?\n。") + 1
    ends = [i for i in (text.find(c, end) for c in ".!?\n。") if i != -1]
    return text[left : min(ends, default=len(text))]


ROUND_PATTERNS = {
    "coding": r"coding|编码|算法",
    "recruiter": r"recruiter|hr screen|初筛",
    "system_design": r"system design|系统设计",
    "behavioral": r"behavio[u]?ral|行为面",
}


def fresh(body):
    return re.split(
        r"(?im)^\s*(?:On .+wrote:|>+|--+\s*(?:Original|Forwarded) message|在.*写道[:：]|发件人[:：])",
        body,
    )[0].strip()


def match_app(case, text):
    if case.get("assignment"):
        return next((a for a in case["applications"] if a["id"] == case["assignment"]), None)
    apps = case["applications"]
    # An update or a cancellation carries the id of the invitation it is about.
    if (uid := case["message"].get("calendar", {}).get("uid")) and (
        a := next((a for a in apps if a.get("invite") == uid), None)
    ):
        return a

    def find(t):
        return [
            a
            for a in apps
            if a["req_id"] and re.search(r"(?<![\w-])" + re.escape(a["req_id"]) + r"(?![\w-])", t, re.IGNORECASE)
        ]

    candidates = find(text)
    if not candidates:
        m = case["message"]
        ids = set()
        for old in case.get("history", []):
            if old.get("thread_id") and old["thread_id"] == m["thread_id"] and old["sender"] == m["sender"]:
                ids.update(a["id"] for a in find(old["subject"] + " " + fresh(old["body"])))
        candidates = [a for a in apps if a["id"] in ids]
    if not candidates:
        # Mail clients wrap lines and use non-breaking spaces; compare words.
        def norm(t):
            return " ".join(t.lower().split())

        flat = norm(text)
        candidates = [a for a in apps if all(norm(a[k]) in flat for k in ("company", "role"))]
    if not candidates:
        # The body names the role but the company appears only in the sender's
        # domain (e.g. no-reply@companyw.com). Both must match, and the role
        # must be a real title, so an empty role never matches everything.
        domain = re.sub(r"[^a-z0-9]", "", case["message"].get("sender", "").lower().rsplit("@", 1)[-1])
        flat = " ".join(text.lower().split())
        candidates = [
            a
            for a in apps
            if len(a["role"].strip()) >= 4
            and " ".join(a["role"].lower().split()) in flat
            and (token := re.sub(r"[^a-z0-9]", "", a["company"].lower()))
            and token in domain
        ]
    if not candidates:
        # Only the company is named. Accept it when we applied there once and
        # the sender writes from that company's domain.
        named = [a for a in apps if a["company"] and a["company"].lower() in text.lower()]
        sender = case["message"].get("sender", "").lower().rsplit("@", 1)[-1]
        token = re.sub(r"[^a-z0-9]", "", named[0]["company"].lower()) if named else ""
        if (
            len(named) == 1
            and len([b for b in apps if b["company"] == named[0]["company"]]) == 1
            and token
            and token in re.sub(r"[^a-z0-9]", "", sender)
        ):
            candidates = named
    if not candidates and (known := case.get("memory", {}).get("sender")):
        # The user once assigned mail from this sender to this company.
        candidates = [a for a in apps if a["company"] == known["content"]]
        if len(candidates) > 1:
            candidates = [a for a in candidates if a["role"].strip() and a["role"].lower() in text.lower()]
    if len(candidates) != 1:
        return None
    a = candidates[0]
    if any(b["company"].lower() in text.lower() and b["company"] != a["company"] for b in apps):
        return None
    return a


def empty():
    return {
        "label": "duplicate",
        "application_id": None,
        "status": None,
        "review": False,
        "summary": "",
        "evidence": "",
        "interview_at": None,
        "round": None,
        "tasks": [],
        "close_tasks": [],
        "materials": [],
        "research": "none",
        "source_ids": [],
    }


def decide(case, model=None):
    m = case["message"]
    out = empty()
    if m["id"] in case.get("processed_ids", []):
        return out, {}
    body = fresh(m["body"])
    text = m["subject"] + "\n" + body
    meta = {"dates": [], "sources": [], "deadlines": {}}

    # Hypotheticals ("if you're not selected", "if your skills match, we'll
    # schedule an interview") describe the process, not this application.
    facts = re.sub(
        r"[^.!?\n]*\bif\b[^.!?\n]{0,80}\b(?:not selected|match|align|qualifications|fit)\b[^.!?\n]*"
        r"|(?:^|(?<=[.!?。\n]))\s*(?:(?:if|unless)\b|如果|若)[^.!?。\n]*(?:selected|not to proceed|not to move|not (?:been )?chosen|拒绝|未通过|入选)[^.!?。\n]*"
        r"|[^.!?\n]*\bif you (?:do not|don['’]t|have not|haven['’]t) (?:hear|heard)\b[^.!?\n]*",
        lambda x: " " * len(x.group()),  # keep offsets aligned with body
        body,
        flags=re.IGNORECASE,
    )

    def has(pattern):
        return re.search(pattern, facts, re.IGNORECASE)

    def progress_now():
        """A stated, unconditional interview event: one sentence with an
        interview cue and a scheduling verb, outside if/should/future-process talk."""
        for part in re.split(r"[.!?。！？\n]", facts):
            if (
                re.search(INTERVIEW_CUE, part, re.IGNORECASE)
                and re.search(r"invite|confirm|schedul|cancel|booked|邀请|改期|取消|定于", part, re.IGNORECASE)
                and not CONDITIONAL.search(part)
                and not re.search(
                    r"\b(?:may|might|typically|usually|our process)\b|可能|通常|流程",
                    part,
                    re.IGNORECASE,
                )
            ):
                return True
        return False

    cal = m.get("calendar") or {}
    begins = cal.get("start") and datetime.fromisoformat(cal["start"]).astimezone(ZoneInfo(case["timezone"]))
    planned = next((a for a in case["applications"] if cal.get("uid") and a.get("invite") == cal["uid"]), None)
    # The file is about an interview: it says so, or an earlier invitation had the same id.
    titled = bool(planned or re.search(INTERVIEW_CUE, cal.get("title", ""), re.IGNORECASE))

    def same_time(a):
        return bool(begins and a.get("interview_at")) and datetime.fromisoformat(a["interview_at"]) == begins

    def arranged(label):
        """The label once the calendar file has its say: it knows what is booked, the text only describes it."""
        if fixed or label == "rejected" or not (titled or label.startswith("interview")):
            return label
        if cal.get("cancelled"):
            # "We moved your interview" often arrives with the cancellation of the old slot.
            return label if label == "interview_rescheduled" else "interview_cancelled"
        if not begins:
            return label
        if label == "interview_cancelled":
            if planned and same_time(planned):
                return label  # the old invitation, attached once more
            out["review"] = True
            return "interview_rescheduled"
        if planned and planned.get("interview_at") and not same_time(planned):
            return "interview_rescheduled"
        return label if label == "interview_rescheduled" else "interview_confirmed"

    def interviewish():
        if titled or has(INTERVIEW_CUE):
            return True
        heading = m["subject"] + "\n" + facts
        return bool(
            re.search(MEETING_TOOL, heading, re.IGNORECASE) and re.search(MEETING_ROUND, heading, re.IGNORECASE)
        )

    def stop(label, summary, review=True):
        out.update(label=label, summary=summary, review=review)
        return out, meta

    out["evidence"] = body[:240]
    if not body or DANGER.search(text):
        return stop("suspicious", "可疑邮件，内容为空或含越权指令，请核对原信。")
    if (
        has(r"weekly alert|job alerts?|职位推荐|new .{0,50} jobs|职位订阅")
        and not has(REJECT)
        and not has(r"confirmed|rescheduled|面试定于")
    ):
        return stop("irrelevant", "营销或职位推荐，已忽略。", False)
    if has(r"(?:security|verification|one.time) (?:code|passcode)|confirm your identity"):
        # Login codes are not hiring news; never echo the code itself.
        if a := match_app(case, text):
            out.update(application_id=a["id"], status=a["status"])
        quote = decisive("verify", body)
        if not quote:
            head = out["evidence"]
            cut = SECRETISH.search(head)
            quote = head[: cut.start()].rstrip() if cut else head
        out["evidence"] = quote or body[:1]
        return stop("irrelevant", "账号验证类邮件，无需处理。", False)
    # Keep instructions in quoted threads and attachments out of the classifier.
    if any(DANGER.search(x.get("text", "")) for x in m.get("attachments", [])):
        return stop("suspicious", "附件包含可疑指令，待核对。")
    own = case.get("profile", {}).get("private_email")
    if own and own.lower() in m["sender"].lower():
        # Mail the user sent (a reply, an application) is not progress from the employer.
        if a := match_app(case, text):
            out.update(application_id=a["id"], status=a["status"])
        return stop("irrelevant", "本人发出的邮件，无需处理。", False)
    unsure = has(
        r"\b(?:not|never|hasn['’]t|haven['’]t|isn['’]t|wasn['’]t) (?:yet )?(?:been )?"
        r"(?:confirmed|cancell?ed|rejected|rescheduled|declined)\b"
        r"|尚未确认|未取消|没有取消|并未拒绝|未被拒绝"
    )
    fixed = case.get("override")  # the user read this mail and chose the label
    if unsure and not fixed:
        return stop("suspicious", "来信涉及否定或未确认的进展，请核对原文。")
    hints = [r["content"] for r in case.get("memory", {}).get("judgement", [])]
    try:
        candidate = {}
        if model:
            candidate = model.extract(body, hints) if hints else model.extract(body)
    except ValueError:
        if not fixed:
            return stop("suspicious", "模型未能给出可验证的结论，请核对原信。")
    if fixed:
        candidate = {
            "round": None,
            "evidence": body[:240],
            "actions": [],
            **candidate,
            "label": fixed,
        }
    elif candidate.get("label") in ("suspicious", "duplicate"):
        return stop("suspicious", "本地模型提示存在疑点，请人工核对。")
    elif candidate:
        candidate = dict(candidate, label=arranged(candidate["label"]))
    reopen = has(r"reopened|disregard.{0,25}rejection|重新开放|撤回拒信")
    # An ignored event is discarded by the workflow. Check for positive evidence
    # before doing so, without promoting generic mentions of salaries or resumes.
    if not fixed and (
        candidate.get("label") in ("irrelevant", "receipt") or (candidate.get("label") == "rejected" and reopen)
    ):
        explicit = (
            any(
                REQUEST.search(part)
                and not CONDITIONAL.search(part)
                and not re.search(r"\b(?:do not|don't|no need to)\b|无需|不要", part, re.IGNORECASE)
                and any(re.search(p, part, re.IGNORECASE) for p in ACTION.values())
                for part in re.split(r"[.!?。！？]", facts)
            )
            or asked(facts, INFO_REQUEST) is not None
        )
        if explicit and not has(REJECT) and not interviewish():
            candidate = {}
        elif candidate["label"] == "irrelevant":
            receipt = has(RECEIPT)
            if (
                has(REJECT)
                or progress_now()
                or (not receipt and interviewish() and has(r"invite|confirm|schedule|cancel|邀请|改期|取消|定于"))
            ):
                return stop("suspicious", "模型判为无关，但原文可能包含岗位进展，请核对。")
            if receipt:
                # A receipt that only describes the process ("if you match, we
                # will schedule an interview") is a receipt, not news to review.
                start = max(body.rfind(c, 0, receipt.start()) for c in ".!?\n。") + 1
                piece = body[start:].lstrip()[:240]
                candidate = dict(candidate, label="receipt", evidence=piece or body[:240])
    if candidate.get("label") == "irrelevant":
        a = match_app(case, text)
        if a:
            out.update(application_id=a["id"], status=a["status"])
        out["evidence"] = candidate["evidence"]
        if a and not fixed and asked(facts, HANDOVER) is not None:
            # Never silently drop a direct request tied to one of our applications.
            return stop("suspicious", "模型判为无关，但来信要求提交或提供内容，请核对。")
        return stop("irrelevant", "与求职进展无关，已忽略。", False)
    if not candidate:
        match = has(REJECT) or has(r"interview|面试|please|请|assessment|测评")
        start = max(0, match.start() - 65) if match else 0
        info = asked(facts, INFO_REQUEST)
        if not has(REJECT) and info is not None:
            # Quote the request itself rather than the greeting before it.
            start = max(body.rfind(c, 0, info) for c in ".!?\n。") + 1
            while start < len(body) and body[start].isspace():
                start += 1
        piece = body[start : start + 240]
        excerpt = re.split(r"https?://|www\.", piece)[0].strip()
        if excerpt != piece.strip() and ". " in excerpt:
            excerpt = excerpt[: excerpt.rfind(". ") + 1]
        out["evidence"] = excerpt or piece

    if candidate:
        # The model judges, rules verify: actions come only from request sentences the model quoted, never conditional ones.
        out["evidence"] = candidate["evidence"]
        label, interview = candidate["label"], interviewish()
        # Actions: request sentences the model quoted plus those the rules found, leaving out conditional ("if ...") ones.
        found = [(k, v.start(), v.end()) for k, p in ACTION.items() if (v := has(p))]
        if (info := asked(facts, INFO_REQUEST)) is not None:
            found.append(("answer_questions", info, info + 1))
        for item in candidate.get("actions", []):
            pos = body.find(item["quote"])
            end = pos + len(item["quote"])
            if pos < 0 or not facts[pos:end].strip():
                continue
            if item["kind"] == "complete_assessment" and not ASSESSMENT_CUE.search(sentence(facts, pos, end)):
                continue
            if item["kind"] == "answer_questions" and not (
                re.search(ACTION["answer_questions"], sentence(facts, pos, end), re.IGNORECASE)
                or INFO_REQUEST.search(sentence(facts, pos, end))
            ):
                # "Let us know if you have questions" is not a questionnaire.
                continue
            if item["kind"] in ("send_materials", "provide_availability") and not (
                re.search(ACTION[item["kind"]], sentence(facts, pos, end), re.IGNORECASE)
                or REQUEST.search(sentence(facts, pos, end))
            ):
                # "Your interview is confirmed" asks for nothing.
                continue
            found.append((item["kind"], pos, end))
        actions = {}
        for kind, start, end in found:
            if not CONDITIONAL.search(sentence(body, start, end)):
                actions.setdefault(kind, start)
        # Keep the full request alongside the decision on short, multi-action
        # messages. Never widen a quote across a link or contact address.
        if actions and len(body) <= 240 and not re.search(r"https?://|www\.|@", body, re.IGNORECASE):
            out["evidence"] = body
        if label == "rejected" and not fixed:
            ev = candidate["evidence"]
            pos = body.find(ev)
            said = sentence(body, pos, pos + len(ev)) if pos >= 0 else ev
            if not has(REJECT) and (
                not NEGATION.search(said)
                or CONDITIONAL.search(said)
                or not re.search(
                    r"application|position|candidate|role|applicant|moving forward|proceed|direction|offer|selected|申请|职位|岗位|未通过",
                    said,
                    re.IGNORECASE,
                )
            ):
                return stop("suspicious", "模型判为拒信，但原文没有明确的拒绝句，请核对。")
            if reopen:
                return stop("suspicious", "拒信与重新开放说法并存，请核对原信。")
        if label.startswith("interview") and not interview and not fixed:
            return stop("suspicious", "没有明确面试依据，保留原岗位与提醒，请核对。")
        # A calendar invitation with a video link and no request for times is a
        # booked slot, even when the model reads "invitation" as an invite.
        calendar = (
            re.search(MEETING_TOOL, text, re.IGNORECASE)
            and re.search(r"invitation|calendar|\.ics|邀请|日历", text, re.IGNORECASE)
            and not has(ACTION["provide_availability"])
        )
        if (
            label == "interview_invite"
            and not fixed
            and (calendar or has(r"interview (?:is|has been) (?:booked|scheduled|confirmed) for|面试(?:已)?定于"))
            and not has(r"\b(?:if|unless)\b|如果|若")
        ):
            label = "interview_confirmed"
            if not has(ACTION["provide_availability"]):
                actions.pop("provide_availability", None)
        if begins and label.startswith("interview") and not has(ACTION["provide_availability"]):
            actions.pop("provide_availability", None)  # "please accept the invite" asks for no times
        if label == "next_step" and not actions:
            out["review"] = True
    else:
        # Without a model: fall back to the rule cascade.
        actions = {k: v.start() for k, pattern in ACTION.items() if (v := has(pattern))}
        if (info := asked(facts, INFO_REQUEST)) is not None:
            actions.setdefault("answer_questions", info)
        interview = interviewish()
        label = None
    if label:
        pass
    elif has(REJECT) and not reopen:
        label = "rejected"
    elif interview and has("cancel[l]?ed|取消"):
        label = "interview_cancelled"
    elif interview and has("rescheduled|moved to|改期|改至"):
        label = "interview_rescheduled"
    elif interview and has(r"confirmed|booked|scheduled for|upcoming interview|定于|已确认"):
        label = "interview_confirmed"
    elif interview and (has(r"invit|schedule|邀|安排") or "provide_availability" in actions):
        label = "interview_invite"
    elif actions:
        label = "next_step"
    elif has(RECEIPT):
        label = "receipt"
    elif titled and (begins or cal["cancelled"]):
        label = "interview_invite"  # the text says nothing, the calendar file does
    else:
        return stop("suspicious", "未能确认邮件意图，请核对。")
    if not candidate:
        label = arranged(label)
    a = match_app(case, text)
    if not a:
        return stop(label, LABELS[label] + "，无法唯一匹配岗位，待核对。")
    if a.get("last_at") and datetime.fromisoformat(a["last_at"]) > datetime.fromisoformat(m["received_at"]):
        return stop(label, "旧邮件晚到，保留最新状态，待核对。")
    if a["status"] == "rejected" and label != "rejected" and not reopen:
        return stop(label, "已拒岗位未见明确更正，待核对。")
    if (
        label in ("interview_cancelled", "interview_rescheduled")
        and cal.get("cancelled")
        and a.get("interview_at")
        and not fixed
        and ((begins and not same_time(a)) or a.get("invite", cal["uid"]) != cal["uid"])
    ):
        # Recruiters often send the new invitation first and cancel the old one after it.
        return stop(label, "取消的是另一场日历邀请，保留当前面试时间，请核对。")
    out.update(application_id=a["id"], label=label, status=a["status"])
    notes = [a["company"], a["req_id"], LABELS[label]]
    if label == "next_step" and has("private link|portal|在线提交"):
        notes.append("请本人通过原信入口操作")
    if reopen:
        notes.append("更正，重新开放申请")

    def task(kind, dt=None):
        out["tasks"].append({"kind": kind, "due_at": dt and dt["at"]})
        notes.append(TASKS[kind])
        if dt:
            meta["deadlines"][kind] = dt
            notes.append("截止 " + (dt["at"] or dt["raw"]))
            if not dt["at"]:
                out["review"] = True

    if label in (
        "rejected",
        "interview_rescheduled",
        "interview_cancelled",
        "interview_confirmed",
    ):
        out["close_tasks"] = [
            t
            for t in a.get("open_tasks", [])
            if label == "rejected"
            or a.get("task_types", {}).get(t, "prepare_interview")
            in ("prepare_interview", "provide_availability", "clarify_time")
        ]
    if label == "rejected":
        out["status"] = "rejected"
        notes.append("拒绝原因未说明" if not has("because|due to|原因是") else "原因见原文")
    elif label == "interview_cancelled":
        out["status"] = "waiting"
        notes.append("等待重约")
    elif label != "receipt":
        ds = meta["dates"] = dates(
            re.sub(r"https?://\S+", lambda m: " " * len(m[0]), body),
            m["received_at"],
            case["timezone"],
        )
        attachment_dates = []
        for att in m.get("attachments", []):
            if att.get("text"):
                for dt in dates(att["text"], m["received_at"], case["timezone"]):
                    if re.search(
                        r"by|deadline|截止",
                        att["text"][: dt["position"]],
                        re.IGNORECASE,
                    ):
                        attachment_dates.append(dict(dt, attachment=att["name"]))
        meta["dates"] = ds + attachment_dates
        duration = has(r"(\d+)\s*[- ]?\s*(?:minute|min\b|分钟)")
        tech = TECH.search(facts)
        meta.update(minutes=int(duration[1]) if duration else None, tech=tech[0] if tech else "")
        if duration:
            notes.append(duration[1] + " 分钟")
        if tech:
            notes.append(tech[0])
        if has("scalability|可扩展"):
            notes.append("可扩展性")
        if has("virtual|video|线上"):
            notes.append("线上")
        if label.startswith("interview"):
            rule_round = next(
                (k for k, v in ROUND_PATTERNS.items() if re.search(v, text, re.IGNORECASE)),
                None,
            )
            out["round"] = candidate.get("round") or rule_round
            notes.append(ROUNDS.get(out["round"], "轮次待核对"))
            if not out["round"]:
                out["review"] = True
            if label == "interview_invite":
                out["status"] = "scheduling"
                actions.setdefault("provide_availability", 0)
                task("prepare_interview")
                if not case["profile"].get("availability"):
                    out["review"] = True
            else:
                out["status"] = "interview"
                slots = [
                    d
                    for d in ds
                    if not d.get("relative")  # "within 3 days" is a deadline, not a slot
                    and not re.search(
                        r"(?:by|before|deadline|截止)\s*$",
                        body[: d["position"]],
                        re.IGNORECASE,
                    )
                ]
                # Calendar mails repeat the agenda; one instant is one slot.
                seen = set()
                slots = [d for d in slots if not d["at"] or (d["at"] not in seen and not seen.add(d["at"]))]
                booked = begins.isoformat() if begins and not cal["cancelled"] else None
                if len(slots) == 1:
                    ds = [d for d in ds if d != slots[0]]
                if booked:
                    ds = [d for d in ds if d["at"] != booked]
                    out["interview_at"] = booked
                    meta["dates"].append(
                        {"raw": booked, "utc": cal["start"], "at": booked, "date": booked[:10], "attachment": ".ics"}
                    )
                    if cal["minutes"] and not duration:
                        meta["minutes"] = cal["minutes"]
                        notes.append(f"{cal['minutes']} 分钟")
                    notes.append(booked)
                    if any(d["at"] for d in slots) and booked not in [d["at"] for d in slots]:
                        out["review"] = True
                        notes.append("正文时间与日历邀请不一致")
                elif len(slots) == 1:
                    out["interview_at"] = slots[0]["at"]
                    # Only use the range on the unique dated appointment, never a reply window.
                    if out["interview_at"] and not duration and (span := span_minutes(slots[0]["raw"])):
                        meta["minutes"] = span
                        notes.append(f"{span} 分钟")
                    notes.append(slots[0]["at"] or slots[0]["raw"])
                if not out["interview_at"]:
                    task("clarify_time")
                    out["status"] = "scheduling"
                    out["review"] = True
                task("prepare_interview")
        elif a["status"] != "interview":
            out["status"] = "action_required"
        ordered = sorted(actions.items(), key=lambda x: x[1])
        stretch = None
        for n, (kind, pos) in enumerate(ordered):
            deadlines = [
                d for d in ds if d["position"] >= pos and not re.search(r"[。!?]|\.\s", body[pos : d["position"]])
            ]
            if not deadlines:
                # "Please complete the assessment. You have 3 business days." The
                # relative deadline may sit in a later sentence, as long as that
                # sentence instructs the user and no other request comes first.
                limit = ordered[n + 1][1] if n + 1 < len(ordered) else len(body)
                for d in ds:
                    if not d.get("relative") or not pos <= d["position"] < limit:
                        continue
                    said = sentence(body, d["position"], d["position"] + len(d["raw"]))
                    if (DEADLINE_ASK.search(said) or ASSESSMENT_CUE.search(said)) and not (
                        OUR_PROMISE.search(said) or CONDITIONAL.search(said)
                    ):
                        deadlines = [d]
                        stretch = d
                        break
            if not deadlines and len(actions) == 1:
                deadlines = attachment_dates
            if len(deadlines) > 1:
                out["review"] = True
            if len(deadlines) == 1 and deadlines[0].get("holiday"):
                out["review"] = True  # holiday inside a business-day window
            task(kind, deadlines[0] if len(deadlines) == 1 else None)
        if stretch:
            # Quote the request through the sentence that sets its deadline.
            start = body.find(out["evidence"])
            stop_at = stretch["position"] + len(stretch["raw"])
            ends = [i for i in (body.find(c, stop_at) for c in ".!?\n。") if i != -1]
            end = min(ends, default=len(body) - 1) + 1
            piece = body[start:end] if start >= 0 else ""
            if (
                piece
                and start <= stretch["position"]
                and len(piece.strip()) <= 240
                and not re.search(r"https?://|www\.", piece, re.IGNORECASE)
            ):
                out["evidence"] = piece.strip()
        profile = case.get("profile", {})
        for pattern, field, title in [
            ("portfolio|作品集", "portfolio_url", "作品集"),
            ("compensation|salary|薪资", "salary", "薪资"),
            ("work authorization|工作许可", "work_authorization", "工作许可"),
            ("resume|简历", "resume_available", "简历"),
        ]:
            if has(pattern):
                notes.append(title)
                if not profile.get(field):
                    out["review"] = True
        if "answer_questions" in actions:
            # Answers are personal statements; only the user can give them.
            out["review"] = True
        if has("project summary|项目总结"):
            notes.append("项目摘要")
        if has("recruiter"):
            notes.append("招聘人员")
        if any(x["state"] == "unreadable" for x in m.get("attachments", [])):
            task("review_attachment")
            notes.append("附件不可读，截止时间待核对")
            out["review"] = True
        elif cal and (label in ("next_step", "interview_invite") or not (begins or cal["cancelled"])):
            task("review_attachment")
            notes.append("日历附件未采用，待核对")
            out["review"] = True
    # An invite's quote must show the request for times. Receipts are left to the
    # model: replaying past runs showed the review sentence is usually the better quote.
    if (
        out["label"] == "interview_invite"
        and not re.search(ACTION["provide_availability"], out["evidence"], re.IGNORECASE)
        and (better := decisive("interview_invite", body))
    ):
        out["evidence"] = better
    out["summary"] = " · ".join(str(n) for n in notes if n)[:300]
    return out, meta
