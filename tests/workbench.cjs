const { chromium } = require("playwright"),
  { spawn } = require("node:child_process"),
  assert = require("node:assert/strict");
(async () => {
  const web = spawn(
    ".venv/bin/python",
    [
      "-c",
      `
import tempfile, socket, uvicorn
from pathlib import Path
from app import web
with tempfile.TemporaryDirectory() as d:
 web.PATH=Path(d)/"smoke.db"
 web.MODE="rules"
 web.DEMO=False
 sock=socket.socket()
 sock.bind(("127.0.0.1",0))
 print(sock.getsockname()[1],flush=True)
 uvicorn.Server(uvicorn.Config(web.app,log_level="warning")).run(sockets=[sock])
`,
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  try {
    const port = await new Promise((resolve, reject) => {
      web.stdout.once("data", (b) => resolve(b.toString().trim()));
      web.once("error", reject);
      web.once("exit", () => reject(new Error("临时网页启动失败")));
    });
    const browser = await chromium.launch({
      headless: true,
      executablePath: process.env.CHROMIUM_PATH,
    });
    try {
      const p = await browser.newPage();
      p.setDefaultTimeout(5000);
      const url = "http://127.0.0.1:" + port;
      const errors = [];
      p.on("pageerror", (e) => errors.push(String(e)));
      p.on("response", (r) => {
        if (r.status() >= 400) errors.push(r.url());
      });
      for (let retry = 0; ; retry++) {
        try {
          await p.goto(url);
          break;
        } catch (err) {
          if (retry >= 10) throw err;
          await new Promise((resolve) => setTimeout(resolve, 100));
        }
      }
      await p.locator("header .boardlink").click();
      await p.locator("header [data-open=settings]").click();
      await p.locator("#settings [name=facts]").fill("Built Python APIs for search.");
      await p.getByText("本人确认的填表资料与简历抬头").click();
      await p.locator("#settings [name=firstName]").fill("Ada");
      await p.getByText("保存资料", { exact: true }).click();
      await p.locator("header .boardlink").click();
      await p.locator("[data-open=add]").click();
      for (let [k, v] of Object.entries({
        company: "Acme",
        role: "Senior Software Engineer",
        req_id: "ENG-250",
        description: "Develop Python APIs.",
      }))
        await p.locator("#add [name=" + k + "]").fill(v);
      await p.getByText("保存到工作台").click();
      await p.getByText("生成草稿", { exact: true }).click();
      await p.locator('[aria-label="简历"]').waitFor();
      assert.match(await p.locator('[aria-label="简历"]').inputValue(), /Built Python/);
      assert.equal(await p.locator('[aria-label="扩展资料"]').inputValue(), '{"firstName": "Ada"}');
      const resume = p.locator("[data-history=resume] textarea").first();
      const letter = p.locator("[data-history=letter] textarea").first();
      await resume.fill("First manual resume");
      await letter.fill("Unsaved letter");
      assert.equal(await p.locator("#draft-form button").isDisabled(), true);
      for (const kind of ["resume", "letter"]) {
        const panel = p.locator("[data-history=" + kind + "]");
        await panel.getByText("另存编辑", { exact: true }).first().click();
        await panel.getByText("已另存为新版本", { exact: false }).waitFor();
        assert.equal(await panel.locator("textarea").count(), 2);
        assert.equal(await resume.inputValue(), "First manual resume");
        assert.equal(await letter.inputValue(), "Unsaved letter");
      }
      assert.equal(await p.locator("#draft-form button").isEnabled(), true);
      await p.reload();
      assert.equal(await resume.inputValue(), "First manual resume");
      assert.equal(await letter.inputValue(), "Unsaved letter");
      for (const view of ["detail", "list"]) {
        for (const width of [1280, 390]) {
          await p.setViewportSize({ width, height: 900 });
          assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width);
          if (process.env.SCREENSHOT_DIR)
            await p.screenshot({
              path: process.env.SCREENSHOT_DIR + "/" + view + width + ".png",
            });
        }
        if (view === "detail") await p.locator("a.back").click();
      }
      assert.deepEqual(errors, []);
      console.log("OK 1280px/390px, add, profile, draft, no errors");
    } finally {
      await browser.close();
    }
  } finally {
    web.kill("SIGTERM");
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
