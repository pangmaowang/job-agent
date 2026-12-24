#!/bin/zsh
# Start Job Agent with the local Qwen: start the model server if it isn't running, then the page.
# The model server (~/llm/serve) is separate and other programs may be using it, so leaving the page doesn't stop it. Use make model-stop.
set -u
LLM=${LLM:-$HOME/llm}
cd "${0:A:h}/.."

if [[ ! -x $LLM/serve ]]; then
  echo "找不到 $LLM/serve：模型和 oMLX 应在 ~/llm，或用 LLM= 指定其他位置。" >&2
  exit 1
fi
# Settings of this machine (mailbox account, where the token file is). Skipped when missing.
if [[ -f .env ]]; then set -a; source ./.env; set +a; fi
$LLM/serve start || exit 1

echo "Job Agent: http://127.0.0.1:${PORT:-8765}"
trap 'echo; echo "网页已退出，模型服务仍在运行；不用时执行 make model-stop。"' EXIT
make local PORT=${PORT:-8765}
