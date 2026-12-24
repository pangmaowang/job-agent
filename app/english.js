// English for the home page, the dashboard and the question box. The pages are written in
// Chinese. Only text that matches a phrase below in full is replaced, so mail stays as it came.
const button = document.querySelector("#lang");
const english = localStorage.getItem("lang") === "en";
if (button) {
  button.textContent = english ? "中文" : "EN";
  button.onclick = () => {
    localStorage.setItem("lang", english ? "zh" : "en");
    location.reload();
  };
}

const PHRASES = {
  "Job Agent · 求职简报": "Job Agent",
  求职简报: "Home",
  数据面板: "Dashboard",
  申请工作台: "Workbench",
  设置与资料: "Settings",
  导入邮件: "Import email",
  离线演示: "Offline demo",
  本地规则: "Local rules",
  "本地 Qwen": "Local Qwen",
  "本地 Qwen · 模型未连接": "Local Qwen · not connected",
  使用说明: "Guide",
  // home
  今天没有要处理的事: "Nothing to do today",
  问题: "Question",
  问问你的求职进展: "Ask about your job search",
  提问: "Ask",
  "我现在投了哪些，有几个面试，面试都在哪": "Where have I applied, and when and where are my interviews?",
  哪些公司两周没回我了: "Which companies have been silent for two weeks?",
  哪些被拒了: "Which ones rejected me?",
  "只查询本机数据，不会改动或发送": "Reads local data only. Never changes or sends anything",
  待处理任务: "Open tasks",
  "48 小时内截止": "Due within 48 hours",
  待核对的邮件: "Emails to check",
  未解决错误: "Unresolved errors",
  邮件动态: "Email",
  全部: "All",
  待处理: "To do",
  待核对: "To check",
  岗位待核对: "Job to be confirmed",
  "暂无邮件。可以导入一封，或在设置里开启 Gmail 同步。": "No email yet. Import one, or turn on Gmail sync in Settings.",
  此分类暂无邮件: "Nothing here",
  下一场面试: "Next interview",
  待办清单: "To-do list",
  没有未完成的任务: "No open tasks",
  标记完成: "Mark as done",
  处理队列: "Queue",
  演示环境: "Demo",
  "同步 Gmail": "Sync Gmail",
  暂无排队邮件: "Nothing waiting",
  "刷新进度 ↻": "Refresh ↻",
  重试: "Retry",
  "数据只在这台 Mac 上。回复和提交都由你本人操作。": "Your data stays on this Mac. You send every reply and application yourself.",
  // email types
  投递回执: "Receipt",
  下一步: "Next step",
  面试邀约: "Interview invite",
  面试已确认: "Interview confirmed",
  面试改期: "Interview moved",
  面试取消: "Interview cancelled",
  职位推荐: "Job alert",
  可疑邮件: "Suspicious",
  重复邮件: "Duplicate",
  // summaries
  系统设计: "System design",
  招聘初筛: "Recruiter screen",
  编码: "Coding",
  行为面试: "Behavioral",
  轮次待核对: "Round to be checked",
  招聘人员: "Recruiter",
  拒绝原因未说明: "No reason given",
  // tasks
  准备面试: "Prepare for the interview",
  回复可用时段: "Send your availability",
  发送材料: "Send materials",
  回答问卷: "Answer the questionnaire",
  完成测评: "Complete the assessment",
  确认时区和时间: "Confirm the time and time zone",
  核对附件: "Check the attachment",
  // progress
  已投递: "Applied",
  等待后续: "Waiting",
  已拒绝: "Rejected",
  面试中: "Interviewing",
  约面中: "Scheduling",
  待行动: "Action needed",
  未开始: "Upcoming",
  已结束: "Over",
  时间未定: "Not scheduled",
  时间待核对: "Time to be checked",
  // dashboard
  还没有投递记录: "No applications yet",
  "同步邮箱或导入邮件后，这里会自动更新。": "This page fills in once you sync or import email.",
  刷新: "Refresh",
  每天投递数: "Applications per day",
  每周投递数: "Applications per week",
  看表格: "Show as table",
  日期: "Date",
  投递数: "Applications",
  还没有带日期的投递回执: "No dated receipts yet",
  来信未写明地点: "The email gives no location",
  来信未写明: "Not stated",
  岗位未写明: "Role not stated",
  未写明: "Not stated",
  见原信: "See the email",
  看原信: "Open email",
  原信: "Email",
  回复率: "Reply rate",
  投递: "Applications",
  待进行的面试: "Interviews ahead",
  有回复: "Got a reply",
  面试: "Interviews",
  还没有面试: "No interviews yet",
  没有: "None",
  没消息: "Silent for",
  现在到哪一步: "Where things stand",
  没归到岗位的邮件: "Emails without a job",
  去核对: "Check them",
  去确认: "Confirm",
  "信里没写是哪个岗位。": "The email doesn't say which job.",
  // tables
  公司: "Company",
  岗位: "Role",
  状态: "Status",
  投递日期: "Applied",
  最近来信: "Last email",
  时间: "Time",
  地点: "Place",
  进度: "Progress",
  来源: "Source",
  待办: "To-do",
  截止: "Due",
  类型: "Type",
  主题: "Subject",
  邮件: "Email",
  "正在查…": "Looking it up…",
  这条回答没有查询你的数据: "This answer did not look up your data",
  "没能回答这个问题，请换个说法，或写上公司名。": "No answer to that. Try other words, or name the company.",
  // units after a number, which English leaves out
  个: "",
  场: "",
  项: "",
  封: "",
};
const DAYS = { 一: "Mon", 二: "Tue", 三: "Wed", 四: "Thu", 五: "Fri", 六: "Sat", 日: "Sun" };
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const many = (n, one, more = one + "s") => `${n} ${n === "1" ? one : more}`;
const say = (text) => PHRASES[text] ?? text;
const PATTERNS = [
  [/^投了 (\d+) 个岗位，(\d+) 个有了回复$/, (_, n, m) => `${many(n, "application")}, ${many(m, "reply", "replies")}`],
  [/^根据收到的邮件统计\s*·\s*上次同步 (.+)$/, (_, t) => `Counted from your email · last sync ${t}`],
  [/^还有 (\d+) 封邮件在处理，数字会继续变化。$/, (_, n) => `${many(n, "email")} still being read, so these numbers will change. `],
  [/^有 (\d+) 件事等你处理$/, (_, n) => `${many(n, "thing")} to do`],
  [/^今天没有待办，下一场面试在 (.+)$/, (_, t) => `Nothing to do today. Next interview: ${t}`],
  [
    /^(\d+) 月 (\d+) 日，星期(.)\s*·\s*(上次同步|演示时间) (.+)$/,
    (_, m, d, w, kind, t) =>
      `${DAYS[w]}, ${MONTHS[m - 1]} ${d} · ${kind === "上次同步" ? "last sync" : "demo time"} ${t}`,
  ],
  [/^提醒 (.+) 和 (.+)$/, (_, a, b) => `Reminders ${a} and ${b}`],
  [/^待核对 (\d+)$/, (_, n) => `To check ${n}`],
  [/^已过期 (.+)$/, (_, t) => `Overdue ${t}`],
  [/^(\d+) 项$/, (_, n) => n],
  [/^再看 (\d+) [封个]$/, (_, n) => `Show ${n} more`],
  [/^(.+) 晨报快照$/, (_, d) => `Morning brief, ${d}`],
  [/^个，占 (\d+)%$/, (_, n) => `(${n}%)`],
  [/^(\d+) 天以上没消息$/, (_, n) => `Silent for ${n}+ days`],
  [/^(\d+) 天$/, (_, n) => many(n, "day")],
  [/^(\d+) 个投递$/, (_, n) => many(n, "application")],
  [/^(.+) 起一周$/, (_, d) => `Week of ${d}`],
  [/^另有 (\d+) 个没收到投递回执，日期未知，不在图里$/, (_, n) => `${n} more had no receipt, so their dates are unknown and not shown`],
  [
    /^(\d+) 个投递里，(\d+) 个收到了回执以外的邮件，其中 (\d+) 个是拒信。目前没有约好的面试。$/,
    (_, n, m, k) => `Of ${many(n, "application")}, ${m} got more than a receipt and ${k} of those were rejections. No interview is scheduled.`,
  ],
  [/^有 (\d+) 封没能确定属于哪个岗位，没有计入上面的数字。$/, (_, n) => `${many(n, "email")} could not be matched to a job and are not counted above.`],
  [/^全部投递，(\d+) 个$/, (_, n) => `All applications (${n})`],
  [/^(.+) · 共 (\d+) 条$/, (_, t, n) => `${say(t)} (${n})`],
  [/^(.+) 可能收到了(.+)。$/, (_, c, k) => `${c} may have sent this: ${k === "拒信" ? "rejection" : say(k)}. `],
  [/^可能收到了(.+)$/, (_, k) => `may have: ${k === "拒信" ? "rejection" : say(k)}`],
  [/^(\d{4}-\d\d-\d\d) 周(.) (\d\d:\d\d)$/, (_, d, w, t) => `${DAYS[w]} ${d} ${t}`],
  [/^线上 · (.+)（链接见原信）$/, (_, t) => `Online · ${t === "视频面试" ? "video call" : t} (link in the email)`],
  [/^现场 · (.+)$/, (_, t) => `On site · ${t}`],
  [/^来信写的是 (.+)，时区待核对$/, (_, t) => `The email says ${t}, time zone to be checked`],
  [/^没有得到回答：(.+)$/, (_, t) => `No answer: ${t}`],
];
const NAMES = ["placeholder", "title", "aria-label", "data-ask", "data-l", "data-value", "data-name"];

function translate(text) {
  const clean = text.trim();
  if (!clean) return text;
  let out = PHRASES[clean];
  for (const [pattern, write] of PATTERNS) {
    if (out !== undefined) break;
    if (pattern.test(clean)) out = clean.replace(pattern, write);
  }
  // A summary is a list of fixed words, times and names.
  if (out === undefined && clean.includes(" · ")) out = clean.split(" · ").map(say).join(" · ");
  return out === undefined ? text : text.replace(clean, () => out);
}

function visit(root) {
  if (root.nodeType === Node.TEXT_NODE) {
    if (root.parentElement?.closest("pre,textarea,blockquote,script,.question,#lang")) return;
    const next = translate(root.nodeValue);
    if (next !== root.nodeValue) root.nodeValue = next;
    return;
  }
  if (root.nodeType !== Node.ELEMENT_NODE) return;
  for (const name of NAMES) {
    const now = root.getAttribute(name);
    if (now && translate(now) !== now) root.setAttribute(name, translate(now));
  }
  for (const child of Array.from(root.childNodes)) visit(child);
}

if (english) {
  document.documentElement.lang = "en";
  document.title = translate(document.title);
  visit(document.body);
  new MutationObserver((changes) => {
    for (const change of changes)
      for (const node of change.type === "childList" ? change.addedNodes : [change.target]) visit(node);
  }).observe(document.body, { subtree: true, childList: true, characterData: true });
}
