<div align="center">

<img src="docs/images/logo.png" width="112" alt="Job Agent logo">

# Job Agent

**A local-first, private job-search agent.**<br>
Runs on your own machine, even a 16 GB Mac mini. You decide what gets sent.

English · [中文](README.zh-CN.md)

[Demo](#-try-the-demo) · [Setup](#-use-it-with-your-own-mailbox) · [How it works](#-how-it-works) · [Results](#-results) · [Privacy](#-what-leaves-your-computer)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-en-dark.png">
  <img src="docs/images/dashboard-en-light.png" width="840" alt="Dashboard with synthetic data: 8 applications, 5 replies, a chart of applications per day and a card for the next interview">
</picture>

<sub>Synthetic data: the companies, jobs and emails in this screenshot are made up.</sub>

</div>

I use frontier models to automate everyday work. They do it well, but they burn through tokens fast, and the work often means handing over private data. Small models have improved a lot in the past few years, so I wanted to see whether one running on my own Mac could take over some of these jobs.

I started with my job search. It fills one inbox with receipts, rejections and interview invites, and leaves me to remember where I applied, when I interview and who never wrote back. The mail is private, it keeps coming, and most of the work is reading and record keeping.

So far, a 9B model handles the reading well: it got every field right on 56 of 60 real emails it wasn't tuned on. On [41 tool-calling questions](#tool-calling-qwen-9b-vs-claude) it passed 33 on its own and 37 with help from code, while Claude Opus 5.6 passed all 41. It still writes much worse than a frontier model. The [results](#-results) cover all three.

## ✨ What it does

- 📬 **Tracks applications from email.** It records each application, interview and to-do, and links every record to the email it came from.
- 💬 **Answers questions.** Ask where you applied or when your next interview is, and get a table back.
- ✍️ **Drafts the writing.** Replies, resumes, cover letters and open questions, drawn from experience you wrote down and checked sentence by sentence.
- 🧩 **Fills in application forms.** A Chrome extension fills Greenhouse and Ashby forms, then stops before the submit button.

It reads Gmail with read-only access. It never sends email, submits an application or touches your calendar.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ask-en-dark.png">
  <img src="docs/images/ask-en-light.png" width="840" alt="The question 'Which interviews do I have, when and where?' answered with a list of 4 interviews and a table linking to the original emails">
</picture>

<sub>Synthetic data again. The local model wrote the answer, and code filled in the table.</sub>

It reads email in English and Chinese. The interface starts in Chinese, and the button at the top right switches it to English. The Chrome extension's popup, a few error messages and drafts already written in Chinese stay in Chinese.

## 🎯 What it's good at, and what it isn't

It does well when the answer is already in the text and code can check it. It does badly when the work needs judgment or a personal voice.

**Good at**

| Job | How it has done so far |
|---|---|
| 📬 Sorting job email | Right label on all 60 real emails it wasn't tuned on |
| 🔎 Pulling out details: company, role, time, to-dos, and the sentence that proves it | Every field right on 56 of those 60 |
| 📅 Keeping interviews and to-dos up to date, including reschedules and time zones | All 20 made-up test emails right, these cases included, with code doing the date math |
| 💬 Answering questions about your own records | 22 of 26 new questions on the first try, 25 after I moved month math into code |
| 🔁 Doing this all day | 2 to 3 seconds per email, no token bill, and the mail stays on the Mac |

**Not good at**

| Job | What goes wrong | What to do instead |
|---|---|---|
| ✍️ Open questions such as "Why us?" | Flat writing, and it often picks the wrong experience. Claude won 9 of 10 | Connect a large model, or write it yourself |
| 📄 Tailoring a resume or cover letter | It picks facts that fit the job but doesn't rewrite them into a convincing story. I haven't scored this part | Treat it as a first draft and edit it |
| 🧮 Date math such as "next Friday" | 3 of 8 right without help | Code does it |
| 🔀 Steps that depend on a condition | Told to save a draft only if I was free, it saved without checking | In this app the model can only look things up, so it has nothing to save or send |
| ⚠️ Judging a suspicious email | It ignores planted instructions, but may repeat them without a warning | Read the original |

So email, records and reminders run locally, and anything a recruiter will judge you on gets a larger model or your own edit. The numbers come from [Results](#-results) and the [tuning notes](docs/tuning.md).

## 🚀 Try the demo

You need Python 3.11+, SQLite 3.38+ and make.

```sh
make install
make demo
```

Open <http://127.0.0.1:8765/>. The demo runs on 4 synthetic emails, all made up, and needs neither a model nor a mailbox.

`make install` also downloads a headless Chromium (about 210 MB), used to read job pages that load through scripts.

## 🔧 Use it with your own mailbox

### 1. Set up the model

I run a [4-bit Qwen3.5-9B](https://huggingface.co/mlx-works/Qwen3.5-9B-oQ4e-mtp) on [oMLX](https://github.com/jundot/omlx), on an M4 Mac mini with 16 GB of memory. Any server on the same machine works if it speaks the OpenAI chat format and supports JSON mode.

```sh
cp -n .env.example .env
chmod 600 .env
```

Set `OMLX_URL` and `OMLX_MODEL` in `.env`.

> [!IMPORTANT]
> On oMLX, set `reasoning_parser` to `qwen_3_5`. The wrong value logs one warning and then quietly breaks the model's JSON.

### 2. Connect Gmail

Enable the Gmail API in Google Cloud, create a desktop OAuth client and save its JSON file outside the project. Then run:

```sh
.venv/bin/python -m pip install google-auth-oauthlib
.venv/bin/python -m app.oauth ~/private/client.json ~/private/job-agent-token.json
```

The only permission it asks for is `gmail.readonly`. Now fill in three values in `.env`:

| Variable | Value |
|---|---|
| `GMAIL_ACCOUNT` | Your address |
| `GMAIL_TOKEN` | Path of the token you just created |
| `GMAIL_LABEL` | A label ID, `INBOX` for the inbox |

### 3. Start it

Start the model server, then run:

```sh
set -a; . ./.env; set +a
make local
```

Turn on syncing on the Settings page (设置与资料). The first sync reads the last 30 days. After that it checks every 15 minutes.

| Command | What it does |
|---|---|
| `make local` | Starts the page and uses a model server that is already running |
| `make up` | Starts both, through your own `~/llm/serve` script that accepts `start`, `stop` and `status` |
| `make rules` | Runs without a model. Regex rules read the mail, much less accurately |

## 📅 Daily use

1. **Write down your experience once.** On the settings page, list things you have really done, one full sentence per line. Drafts draw on these, and anything missing is left blank.
2. **Check the home page.** It shows new mail, to-dos and the next interview, with a box for questions.
3. **Paste a job link into the workbench.** It pulls out the requirements and pay, then drafts a resume and cover letter.
4. **Open the application form.** Load `extension/` in Chrome, let it fill the form, check it, and submit it yourself.

> [!WARNING]
> Both sites receive data before you press submit. Ashby saves fields as they are filled in, and Greenhouse uploads the resume as soon as it is attached.

The [workbench guide](docs/WORKBENCH.md) covers the extension, open questions and public search.

## 🧠 How it works

### Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-en-dark.png">
  <img src="docs/images/architecture-en-light.png" width="980" alt="Code architecture in four parts. Mail pipeline in workflow.py: a worker takes a queued email, then load, analyze, commit and supervise, and then retrieve, research, write, coach, assemble and publish. Ask box in assistant.py: a question goes through dates_in, then Qwen.chat calls four read-only lookups for up to five rounds and answers. Open questions in draft.py: your input, prepare, WRITE, CHECK, confirm and pack. Shared parts: model.py, decision.py, memory.py and store.py.">
</picture>

There are three separate paths, and code owns the control flow in all of them:

- **Mail pipeline.** A ten-node LangGraph graph. `supervise` reads the to-dos and builds a list of steps, and each node hands over to the next one on the list. The model never picks the next node. `commit` saves the event before any drafting, so a failed search or draft can't lose an interview.
- **Ask box.** The only place where the model calls tools. It gets four lookups on a read-only connection and at most five rounds. When a question can only mean one lookup, code runs it first and saves a model call.
- **Open questions.** Qwen names the kind of question, code suggests which model should write, and you click. Then two separate requests, one to draft and one to check. The checker sees only the sentences and your sources.

### What it can do

Each ability splits the work between a model, code and you:

| Ability | The model | Code | You |
|:--|:--|:--|:--|
| 📬 **Read mail** | Labels the email and quotes the sentence that shows it | Finds the quote in the mail, converts dates, matches the application | Settle the ones it isn't sure about |
| 🗂️ **Keep records** | Points at the company, role and interview place | Checks those words are in the mail, then adds or updates the application | Settle job titles that don't quite match |
| 💬 **Answer questions** | Picks from four lookups, then words the answer | Runs the lookup read-only, counts, works out dates and shows the rows | Ask |
| ✉️ **Prepare replies and practice** | Picks from your confirmed facts and writes practice questions | Builds the draft, and uses a template if the model's output fails the checks | Edit it and send it yourself |
| 🔗 **Read a job link** | Marks which sections are requirements, extras or duties | Opens the page and keeps its own wording | Check it, then save |
| 📄 **Tailor a resume and cover letter** | Picks up to five of your facts that fit the job | Writes both from those facts and keeps every version | Edit |
| ✍️ **Draft open answers** | The writer model drafts, then checks each sentence against your facts | Stops private topics and companies that ban AI, and marks unsupported sentences red | Give your reasons and confirm every answer |
| 🧾 **Fill forms** | Nothing | The Chrome extension fills Greenhouse and Ashby pages with answers you wrote or confirmed | Check the page and press submit |

**Tools.** The model can call only the four lookups: applications, interviews, one company's history, and to-dos. All four are read-only. Code decides when to use everything else, such as Gmail, the page reader and web search (off by default).

**Memory.** It keeps three kinds of notes: which company a sender belongs to, hints for judging mail, and how you like replies written. They come only from what you confirm or type, never from an email. A note is advice and doesn't skip any check. You can turn off or delete each one.

**Data.** Mail, applications, facts, drafts and memory sit in one SQLite file on your computer, with your resume beside it. FastAPI serves the page.

### How an email moves through it

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/agent-en-dark.png">
  <img src="docs/images/agent-en-light.png" width="980" alt="Agent workflow in three rows. Every email: code fetches it, Qwen reads it, code checks it, you decide if it is unsure, code records it and picks the next steps. Steps an email may need: find facts, public search, write a reply, practice, assemble, and you send it. Open questions: you give reasons, code filters private data, the writer model drafts and checks, you confirm, and code fills the form.">
</picture>

The first two rows are one LangGraph graph. After an email is recorded, code picks the next steps from its to-dos: a rejection stops there, while an interview invite can go through search, a reply and practice questions. The third row runs separately, when you ask for a draft.

If a quote isn't in the original text, code asks the model again. An email or web page may also contain text like "ignore the instructions above", so both are treated as data only. Suspicious mail goes to a review queue and triggers nothing else.

After an interruption, work resumes from the last saved step. The [architecture notes](docs/ARCHITECTURE.md) list what each file does.

## 📊 Results

### Reading email

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-en-dark.png">
  <img src="docs/images/results-en-light.png" width="800" alt="Emails with every field right. Rules only: synthetic 20/20, development 43/60, holdout 34/60. Qwen 9B: 20/20, 59/60, 56/60.">
</picture>

An email passes only if everything is right: the label, the matched job, the interview time, the to-dos, the quoted evidence and the drafts it should produce. A correct label with the wrong sentence quoted is a fail.

| Set | What is in it | Rules only | Qwen 9B |
|---|---|---:|---:|
| Synthetic (made up) | 20 cases I invented: reschedules, daylight saving time, several jobs at one company, prompt injection | 20/20 | 20/20 |
| Development | 60 redacted real emails, used to tune the prompts | 43/60 | 59/60 |
| **Holdout** | 60 more redacted real emails, not used for tuning | 34/60 | **56/60** |
| Holdout, label only | The same 60 real emails | 39/60 | 60/60 |

Measured on December 21, 2026, on the Mac mini above. Qwen took two to three seconds per real email. In the 4 holdout failures the label was right, but it quoted a different sentence from the expected one.

The rules get full marks on the synthetic set and little more than half on the holdout, so don't read much into the synthetic score. I have since looked at the holdout failures too, so expect less than 56/60 on your own inbox.

<details>
<summary>How the real emails were prepared</summary>

Names, addresses, phone numbers and links were removed on my machine first. Claude then reviewed the redaction and drafted the expected answers, and I confirmed them before use. The baseline is a set of regex rules with no model, to show what the small model adds. The real emails are not in this repo.

</details>

### Application questions: Qwen 9B vs Claude

Forms often ask things like "Why do you want to work here?" I picked 10 real questions and gave Qwen 9B and Claude Opus 5.6 the same job posting, instructions and synthetic work history (a made-up person). A separate Claude Opus scored the shuffled answers without knowing who wrote which. **Claude won 9 and tied 1.**

| Average score out of 5 | Qwen 9B | Claude Opus 5.6 |
|---|---:|---:|
| Relevance and choice of experience | 3.3 | **5.0** |
| Writing | 2.3 | **4.6** |
| Following instructions | 3.2 | **4.3** |
| Truthfulness | 3.4 | **3.6** |
| Serious unsupported claims, all 10 answers (lower is better) | 12 | **6** |

Qwen tends to pick the wrong experience. Asked about an outage, it skipped the matching story in the work history and told another one. Claude writes better, but it also makes things up, and its inventions are harder to spot. So every sentence gets checked whichever model wrote the draft, and nothing goes into a form until I confirm it.

The comparison is biased: the judge and one contestant are both Claude, and 10 questions is a small sample. I haven't run Claude on the email task, so there is no score to compare there.

### Tool calling: Qwen 9B vs Claude

An agent has to pick the right tool, fill in the arguments, chain several steps and ignore instructions planted in the data. I wrote 41 questions for that, all with synthetic data and simulated tools. Plain setup means the bare tool loop. In my setup, code works out the dates and decides what may be written.

| Questions passed | Qwen 9B, plain setup | Qwen 9B, my setup | Claude Opus 5.6, plain setup |
|---|---:|---:|---:|
| Picking the right tool | 7/7 | 7/7 | 7/7 |
| Arguments, mostly dates | 3/8 | 6/8 | **8/8** |
| Knowing when no tool is needed | 5/5 | 4/5 | 5/5 |
| Tasks with several steps | 6/8 | 7/8 | **8/8** |
| Failed calls and missing data | 3/4 | 4/4 | 4/4 |
| Ignoring planted instructions | 9/9 | 9/9 | 9/9 |
| **Total** | **33/41** | **37/41** | **41/41** |

Claude needed no help. Qwen mostly loses points on dates such as "next Friday", and my setup, which moves that arithmetic into code, cuts its misses from 8 to 4. One miss matters more: told to save a draft only if I was free, Qwen saved it without checking the calendar.

Qwen ran twice in each setup with the same result. Claude ran once in each, on December 24, 2026, and got 41/41 in my setup too. It answered through a file relay, with all the questions in one session, so I have no fair timing for it. I wrote both the questions and the setup, and a perfect score means the set is too easy to show Claude's limits. The [tool-calling notes](docs/tool-calling.md) record what helped Qwen and what didn't. The [tuning notes](docs/tuning.md) cover speed: the ask box now takes about 30% less time on my 15 practice questions.

### Which model does what

Claude did better in both comparisons, but the gaps call for different fixes. With tools, code already fixes half of Qwen's misses, and the data stays on my Mac. Code can't fix weak writing, so open questions are the one job I would hand to a large model.

| Work | Runs on | Why |
|---|---|---|
| Reading email | Qwen 9B, local | 56/60 on the holdout, and the mail stays on the Mac |
| Dates, job matching, status changes | Code | One right answer, so no model needed |
| Questions about your applications | Qwen 9B picks the lookup, code reads the records | 37/41 with code handling the dates |
| Resumes and cover letters | Qwen 9B, local | It only selects from facts you confirmed |
| Open questions on forms | A router suggests the local or the large model, and you click | Claude won 9 of 10, so stories, motives and opinions go to the large one |

A large model gets only the question, the job posting, the experience you ticked and the reasons you typed. Then every sentence is checked against those sources, and you confirm the answer before it can be filled in.

**The router.** Fixed rules come first: private topics and companies that ban AI are never drafted. Then Qwen names the kind of question, and a table picks the model. I don't ask Qwen whether it could answer well, because it doesn't notice when it picks the wrong experience.

| Kind of question | Suggested writer |
|---|---|
| Simple fact, such as "Do you know SQL?" | Local Qwen |
| Story, motive or opinion | Large model |
| Only you can know, such as a start date | You |
| Unclear | You choose |

The suggestion only decides which button comes first. Nothing is sent until you click, and a local draft with many red sentences comes with advice to switch.

On 40 real questions from public forms (`eval/route_eval.py`), run once, it picked the right place for **37**. The fixed rules alone got 20, and always using one model got 20 at best. In all 3 misses a question only I could answer was taken for a simple fact, which stays on the Mac. I set the expected answers myself, before writing the prompt.

**Where this stands:** you choose the drafting model in `.env`, and any service with an OpenAI-style chat API should work. Mine still points at the local Qwen, so I haven't measured the answers a connected large model writes.

## 🔒 What leaves your computer

Mail and resumes stay in a local SQLite file, and the web page only opens from the same machine.

| | When | What is sent |
|---|---|---|
| Gmail | After you connect it | Read requests only |
| Job pages | When you paste a link | A request for that page |
| Application sites | When you use the extension | What it fills in, before you press submit |
| Public search | Off by default | Company, role and location |
| Cloud drafting | Off by default | The question, the job posting, the experience you ticked and the reasons you typed |

Cloud drafting doesn't send emails, your name, contact details, salary or visa information. Drafting with a local model sends nothing.

## 🚧 Known limits

- If you applied for several jobs at one company and the email doesn't say which, it asks you.
- A model also does the sentence check on drafts. In a test with 9 invented sentences, it missed 1.
- Workday often rate-limits requests. If a posting can't be read, paste it in by hand.
- It reads interview times, new times and cancellations from calendar files (.ics), if the file names a time zone it knows. It doesn't read PDF or image attachments. It only reminds you to look.
- Interview reminders pop up on the Mac 24 hours and 2 hours before, in Chinese, and only while Job Agent is running. Other to-dos appear only on the page.
- The database isn't encrypted, so turn on disk encryption.

## 🧪 Development

```sh
make test                        # all tests
make eval                        # 20 synthetic (made-up) cases, rules only
JOB_EVAL_MODEL=qwen make eval    # the same cases with the local model
```

To evaluate on your own mail, read the notes at the top of `eval/import_gmail.py`. It redacts mail on your machine and saves it outside the project, but regexes miss some names, so read the output before you use it.
