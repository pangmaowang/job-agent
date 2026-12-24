# Tuning the model server and the ask box

English · [中文](tuning.zh-CN.md)

Two rounds on December 24, 2026, with Qwen3.5-9B on the M4 Mac mini (16 GB). Each change had to keep the scores and save time, or it was dropped. All mail and questions for the ask box are synthetic.

## Round 1: the model server

Most of what Job Agent asks for is quotes from an email. oMLX can draft a quote by copying from the prompt, and the model then checks the draft, so a wrong copy is thrown away. By default it starts copying after 12 matching tokens, which is already most of a short quote. I lowered that to 4.

| Set | Passed before → after | Time before → after |
|---|---|---|
| 20 synthetic emails | 20 → 20 | 99 → 92 s |
| 60 real emails, used for tuning | 59 → 59 | 114 → 105 s |
| 60 real emails, holdout | 56 → 56 | 121 → 115 s |

All 120 real emails gave exactly the same output. Each time is one run. The first synthetic run after the change also took 99 s, right after a restart and with other tests running beside it.

## Round 2: the ask box

1. **Code runs the obvious lookup.** "How many interviews do I have?" can only mean one thing, so code fetches the list and the model just answers. That saves one of two model calls. Questions with a date, a condition or a request to change something still go to the model.
2. **The reminder sits beside the data.** The instructions already said not to repeat a long list, because the page shows it. The model overlooked that. The same sentence next to the result works.
3. **The model wakes up early.** Clicking into the box loads the model and its instructions while you type.
4. **Code works out months.** The model turned "January" into the wrong year and "the first week of December" into December 8–14. Code now handles whole months and parts of them. It also counts companies, because the model had called 8 jobs "8 companies".

| Ask box | Before | After |
|---|---|---|
| 15 practice questions | 15 passed, 100.6 s | 15 passed, 70.2 s |
| 26 held-back questions, before fix 4's month part | 22 passed, 117.9 s | 22 passed, 105.9 s |
| First question after a restart | 9.1 s | 3.4 s, if you type for about 5 s |

The month fix came from reading the held-back failures, so that set can no longer judge it. With the fix it passes 25 of 26, for reference only. Eight new questions about months and senders, written before the fix first ran, all passed.

## After round 2: English prompts

The fixed instructions are now all in English. Scores stayed the same: 20/20, 59/60 and 56/60 on email, 15/15 on the practice questions. Two things went wrong on the way:

- **English labels in the data.** Giving the model English status words for a Chinese question mixed the two languages in its answers. The data now follows the language of the question.
- **English examples.** The model sometimes copied their language, failed the check and wrote everything twice (about 30 s instead of 7). Code now names the output language at the end of each input.

## Tried or ruled out

| Idea | Result |
|---|---|
| Keep the email in one conversation for both extraction steps | Slower (81.3 s against 74.6 s), and only 18 of 24 answers stayed the same |
| Copy after 3 tokens, or copy longer pieces | No clear difference from 4 |
| Prefill on the Neural Engine | Not tested. It needs blocks of 1,024 tokens, and a new email adds about 150 |
| 8-bit activations for prefill | Not tested. oMLX's notes say it helps only on M5 and newer, and it changes the numbers |

## Still wrong

- Asked what a suspicious email said, the model repeats the instruction hidden in it without a warning. It doesn't follow it.
- With a filter such as "early December", it may still list every row under a table that already shows them.

## Reading

I read search summaries of the papers, not the full texts.

- [Prompt lookup decoding](https://github.com/apoorvumang/prompt-lookup-decoding): draft by copying from the prompt → round 1.
- [Speculate Wide, Answer Narrow](https://arxiv.org/abs/2612.00940) and [PASTE](https://arxiv.org/abs/2603.18897): start likely tool calls before the model asks → code-run lookups and the early wake-up.
- [LLM optimizations on Apple Silicon](https://arxiv.org/abs/2610.31479): copying from the prompt only about breaks even in general use. It pays off here because the output is mostly quotes.

## Run it

```bash
.venv/bin/python eval/ask_eval.py mail /tmp/ask.sqlite
.venv/bin/python eval/ask_eval.py ask /tmp/ask.sqlite
```

Use `sealed` or `months` in place of `ask` for the other two sets. The copy setting lives in the server's start script, outside this repository.
