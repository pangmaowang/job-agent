"""Capture run metadata without inspecting labels or passing case IDs to the model."""

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from .model import VERSION, Qwen
from .store import ROOT


def main():
    model = os.getenv("JOB_EVAL_MODEL", "rules")
    if model not in ("rules", "qwen"):
        raise SystemExit("模型配置无效")
    # Results of a private set (EVAL_INPUTS) are written beside it, not into the project
    private = os.getenv("EVAL_INPUTS")
    target = (
        (Path(private).expanduser().parent if private else ROOT)
        / "reports"
        / (model + "-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f"))
    )
    target.mkdir(parents=True)
    config = {
        "mode": model,
        "code_sha256": hashlib.sha256(
            b"".join(p.read_bytes() for p in sorted((ROOT / "app").glob("*.py")))
        ).hexdigest(),
        "search": "mock",
    }
    if model == "qwen":
        client = Qwen()
        config.update(
            model=client.name,
            version=os.getenv("MODEL_REVISION", "未记录"),
            prompt=VERSION,
            temperature=0,
            max_tokens=1024,
            thinking=False,
            budget=client.budget,
            mtp=os.getenv("MTP", "未记录"),
        )
    predictions = target / "predictions.jsonl"
    start = time.monotonic()
    with (target / "timings.log").open("x") as log:
        run = subprocess.run(
            [
                sys.executable,
                "eval/run.py",
                "app.eval_adapter:predict",
                "--split",
                "all",
                "--out",
                str(predictions),
            ],
            cwd=ROOT,
            check=False,
            stderr=log,
        )
    config.update(seconds=time.monotonic() - start, exit_code=run.returncode)
    (target / "metadata.json").write_text(json.dumps(config, ensure_ascii=False, indent=2))
    result = subprocess.run(
        [sys.executable, "eval/score.py", str(predictions)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    (target / "score.json").write_text(result.stdout)
    print(target, result.stdout, result.stderr)
    raise SystemExit(run.returncode or result.returncode)


if __name__ == "__main__":
    main()
