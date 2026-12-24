# Job Agent workbench

English · [中文](WORKBENCH.zh-CN.md)

Run `make rules` in the project folder and open the [workbench](http://127.0.0.1:8765/?view=board). If the local oMLX server is already running, you can use `make local` instead. The two modes keep separate SQLite databases, and the workbench tables are created the first time you open it. Demo mode still uses its own isolated samples. Don't run two processes in the same mode at once.

The button at the top right switches the interface to English. This guide uses the English names. The extension's popup is only in Chinese, so its buttons appear here with a translation.

## Prepare an application

1. Open **Settings** and enter project facts you are happy to share, one per line. For English documents, write the facts in English. Under **Contact details for forms and the resume header**, enter only the details you want on application pages.
2. Paste a resume you have checked into **Base resume** on the workbench. Put `[PROJECTS]` where the matching experience should go. Without that marker it is added at the end. Without a base resume, you get a text draft with placeholders for education and work history. Existing Word and PDF files are never read or changed.
3. Choose **Add job**, then enter the company and role and paste the requirements, one per line. For a job from the search list, open the original posting first, check the name and save its description. A search snippet is used only for local matching and can't stand in for the description.
4. Save the requirements, then click **Write drafts**. **What the draft is based on** shows the facts, base resume and job description lines behind it. **Save as new version** saves only the current document, and unsaved changes to the other one stay on the page. Save everything before you draft again. The download button exports the saved plain text. A new draft always starts from the latest base resume and confirmed facts, and older versions stay available. Check the grammar, repeated paragraphs and every placeholder.
5. After you apply, open **Record it after you apply** on the job page, check the job number and record it. This only marks the job as applied on your computer. The email and job pages link to each other.

The local model can only choose from numbered facts, five at most. Local search picks up to 12 candidate facts and 8 lines of the job description, each no longer than 400 characters. If the description, facts, model or model output isn't usable, the program falls back to local matching or placeholders. Your base resume, contact details and private answers never go into this prompt, and it doesn't learn from your edits. Your details and every version sit in an unencrypted database on your computer, and deleting that mode's database deletes them too.

## Chrome form filler

It fills forms and never submits them. Answers come only from **Application details** and from open answers you confirmed. No model runs while it fills.

### Set it up once

1. In **Application details**, enter your contact details, upload your resume as a PDF (5 MB or less) and answer the common questions. It won't answer a question you left blank.
2. Open `chrome://extensions`, turn on Developer mode, choose **Load unpacked** and select the project's [extension folder](../extension). Reload it there after you update the code.
3. Create a pairing code under **Connect the Chrome form filler** and paste it into the extension's popup. You only do this once. A new code cancels the old one.

### For each application

1. Click **Apply** on the job page in the workbench. On the application page, click the extension's icon, then **填写这一页** (Fill this page).
2. Deal with the questions marked yellow, check every answer and submit the form yourself. On a form with several steps, click it again at each step.

### Remember answers you typed

After you finish the yellow questions, open the extension again and click **记住我手填的答案** (Remember what I typed). It reads the page and lists answers it hasn't saved. The ones you tick are filled in the next time the same question comes up. Short answers are ticked already, and long ones you tick yourself.

- Answers that match a fixed field, such as legal name, employer, school or US work permission, are saved there. The rest are saved under **Other questions** with the original wording, up to 200. You can change or delete all of them in **Application details**. A fixed field you already filled in is never overwritten.
- It doesn't remember personal details, declarations, consent terms or work permission questions outside the fixed fields. It also skips questions whose answer may change by company, such as why you want to join, salary, start date, relocation and office days. The popup lists what it skipped and why.
- If the extension saves an answer while **Application details** is open, refresh that page before you save it.

### What it does and doesn't fill

- It works on standard job pages at `job-boards.greenhouse.io`, `boards.greenhouse.io` and `jobs.ashbyhq.com`. Fill in forms embedded in a company's own site, and all other sites, by hand.
- **The site may receive your answers while the form is being filled.** In my tests, Ashby saved answers as they went in and Greenhouse uploaded the resume as soon as it was attached, both before submitting.
- It doesn't change fields that already have content. Race, gender, disability, veteran status, criminal record, consent terms, signatures and captchas are always left to you. So are questions about work permission outside the US, questions that ask two things at once, and questions whose options don't match.
- Your work permission and visa answers are for the US. If the question doesn't mention the US and the page doesn't show that the job is there, it leaves them to you. If the job isn't only in the US, it also leaves salary, office days and relocation.
- Preferred name, legal name, current employer and title, school, degree and major are filled only when the whole question asks for that one thing. They are never guessed from your contact details. Write your legal name as it appears on your ID.
- "Do you live in the United States (or Canada or Mexico)?" is answered from your country, and only with "yes" when that country is the United States. Whether you have worked at the company before is always left to you.
- Some job links jump to the company's own site or are no longer live. Neither can be filled.
- A cover letter is attached only if you edited and saved it and no placeholders are left.
- While it fills, it blocks the page's submit event, and it never clicks a submit button. Remembering answers only reads the page.
- Its permissions are activeTab, scripting, storage and access to Job Agent on your computer. It reads your details from your computer using the pairing code, without the clipboard, and stores only that code.

## Open questions: draft, check, confirm

Questions like "Why us?" are handled under **Open questions** on the job page.

1. On the application page, open the extension and click **读出开放题** (Read open questions), tick the ones you want and send them to the workbench. The job has to be in the workbench first. You can also paste a question on the job page.
2. Write a sentence or two with your real reasons and tick the experience to use. It comes from **Your confirmed experience** in **Settings**. Full sentences that start with "I" are checked more accurately. A question about your motives isn't drafted until you give a reason.
3. The page says what kind of question it is and which model suits it. With both a local and a large model set up there are two buttons, and the suggested one comes first. Click one to draft. After the model writes the answer, a second request checks each sentence. Claims without support, and numbers that aren't in your facts, are marked red. If the check doesn't finish, everything is marked red.
4. Edit the draft and click **Confirm for filling in**. Change or delete each red sentence, or tick **True, keep it**. If you edit it later, confirm it again.
5. Go back to the application page and click **填写这一页** (Fill this page). It fills only answers confirmed for this job, never uses them for another company and never submits.

Drafting is off by default. To turn it on, set `WRITER_URL`, `WRITER_MODEL` and `WRITER_KEY` in `.env` and restart. `WRITER_EXTRA` holds settings that only one provider uses, as JSON. The client is the open-source `openai` library, so changing services means changing only these settings. When `WRITER_URL` is a remote service, the local Qwen from `OMLX_MODEL` stays available as the second writer. Without a model, you can still write, confirm and fill in your own answers.

- **Sent, only when you click the large model's button:** the question, the public job description without salary, visa or contact details, the experience you ticked and the reasons you wrote.
- **Not sent:** email, your name, contact details, salary, visa details and experience you didn't tick. If your reasons or experience contain any of these, it refuses to draft.
- **Not drafted:** questions about personal details, salary or legal declarations, and jobs whose page, question or description says not to use AI. It finds that rule by its wording and can miss it, so check the company's policy before you apply.
- A model also does the checking, and it misses things. Read the answer yourself before you fill it in.
- DeepSeek, checked on December 23, 2026: its privacy policy says data is stored in China and input may be used for training, and that you can opt out by email. Its API platform terms don't say whether API content is used for training or how long it is kept.

## Free public search (optional)

It is off by default. Start Docker first and make sure nothing else uses port 8787. Then run this in the project folder:

```sh
make search
curl -fsS http://127.0.0.1:8787/healthz
```

The container takes a few seconds to start, and the first run downloads its image. Compose uses the image digest I tested, creates a random local key at each start and listens on 127.0.0.1:8787. To stop, turn SearXNG off in the workbench and then run `make search-stop`. A request already under way may still return after that. The setting is checked before the next one.

- **Find jobs.** Turn on public search, save, then click **Search now** or turn on the daily search. The defaults are the United States, Senior and Staff Software Engineer, the last 24 hours, and 08:00 in the workbench's time zone. You can change the place and time, search the last 7 days and enter up to four job titles. The daily search needs the web app running, and catches up after sleep or a restart on the same day. After a failure it tries again in 2 and then 4 minutes, three tries in all, and then you can retry by hand. The workbench removes tracking parameters and duplicates, leaves out jobs it can tell you applied to, and sorts by matching skills. Place and time depend on the search engines. A job without a date is marked unknown, and saved jobs stay. Check the location and whether the job is still open.
- **Research a job.** On the job page, enter the public company name and a general job title, then confirm. It searches interviews, technology and pay separately, then uses a fixed word list to look for another source on each. The report lists visit times, publication dates, quotes, full-text or snippet excerpts, experience of yours that may fit, shared topics and differences in pay figures. Two sites may still carry the same article. Judge its inferences and practice questions yourself. If it finds no usable source, it says so. It reads only public HTTPS pages, doesn't follow redirects and skips pages that need a login, have query parameters or can't be verified. It doesn't run page scripts.
- **Interview mail.** To use SearXNG in the email workflow too, set `PUBLIC_PAIRS='[["Acme","Data Engineer"]]'` before you start and tick the interview mail option. It searches only for the companies and roles on that list, and for known interview rounds. This workflow still uses snippets. The older Brave search has its own switch, and SearXNG is used first when both are on. To turn public search off completely, turn off both.
- **What others can see.** Search engines may see the company, place, role, interview round and public search terms. Sites it reads see your IP address. Your skills and details are used only on your computer. The search box is for public words. It rejects common private formats such as numbers, domains and email addresses, but can't recognise every name or internal code. Don't paste email, resumes, tokens, private numbers or links into it.

## Tests

`make test` runs the Python tests and `make eval` runs the built-in offline evaluation. With a local model set up, run `JOB_EVAL_MODEL=qwen make eval`. Searches in the evaluation are always simulated.

The form-filling tests are part of `make test`. To run them alone, use `make test-extension`. They use mock application pages and don't go online. The workbench browser test needs Node.js, a Playwright that Node can load, and Chromium. Set `NODE_PATH` for the dependency folder and `CHROMIUM_PATH` for the browser if needed, then run `make test-workbench`. It uses a temporary database and a free local port, and never sends a real application.
