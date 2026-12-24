for (const button of document.querySelectorAll("[data-open]")) {
  button.onclick = () => document.getElementById(button.dataset.open).showModal();
}
for (const button of document.querySelectorAll(".close")) {
  button.onclick = () => button.closest("dialog").close();
}
document.addEventListener("click", async (event) => {
  const button = event.target.closest(".copy");
  if (!button) return;
  const area = button.closest("form").querySelector("textarea");
  try {
    await navigator.clipboard.writeText(area.value);
    button.textContent = "已复制";
  } catch {
    area.select();
    button.textContent = "请手动复制";
  }
});
for (const area of document.querySelectorAll(".material")) {
  const fit = () => {
    area.style.height = "auto";
    area.style.height = area.scrollHeight + 6 + "px";
  };
  fit();
  area.oninput = fit;
  window.addEventListener("resize", fit);
}

for (const button of document.querySelectorAll(".insert")) {
  button.onclick = () => {
    const area = button.closest("form").querySelector("textarea");
    const question = button.parentNode.querySelector("p").textContent;
    if (!area.value.includes(question)) {
      const paragraphs = area.value.split("\n\n");
      paragraphs.splice(Math.max(1, paragraphs.length - 1), 0, question);
      area.value = paragraphs.join("\n\n");
      area.dispatchEvent(new Event("input"));
    }
    button.textContent = "已加入，请保存编辑";
    area.focus();
  };
}

// Draft editors are independent. Saving a version must not discard edits to the other document.
const draftForm = document.querySelector("#draft-form");
if (draftForm) {
  const changed = (form) =>
    Array.from(form.elements).some((field) => field.defaultValue !== undefined && field.value !== field.defaultValue);
  const dirty = () => Array.from(document.querySelectorAll("[data-protect-edits]")).filter(changed);
  const draftStatus = document.querySelector("#draft-status");
  const generate = draftForm.querySelector("button");
  function syncDraftState() {
    const unsaved = dirty().length > 0;
    generate.disabled = unsaved;
    draftStatus.textContent = unsaved ? "有尚未保存的修改，请先保存再生成新版本。" : "";
  }
  document.addEventListener("input", syncDraftState);
  let leaving = null;
  window.addEventListener("beforeunload", (event) => {
    if (dirty().some((form) => form !== leaving)) {
      event.preventDefault();
      event.returnValue = true;
    }
    leaving = null;
  });
  window.addEventListener("pageshow", syncDraftState);
  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (event.submitter?.matches(".drop") && !confirm(tell("删除这题和写好的答案？删除后找不回来。")))
      return event.preventDefault();
    if (event.submitter?.matches(".write")) {
      if (form.hasAttribute("aria-busy")) return event.preventDefault();
      form.setAttribute("aria-busy", "true");
      event.submitter.dataset.label = event.submitter.textContent;
      event.submitter.textContent = "正在起草和核对…";
      form.querySelector("[role=status]").textContent = "一般要半分钟到两分钟，请不要关闭页面。";
    }
    if (form === draftForm) {
      if (dirty().length) {
        event.preventDefault();
        syncDraftState();
        return;
      }
      generate.disabled = true;
      draftStatus.textContent = "正在准备简历和求职信，请稍候…";
      return;
    }
    if (form.matches('form[action="/board/update"],.openq form')) leaving = form;
    if (!form.matches('form[action="/board/edit"]')) return;
    event.preventDefault();
    const panel = form.closest("[data-history]");
    const status = panel.querySelector("[role=status]");
    const fields = Array.from(panel.querySelectorAll("form"));
    if (panel.hasAttribute("aria-busy")) return;
    const data = new FormData(form);
    panel.setAttribute("aria-busy", "true");
    status.textContent = "正在保存…";
    for (const field of fields) {
      field.querySelector("textarea").readOnly = true;
      field.querySelector("button").disabled = true;
    }
    try {
      const response = await fetch(form.action, { method: "POST", body: data });
      if (!response.ok) throw new Error();
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const updated = doc.querySelector('[data-history="' + panel.dataset.history + '"]');
      if (!updated) throw new Error();
      // Keep the original DOM nodes, including any edits in older versions.
      panel.querySelector("details").before(updated.querySelector("details"));
      const area = form.querySelector("textarea");
      area.value = area.defaultValue;
      form.closest("details").open = false;
      status.textContent = "已另存为新版本，原稿仍可查看。";
    } catch {
      status.textContent = "未能确认保存结果。请先复制修改，再检查版本记录。";
    } finally {
      panel.removeAttribute("aria-busy");
      for (const field of fields) {
        field.querySelector("textarea").readOnly = false;
        field.querySelector("button").disabled = false;
      }
      syncDraftState();
    }
  });
}

// On a phone each table row becomes a small list, so every cell carries its column name.
function label(table) {
  const names = Array.from(table.querySelectorAll("thead th"), (th) => th.textContent);
  for (const row of table.querySelectorAll("tbody tr")) {
    Array.from(row.cells).forEach((cell, n) => {
      cell.dataset.l = names[n] || "";
    });
  }
}
document.querySelectorAll("table.stack").forEach(label);

// Read-only questions. Everything is added as text, never as HTML: rows come from mail.
const askForm = document.querySelector("#ask-form");
if (askForm) {
  const chat = document.querySelector("#chat");
  const history = [];
  const names = {
    company: "公司",
    role: "岗位",
    status: "状态",
    applied: "投递日期",
    latest_mail: "最近来信",
    time: "时间",
    place: "地点",
    state: "进度",
    task: "待办",
    due: "截止",
    date: "日期",
    type: "类型",
    subject: "主题",
  };
  const add = (parent, tag, content, name) => {
    const node = document.createElement(tag);
    if (content !== undefined) node.textContent = content;
    if (name) node.className = name;
    return parent.appendChild(node);
  };
  function show(box, table) {
    const fold = add(box, "details");
    fold.open = table.rows.length <= 12;
    add(fold, "summary", table.title + " · 共 " + table.total + " 条");
    if (!table.rows.length) return;
    const grid = add(fold, "table", undefined, "stack");
    const keys = Object.keys(table.rows[0]).filter((k) => k !== "link" && k !== "id");
    const head = add(add(grid, "thead"), "tr");
    for (const k of keys) add(head, "th", names[k] || k);
    add(head, "th", "来源");
    const body = add(grid, "tbody");
    for (const row of table.rows) {
      const line = add(body, "tr");
      for (const k of keys) {
        const cell = add(line, "td", row[k] || "未写明");
        // Names and subjects come from mail and stay as written.
        if (row[k] && ["company", "role", "subject"].includes(k)) cell.translate = false;
      }
      const cell = add(line, "td");
      if (Number.isInteger(row.link)) add(cell, "a", "原信").href = "/event/" + row.link;
    }
    label(grid);
  }
  for (const hint of document.querySelectorAll("[data-ask]")) {
    hint.addEventListener("click", () => {
      if (askForm.querySelector("button").disabled) return;
      askForm.elements.ask.value = hint.dataset.ask;
      askForm.requestSubmit();
    });
  }
  // The first question after a break is slow while the model loads. Start that on the first click.
  askForm.elements.ask.addEventListener(
    "focus",
    () => {
      const data = new FormData(askForm);
      data.set("lang", document.documentElement.lang === "en" ? "en" : "zh");
      fetch("/ask/warm", { method: "POST", body: data }).catch(() => {});
    },
    { once: true },
  );
  askForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = askForm.querySelector("button");
    if (button.disabled) return;
    const question = askForm.elements.ask.value.trim();
    if (!question) return;
    const data = new FormData(askForm);
    data.set("ask", question);
    data.set("history", JSON.stringify(history.slice(-2)));
    add(chat, "p", question, "question");
    const box = add(chat, "div", undefined, "answer");
    const reply = add(box, "p", "正在查…");
    button.disabled = true;
    try {
      const response = await fetch("/ask", { method: "POST", body: data });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail);
      reply.textContent = result.answer;
      for (const table of result.tables) show(box, table);
      if (!result.tables.length) add(box, "small", "这条回答没有查询你的数据");
      history.push([question, result.answer]);
      askForm.elements.ask.value = "";
    } catch (error) {
      reply.textContent = "没有得到回答：" + (error.message || "请稍后重试");
    } finally {
      button.disabled = false;
      askForm.elements.ask.focus();
    }
  });
}

// Hover readout for the dashboard columns. The same numbers are in the table below the chart.
const tip = document.querySelector("#tip");
if (tip) {
  for (const slot of document.querySelectorAll(".columns .slot")) {
    slot.addEventListener("pointermove", (event) => {
      tip.querySelector("b").textContent = slot.dataset.value;
      tip.querySelector("span").textContent = slot.dataset.name;
      tip.hidden = false;
      tip.style.left = Math.min(event.clientX + 12, innerWidth - tip.offsetWidth - 8) + "px";
      tip.style.top = event.clientY - tip.offsetHeight - 10 + "px";
    });
    slot.addEventListener("pointerleave", () => {
      tip.hidden = true;
    });
  }
}

for (const form of document.querySelectorAll('.linkform[action="/board/link"]')) {
  form.addEventListener("submit", async (event) => {
    const button = form.querySelector("button");
    const field = form.elements.link;
    const links = [...new Set(field.value.split(/\s+/).filter(Boolean))];
    if (links.length > 1) event.preventDefault();
    button.disabled = true;
    button.textContent = "正在读取…";
    if (links.length < 2) return;
    // One at a time: the model and the job sites are both shared.
    const list = document.querySelector("#link-progress");
    const failed = [];
    for (const [n, link] of links.slice(0, 20).entries()) {
      button.textContent = `正在读取 ${n + 1}/${Math.min(links.length, 20)}`;
      const line = list.appendChild(document.createElement("li"));
      line.textContent = link + "　正在读取…";
      const data = new FormData(form);
      data.set("link", link);
      let ok = false;
      try {
        const reply = await fetch(form.action, { method: "POST", body: data });
        ok = reply.ok && !new URL(reply.url).searchParams.has("unread");
      } catch {}
      line.textContent = link + (ok ? "　已读取" : "　没读到，请打开网页手动粘贴");
      if (!ok) failed.push(link);
    }
    failed.push(...links.slice(20));
    if (!failed.length) return location.assign("/?view=board");
    // Keep what is left in the box, so nothing the user pasted is lost.
    field.value = failed.join("\n");
    button.disabled = false;
    button.textContent = "再试一次";
    const line = list.appendChild(document.createElement("li"));
    const again = line.appendChild(document.createElement("a"));
    again.href = "/?view=board";
    again.textContent = "查看已读取的岗位";
  });
}
// Come back to the question just worked on, even when a long list starts closed.
if (/^#open-\d+$/.test(location.hash)) {
  const row = document.querySelector(location.hash);
  if (row) {
    row.open = true;
    row.scrollIntoView();
  }
}
window.addEventListener("pageshow", (event) => {
  if (event.persisted)
    for (const form of document.querySelectorAll(".openq form[aria-busy]")) {
      form.removeAttribute("aria-busy");
      for (const button of form.querySelectorAll(".write[data-label]")) button.textContent = button.dataset.label;
      form.querySelector("[role=status]").textContent = "";
    }
  if (event.persisted)
    for (const button of document.querySelectorAll('.linkform[action="/board/link"] button')) {
      button.disabled = false;
      button.textContent = "读取";
    }
});
