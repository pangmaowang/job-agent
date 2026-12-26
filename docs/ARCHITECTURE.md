# Architecture notes

English · [中文](ARCHITECTURE.zh-CN.md)

## Principles

1. The model reads, and code decides what happens. Evidence from the model must be found in the original text. Code handles dates, job matching, task status and search permission.
2. Text meant for other people uses only facts you confirmed, with placeholders for what is missing. Practice questions are labelled as made up, and outside sources are cited only after they are checked.
3. Results are saved before the later steps run. A failed model call or search can't lose an interview or task that was already found.
4. Your edits come first. Generating again never overwrites text you changed.

## How an email is processed

```text
Saved event ──────────────────────────────┐
New email → read and check → save job and to-dos ─┴→ choose steps
                                          ├─ no to-dos → end
                                          └─ find your matching facts
                                               → search interview reports (clear interviews only)
                                               → write (if the to-dos need it)
                                               → coach (if the to-dos need it)
                                               → assemble and save for your review
```

LangGraph runs the workflow one step at a time in a single process, with one shared local model client. SQLite is the only place where state is kept. A retry starts from the saved event and doesn't change the job's status again. While the model server is away, mail waits and is tried again every minute, without using up its three attempts. Gmail sync also keeps trying, at most one sync interval apart. LangSmith tracing is explicitly turned off.

Rejections, cancellations, job recommendations, suspicious mail and mail that matches no application never trigger search or drafting.

Facts are matched by sparse search on Chinese and English terms and Chinese character pairs, without an embedding model. Past mail affects only the order. It is never used as evidence for a current schedule or a fact about you. Fields such as salary and work permission stay out of the prompt, and code puts them in the draft.

## Modules

| Purpose | Files |
|---|---|
| Web pages, routes, background worker | `app/web.py`, `app/templates/`, `app/ui.js`, `app/english.js` (English interface text), `app/style.css` |
| Database and queue | `app/store.py` |
| Read-only Gmail sync, older Brave search | `app/services.py`, `app/oauth.py` |
| Reading mail, evidence, dates and calendar files | `app/decision.py`, `app/dates.py`, `app/invite.py`, `app/model.py` |
| Workflow and documents | `app/workflow.py`, `app/knowledge.py`, `app/generation.py`, `app/materials.py` |
| Automatic records and memory | `app/ledger.py`, `app/memory.py` |
| Ask box and dashboard | `app/assistant.py`, `app/daywords.py`, `app/dashboard.py` |
| Workbench and job pages | `app/board.py`, `app/posting.py`, `app/browser.py` |
| Public search | `app/public_web.py`, `search/` |
| Application details and open questions | `app/apply.py`, `app/draft.py`, `app/route.py` |
| Chrome extension | `extension/` |
| Evaluation | `eval/`, `app/evaluate.py`, `app/eval_adapter.py`, `app/benchmark.py` |

## Safety

- **Emails and web pages are untrusted.** Mail that says "ignore the instructions above" or asks for a password goes to the review queue and triggers nothing else.
- **Web requests.** Forms carry a one-time token created at startup, and only local hostnames are accepted. The extension reads your details with a pairing code.
- **Job pages.** All browser traffic goes through the program's own gate, which allows only public HTTPS addresses and can't reach this computer or the local network.
- **Ask box.** Code runs the lookup itself when the question is plain. It uses a read-only database connection and has no tool that writes, sends mail or goes online.
- **Form filling.** The extension enters only prepared answers, blocks the submit event and never clicks submit. Identity questions, consent terms, signatures and captchas are left to you.

## Evaluation

`eval/` holds 20 synthetic cases, their answers and a scorer. Searches and outside actions are simulated, so an evaluation never goes online or changes anything. After changing a prompt, run both the rules mode and the model mode. Don't change the answers or scoring rules to suit the code.

Each run records a digest of the code, the model settings, the time per case and the predictions, so versions can be compared.
