"""Evaluation uses only the supplied search callback. No Gmail or live search."""

import json
import os
import sys
from contextlib import closing, nullcontext

from .decision import empty
from .store import db, process, seed


def predict(case, search, effect):
    if case["message"]["id"] in case["processed_ids"]:
        return empty()
    model = None
    if os.getenv("JOB_EVAL_MODEL") == "qwen":
        from .model import Qwen

        model = Qwen()
    with closing(db()) as c, closing(model.client) if model else nullcontext():
        i = seed(c, case, "evaluation")
        try:
            return process(c, i, search, model)
        except RuntimeError:
            row = c.execute("select meta from events where id=?", (i,)).fetchone()
            if row and (errors := json.loads(row[0]).get("material_errors")):
                print("material_errors", json.dumps(errors), file=sys.stderr)
            raise
