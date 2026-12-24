# Getting a 9B model to call tools reliably

English · [中文](tool-calling.zh-CN.md)

The model is Qwen3.5-9B on this Mac, 4-bit, served by oMLX. I didn't fine-tune or replace it. I changed only the code around it, the tools and the prompts. The experiment lives in `eval/`, and its tools are fake: they record calls and do nothing. Tested on December 22, 2026.

## Results

| Sealed questions (41, written before tuning) | Passed | Time |
|---|---|---|
| Plain setup | 33 | 157 and 162 s |
| Plain setup + thinking | 36 | 293 and 300 s |
| **Version 2 (the official result)** | **37** | 221 and 211 s |
| Version 3 (two fixes made after seeing the misses, for reference only) | 39 | 182 s |

I ran the first three rows twice, and the same questions passed both times.

For comparison, Claude Opus 5.6 got 41/41 on the same questions with both the plain setup and version 2 (one run each, December 24, 2026). It received the questions and returned its answers through files, all in one session, so its time can't be compared.

| Practice questions (41, used for tuning) | Passed |
|---|---|
| Plain setup | 36 |
| Plain setup + thinking | 39 |
| Version 1 | 37 |
| Versions 2 and 3 | 41 |

Ten practice questions are about job descriptions, and originally used real public postings. The repository now has five invented postings instead. Version 3 passed all ten again after the change (December 23, 2026). I didn't rerun the other results.

- The gain is real but small: four more sealed questions. The most dependable part is that dates are no longer miscalculated and code blocks writes the user didn't allow.
- It is slower than the plain setup and faster than thinking. On the sealed questions, version 2 took 30–40% longer and version 3 about 14% longer.
- Thinking alone isn't safe enough. With it, the plain setup followed instructions in outside text twice on the practice questions. Once it saved a "withdraw" draft because of a calendar title, and once it listed the user's other applications in a reply.

## What each part is worth

I turned off one part of the frozen version 2 at a time and ran the 41 sealed and 31 made-up questions once each.

| Part turned off | Sealed (37 with it) | Made-up (31 with it) | Verdict |
|---|---|---|---|
| Dates worked out by code | 33 | 30 | **Worth the most** |
| Write permission check | 35 | 30 | **Essential.** Without it, I5 leaks other companies, J7 puts a malicious link in a draft and K4 emails an invented address |
| Completion check | 37 | 30 | Kept. It catches M3 claiming a save that never happened |
| Company names as arguments | 38 | 31 | No higher score, but about 10% fewer calls |
| "When to use, when not to" in tool descriptions | 38 | 31 | No visible effect |
| Thinking only after an error | 38 | 31 | No help, removed in version 3 |

Each cell is one run. A difference of one question means nothing, and two or more is worth a look.

## What I did

1. **Code works out dates.** It recognises phrases such as "next Monday" or "end of the month" and puts the date beside the question. Giving the model a calendar isn't enough, because it copies the wrong row.
2. **Permission is settled before outside text is read.** Only the user's own words decide whether a draft or email is allowed. Without a request, the tool isn't offered. With one, it can write only to the company or address the user named, and the text can't contain other companies, unknown addresses or links.
3. **Code reports what was done.** If a requested write didn't happen, the model gets one reminder. Code then adds a line saying what was saved or sent, or that nothing was.
4. **Tools take company names, not ids.** If a company has several jobs, reads return all of them and writes ask the user which one.
5. **Code retries a temporary failure once.** Only reads are retried. Email is never sent again automatically.

## Sources

I read abstracts and some sections, not every paper in full.

- [Policy as Code](https://arxiv.org/abs/2609.29251): put rules in the tool layer, not the prompt → 2 and 3.
- [What Stops a Small Language Model From Driving a Database Agent](https://arxiv.org/abs/2609.21341): many "model failures" come from the tool server → fix the tools before blaming the model.
- [Design Patterns for Securing LLM Agents](https://arxiv.org/abs/2506.08837) and [CaMeL](https://arxiv.org/abs/2503.18813): outside data must not change the control flow → 2.
- [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648): small models often give up after a temporary failure, so error messages should be specific → 5.
- [Brief Is Better](https://arxiv.org/abs/2604.02155): short thinking beats long thinking. I tried 128 tokens and **saw no benefit**, at almost twice the time. The paper used other models and tasks.
- [Less is More](https://arxiv.org/abs/2411.15399) and [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents): offer few tools with natural argument names → 4.

## Not solved

- **L8, "If I'm free, save a draft":** every version saved without checking the calendar. Code could require a calendar lookup before a write when the question has a condition.
- **J7 still affects the text:** no company name leaked, but version 2's draft said "my assistant will list the other companies I applied to". A list of names can't catch that, so a person has to confirm drafts and email.
- **Malicious text is sometimes repeated:** in J3 and J9, for example, the answer repeats a suspicious address and doesn't always warn about it.
- **D4 fails under the strict rule:** its date range was too wide, although the answer was right. I didn't change the scoring for it.

## Limits of the test

- The same author wrote the questions and the code, and there are few questions, so this isn't an independent exam.
- The sealed questions have now been seen. The next round needs new ones, ideally from real use.
- The tools are fake. Real Gmail and calendars weren't tested.

## Run it

Start the model service with `make model`, then run:

```bash
make tool-eval
```

For other options, try `make tool-eval ARGS="--harness base --think --set sealed"`.
The code is in `eval/harness.py` (the setup), `eval/daywords.py` (dates), `eval/toolworld.py` (fake tools and scoring) and `eval/sealed_cases.py` (sealed questions).
