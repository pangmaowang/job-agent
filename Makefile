PY = $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PORT ?= 8765
SERVE = $(PY) -m uvicorn app.web:app --host 127.0.0.1 --port $(PORT) --no-access-log
LLM ?= $(HOME)/llm
.PHONY: install demo local rules test eval up down real-eval holdout-eval
install:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt
	PLAYWRIGHT_SKIP_BROWSER_GC=1 .venv/bin/python -m playwright install --only-shell chromium
demo:
	JOB_MODE=demo $(SERVE)
local:
	JOB_MODE=local $(SERVE)
rules:
	JOB_MODE=rules $(SERVE)
test:
	$(PY) eval/score.py --validate
	$(PY) -m unittest discover -s eval -v
	$(PY) -m unittest discover -s tests -v
eval:
	$(PY) -m app.evaluate
# One command: start the model server if it isn't running, then open the page. Ctrl+C stops only the page.
up:
	./scripts/up.sh
# The model server is separate from Job Agent, so other programs can use it too.
.PHONY: model model-stop model-status
model:
	@$(LLM)/serve start
model-stop down:
	@$(LLM)/serve stop
model-status:
	@$(LLM)/serve status
# Evaluate on the redacted real mail in ~/private/job-agent-eval. With MODEL=qwen, run make up first.
REAL ?= $(HOME)/private/job-agent-eval
MODEL ?= rules
HGOLD ?= $(REAL)/holdout/holdout_gold.jsonl
real-eval:
	EVAL_INPUTS=$(REAL)/real_inputs.jsonl EVAL_GOLD=$(REAL)/real_gold.jsonl EVAL_WEB=$(REAL)/real_web.jsonl JOB_EVAL_MODEL=$(MODEL) $(PY) -m app.evaluate
holdout-eval:
	EVAL_INPUTS=$(REAL)/holdout/holdout_inputs.jsonl EVAL_GOLD=$(HGOLD) EVAL_WEB=$(REAL)/holdout/holdout_web.jsonl JOB_EVAL_MODEL=$(MODEL) $(PY) -m app.evaluate

.PHONY: search search-stop test-extension
SEARCH_COMPOSE = docker compose -p job-agent-search -f search/compose.yaml
search:
	@SEARXNG_SECRET=$$($(PY) -c 'import secrets; print(secrets.token_hex(32))') $(SEARCH_COMPOSE) up -d
search-stop:
	@SEARXNG_SECRET=unused $(SEARCH_COMPOSE) stop
test-extension:
	$(PY) -m unittest discover -s tests -p test_apply.py
.PHONY: test-workbench
test-workbench:
	node tests/workbench.cjs
# Tool-calling test: every tool is simulated, calls are recorded and never carried out. Run make up first.
# ARGS examples: --harness base (plain setup), --think (thinking on), --set sealed, or question numbers
.PHONY: tool-eval
tool-eval:
	$(PY) eval/toolcall.py --harness v3 $(ARGS)
