const HOME = "http://127.0.0.1:8765";
const $ = (id) => document.getElementById(id);
const say = (text) => ($("state").textContent = text);
function add(parent, tag, text, cls) {
  const el = parent.appendChild(document.createElement(tag));
  el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function list(title, rows) {
  if (!rows.length) return;
  add($("result"), "h2", `${title}（${rows.length}）`);
  const ul = add($("result"), "ul", "");
  for (const r of rows) {
    const li = add(ul, "li", "");
    add(li, "b", r.q);
    add(li, "span", r.a);
  }
}
async function start() {
  $("pair").hidden = $("ready").hidden = true;
  const { key } = await chrome.storage.local.get("key");
  if (!key) {
    say("还没有连接 Job Agent。");
    $("pair").hidden = false;
    return;
  }
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  let reply;
  try {
    reply = await fetch(`${HOME}/extension/pack?url=${encodeURIComponent((tab.url || "").split(/[?#]/)[0])}`, {
      headers: { "X-Job-Agent-Key": key },
    });
  } catch {
    return say("连不上 Job Agent。请先在电脑上启动它（make up）。");
  }
  if (reply.status === 403) {
    say("配对码不对，请重新输入。");
    $("pair").hidden = false;
    return;
  }
  if (!reply.ok) return say("请打开 Greenhouse 或 Ashby 的职位申请页再点我。");
  const pack = await reply.json();
  say(pack.job ? `${pack.job.company} · ${pack.job.role}` : "这个岗位不在工作台里，仍然可以填写。");
  const notes = $("notes");
  if (pack.applied_here.length) add(notes, "p", `你在这家公司投过：${pack.applied_here.join("、")}`, "warn");
  if (pack.job?.flags.length) add(notes, "p", pack.job.flags.join("；"), "warn");
  if (!Object.keys(pack.contact).length) add(notes, "p", "还没有填联系方式。", "warn");
  add(
    notes,
    "p",
    pack.resume ? `简历：${pack.resume.name}` : "还没有保存简历，附件要你自己上传。",
    pack.resume ? "" : "warn",
  );
  if (pack.letter) add(notes, "p", "会附上你确认过的求职信。");
  if (pack.own.length) add(notes, "p", `会填入你为这个岗位确认过的 ${pack.own.length} 条开放题答案。`);
  $("ready").hidden = false;
  $("open").onclick = () => questions(tab, pack, key);
  $("learn").onclick = () => remember(tab, pack, key);
  $("fill").onclick = async () => {
    $("fill").disabled = true;
    $("result").textContent = "";
    say("正在填写…");
    try {
      const [{ result }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: fillForm,
        args: [pack],
      });
      if (!result || result.problem) throw new Error(result?.problem);
      say(`填好 ${result.filled.length} 处，还有 ${result.todo.length} 处要你处理。请核对后自己提交。`);
      list("要你处理，页面上已标黄", result.todo);
      list("已填写，请核对", result.filled);
      list("原来就有内容，没有改动", result.kept);
    } catch (e) {
      say(e?.message || "没能填写。请刷新页面再试。");
    } finally {
      $("fill").disabled = false;
    }
  };
}
/** Shows the open questions on the page; the ticked ones go to this job on the workbench. */
async function questions(tab, pack, key) {
  $("result").textContent = "";
  if (!pack.target) return say("这个岗位不在工作台里。请先在工作台粘贴它的链接，再回来读题。");
  const board = () => chrome.tabs.create({ url: `${HOME}/?view=board&target=${encodeURIComponent(pack.target)}#open` });
  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: fillForm,
      args: [pack, "open"],
    });
    if (!result || result.problem) throw new Error(result?.problem);
    if (!result.open.length) return say("这一页没有新的开放题。");
    say("勾选要放进工作台的题。");
    const boxes = [],
      ul = add($("result"), "ul", "");
    for (const r of result.open) {
      const label = add(add(ul, "li", ""), "label", "");
      const box = add(label, "input", "");
      box.type = "checkbox";
      box.checked = r.sure;
      add(label, "span", r.q);
      boxes.push([box, r]);
    }
    const send = add($("result"), "button", "放进工作台");
    send.onclick = async () => {
      const items = boxes.filter(([box]) => box.checked).map(([, r]) => ({ q: r.q, max: r.max }));
      if (!items.length) return say("还没有勾选。");
      send.disabled = true;
      try {
        const reply = await fetch(`${HOME}/extension/questions`, {
          method: "POST",
          headers: { "X-Job-Agent-Key": key, "Content-Type": "application/json" },
          body: JSON.stringify({ url: tab.url.split(/[?#]/)[0], items, ai: result.ai }),
        });
        const body = await reply.json();
        if (!reply.ok) throw new Error(body.detail);
        $("result").textContent = "";
        say(`放进了 ${body.saved} 题。在工作台写好并确认后，回来点「填写这一页」。`);
        if (body.forbids)
          add($("result"), "p", `页面上写着：${body.forbids} 所以这个岗位不用大模型起草，请自己写。`, "warn");
        add($("result"), "button", "打开工作台").onclick = board;
      } catch (e) {
        send.disabled = false;
        say(e instanceof TypeError ? "连不上 Job Agent，没有保存。" : e?.message || "没有保存。");
      }
    };
  } catch (e) {
    say(e?.message || "没能读取。请刷新页面再试。");
  }
}
/** Shows what the user typed on the page; only what they leave ticked is saved. */
async function remember(tab, pack, key) {
  $("result").textContent = "";
  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: fillForm,
      args: [pack, true],
    });
    if (!result || result.problem) throw new Error(result?.problem);
    const rows = result.learn;
    say(rows.length ? "勾选要记住的，下次遇到同样的问题会自动填。" : "没有新的答案要记。");
    const boxes = [];
    if (rows.length) {
      const ul = add($("result"), "ul", "");
      for (const r of rows) {
        const label = add(add(ul, "li", ""), "label", "");
        const box = add(label, "input", "");
        box.type = "checkbox";
        box.checked = r.sure;
        const text = add(label, "span", "");
        add(text, "b", r.q);
        add(text, "span", { yes: "是", no: "否" }[r.key && r.a] || r.a);
        boxes.push([box, r]);
      }
      const save = add($("result"), "button", "保存选中的答案");
      save.onclick = async () => {
        const items = boxes
          .filter(([box]) => box.checked)
          .map(([, r]) => (r.key ? { key: r.key, a: r.a } : { q: r.q, a: r.a }));
        if (!items.length) return say("还没有勾选。");
        save.disabled = true;
        try {
          const reply = await fetch(`${HOME}/extension/answers`, {
            method: "POST",
            headers: { "X-Job-Agent-Key": key, "Content-Type": "application/json" },
            body: JSON.stringify({ items }),
          });
          const body = await reply.json();
          if (!reply.ok) throw new Error(body.detail);
          for (const x of items) x.key ? (pack.answers[x.key] ||= x.a) : pack.more.push([x.q, x.a]);
          $("result").textContent = "";
          say(`记住了 ${body.saved} 条。可以在「申请工作台 → 申请资料」里修改或删除。`);
        } catch (e) {
          save.disabled = false;
          say(e instanceof TypeError ? "连不上 Job Agent，没有保存。" : e?.message || "没有保存。");
        }
      };
    }
    list(
      "不会记住",
      result.skipped.map((r) => ({ q: r.q, a: r.why })),
    );
  } catch (e) {
    say(e?.message || "没能读取。请刷新页面再试。");
  }
}
$("pair").addEventListener("submit", async (event) => {
  event.preventDefault();
  await chrome.storage.local.set({ key: $("code").value.trim() });
  start();
});
start();
